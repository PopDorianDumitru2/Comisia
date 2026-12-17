from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from .budget import SimliBudget
from .characters import BY_ID
from .config import Settings
from .content import LEGAL_KEYTERMS, SYSTEM_PROMPT
from .director import Director, Stage
from .scoring import score_director

logger = logging.getLogger("comisia-live")


class AvatarManager:
    """Ține un singur avatar Simli activ: membrul care vorbește acum.

    Ceilalți membri sunt afișați de frontend din loopurile video locale.
    Dacă Simli nu este configurat sau schimbarea feței eșuează, interviul
    continuă voice-only, cu loopul membrului activ evidențiat în UI.
    """

    def __init__(
        self,
        settings: Settings,
        simli_plugin: Any | None,
        budget: SimliBudget | None = None,
    ) -> None:
        self.settings = settings
        self.simli = simli_plugin
        self.budget = budget or SimliBudget(
            budget_usd=settings.simli_budget_usd,
            rate_usd_per_min=settings.simli_rate_usd_per_min,
            max_session_seconds=settings.simli_max_session_seconds,
            state_file=settings.simli_budget_state_file or None,
        )
        self.avatar: Any | None = None
        self.active_character: str | None = None
        self.prewarmed_character: str | None = None
        self._lock = asyncio.Lock()
        self._stop_timer: asyncio.Task[None] | None = None
        self._last_refusal_reason: str | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.settings.simli_enabled and self.simli is not None and self.settings.simli_api_key)

    async def prewarm(self, character_id: str) -> None:
        """Pregătește următorul membru fără a porni o a doua sesiune plătită.

        O singură sesiune Simli activă e regula de cost (plafon total 5 USD),
        deci pre-warm-ul validează face ID-ul și marchează intenția; pornirea
        efectivă se face în `ensure` la începutul turei. Pregătirea vizuală
        (poster neutru + crossfade) o face frontendul din `next_member`.
        """
        if not character_id or character_id == self.active_character:
            return
        if self.enabled and not self.settings.faces.get(character_id, ""):
            logger.warning("Pre-warm: lipsește face ID Simli pentru %s.", character_id)
            return
        self.prewarmed_character = character_id

    async def ensure(self, character_id: str, session: Any, room: Any) -> None:
        if not self.enabled or self.active_character == character_id:
            return
        face_id = self.settings.faces.get(character_id, "")
        if not face_id:
            logger.warning("Lipsește face ID Simli pentru %s; continui fără avatar live.", character_id)
            return
        async with self._lock:
            if self.active_character == character_id:
                return
            await self._stop_current_locked()
            # Limită dură de cost: fără buget pentru minimul de 1 minut,
            # nu pornim sesiunea; interviul continuă voice-only pe loopuri.
            decision = self.budget.start()
            if not decision.allowed:
                if decision.reason != self._last_refusal_reason:
                    logger.warning(
                        "Sesiune Simli refuzată (%s): cheltuit %.4f/%.2f USD. Continui voice-only.",
                        decision.reason,
                        self.budget.spent_usd,
                        self.budget.budget_usd,
                    )
                    self._last_refusal_reason = decision.reason
                return
            self._last_refusal_reason = None
            config_kwargs: dict[str, Any] = {
                "api_key": self.settings.simli_api_key,
                "face_id": face_id,
            }
            # Câmpurile de mai jos există în pluginurile recente; le trimitem
            # defensiv ca să nu rupem versiunile mai vechi. Plafonul de
            # sesiune e minimul dintre config și secundele permise de buget.
            try:
                config = self.simli.SimliConfig(
                    **config_kwargs,
                    max_idle_time=self.settings.simli_max_idle_time,
                    max_session_length=min(
                        self.settings.simli_max_session_length, decision.allowed_seconds
                    ),
                )
            except TypeError:
                config = self.simli.SimliConfig(**config_kwargs)
            avatar = self.simli.AvatarSession(
                simli_config=config,
                avatar_participant_identity="comisia-avatar",
                avatar_participant_name="Comisia",
            )
            try:
                await avatar.start(session, room=room)
                wait_for_join = getattr(avatar, "wait_for_join", None)
                if wait_for_join is not None:
                    await wait_for_join()
            except Exception:
                logger.exception("Avatarul Simli nu a pornit pentru %s; continui voice-only.", character_id)
                # Conservator: sesiunea poate fi pornit server-side, deci
                # taxăm minimul în contor chiar și la eșec de start.
                self.budget.stop()
                self.avatar = None
                self.active_character = None
                return
            self.avatar = avatar
            self.active_character = character_id
            if self.prewarmed_character == character_id:
                self.prewarmed_character = None
            self._schedule_forced_stop(decision.allowed_seconds)

    def _schedule_forced_stop(self, allowed_seconds: int) -> None:
        """Oprește sesiunea la plafonul de durată/buget, chiar fără tură nouă."""
        self._cancel_stop_timer()

        async def _timer() -> None:
            try:
                await asyncio.sleep(allowed_seconds)
            except asyncio.CancelledError:
                return
            logger.warning(
                "Opresc sesiunea Simli la plafon (%s s / buget %.2f USD); continui voice-only.",
                allowed_seconds,
                self.budget.budget_usd,
            )
            async with self._lock:
                await self._stop_current_locked()

        self._stop_timer = asyncio.ensure_future(_timer())

    def _cancel_stop_timer(self) -> None:
        timer = self._stop_timer
        self._stop_timer = None
        if timer is not None and not timer.done() and timer is not asyncio.current_task():
            timer.cancel()

    async def _stop_current_locked(self) -> None:
        self._cancel_stop_timer()
        if self.avatar is not None:
            for method_name in ("aclose", "close", "stop"):
                method = getattr(self.avatar, method_name, None)
                if method is None:
                    continue
                try:
                    result = method()
                    if asyncio.iscoroutine(result):
                        await result
                except Exception:
                    logger.exception("Nu am putut opri curat avatarul Simli anterior.")
                break
            self.avatar = None
            self.active_character = None
        charge = self.budget.stop()
        if charge is not None:
            logger.info(
                "Sesiune Simli închisă: %s s facturabile, %.4f USD; total %.4f/%.2f USD.",
                charge.billable_seconds,
                charge.cost_usd,
                charge.spent_usd,
                self.budget.budget_usd,
            )

    async def close(self) -> None:
        async with self._lock:
            await self._stop_current_locked()


async def _publish(room: Any, payload: dict[str, object]) -> None:
    try:
        await room.local_participant.publish_data(
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            reliable=True,
            topic="comisia",
        )
    except Exception:
        logger.exception("Nu am putut publica evenimentul Comisia către frontend.")


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv()


async def entrypoint(ctx: Any) -> None:
    _load_dotenv()
    settings = Settings.from_env()
    settings.require_live()

    from livekit.agents import Agent, AgentSession, ChatContext, ChatMessage
    from livekit.plugins import deepgram, elevenlabs, openai, silero

    simli_plugin = None
    if settings.simli_enabled:
        from livekit.plugins import simli as simli_plugin  # type: ignore[no-redef]

    director = Director(seed=settings.seed)
    avatar_manager = AvatarManager(settings, simli_plugin)

    class ComisiaAgent(Agent):
        def __init__(self) -> None:
            super().__init__(instructions=SYSTEM_PROMPT)
            self._room = ctx.room

        async def on_user_turn_completed(
            self, turn_ctx: ChatContext, new_message: ChatMessage
        ) -> None:
            candidate_text = (new_message.text_content or "").strip()
            if not candidate_text:
                return
            decision = director.observe_candidate(candidate_text)
            character = BY_ID[decision.character_id]

            # Vocea se schimbă înainte ca LLM-ul să genereze replica.
            voice_id = settings.voices[decision.character_id]
            if voice_id and self.session.tts is not None:
                self.session.tts.update_options(
                    voice_id=voice_id,
                    language=settings.eleven_language,
                )

            await avatar_manager.ensure(decision.character_id, self.session, self._room)
            await avatar_manager.prewarm(decision.next_member_id)
            await _publish(
                self._room,
                {**decision.payload(), "av_sync_ms": settings.av_sync_ms},
            )

            turn_ctx.add_message(
                role="system",
                content=(
                    decision.instruction
                    + f"\nÎntrebare de rezervă, dacă formularea proprie nu e mai bună: {decision.fallback_question}"
                ),
            )

            if decision.stage == Stage.DONE:
                report = score_director(director).as_dict()
                await _publish(
                    self._room,
                    {"type": "report", "stage": Stage.DONE.value, "report": report},
                )

    llm_kwargs: dict[str, Any] = {
        "model": settings.llm_model,
        "api_key": settings.llm_api_key,
        "temperature": settings.llm_temperature,
    }
    if settings.llm_base_url:
        llm_kwargs["base_url"] = settings.llm_base_url

    opening = director.opening()
    session = AgentSession(
        vad=silero.VAD.load(),
        stt=deepgram.STT(
            model=settings.deepgram_model,
            language=settings.deepgram_language,
            interim_results=True,
            endpointing_ms=300,
            keyterm=list(LEGAL_KEYTERMS),
            api_key=settings.deepgram_api_key,
        ),
        llm=openai.LLM(**llm_kwargs),
        tts=elevenlabs.TTS(
            voice_id=settings.voices[opening.character_id],
            model=settings.eleven_model,
            language=settings.eleven_language,
            api_key=settings.eleven_api_key,
        ),
    )

    await ctx.connect()
    agent = ComisiaAgent()

    # Ordinea contează pentru Simli: avatarul trebuie să intre înainte de prima replică.
    await avatar_manager.ensure(opening.character_id, session, ctx.room)
    await avatar_manager.prewarm(opening.next_member_id)
    await session.start(agent=agent, room=ctx.room)
    await _publish(ctx.room, {**opening.payload(), "av_sync_ms": settings.av_sync_ms})
    await session.say(opening.fallback_question, allow_interruptions=True)


def main() -> None:
    _load_dotenv()
    settings = Settings.from_env()
    if settings.mock:
        import sys

        if any(arg in {"dev", "start", "console"} for arg in sys.argv[1:]):
            raise SystemExit(
                "COMISIA_MOCK=1: agentul live nu pornește. "
                "Rulează `python -m comisia_live.mock` sau setează COMISIA_MOCK=0 cu cheile live."
            )
        from .mock import main as mock_main

        mock_main()
        return
    settings.require_live()

    from livekit.agents import WorkerOptions, cli

    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            agent_name=settings.agent_name,
        )
    )


if __name__ == "__main__":
    main()
