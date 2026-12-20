import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from comisia_live.anam import AnamError, build_session_token_body, create_anam_session
from comisia_live.config import Settings


def make_settings(**env):
    old = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    try:
        return Settings.from_env()
    finally:
        os.environ.clear()
        os.environ.update(old)


def test_defaults_no_real_ids_committed():
    settings = make_settings()
    assert settings.anam_avatars["psiholog"] == ""
    assert settings.anam_avatars["procuror"] == ""
    assert settings.anam_avatars["presedinte"] == ""
    assert settings.eleven_agents["presedinte"] == ""


def test_env_override_avatar():
    settings = make_settings(COMISIA_ANAM_AVATAR_PRESEDINTE="avatar-x")
    assert settings.anam_avatars["presedinte"] == "avatar-x"


def test_member_without_avatar_falls_back():
    settings = make_settings(COMISIA_MOCK="0", ANAM_API_KEY="a", ELEVENLABS_API_KEY="e")
    result = create_anam_session(settings, "presedinte", fetch_json=lambda *a: (500, {}))
    assert result == {"fallback": True, "reason": "no_avatar", "member_id": "presedinte"}


def test_mock_never_calls_network():
    settings = make_settings(COMISIA_MOCK="1", COMISIA_ANAM_AVATAR_PSIHOLOG="avatar-x")
    def boom(*args):
        raise AssertionError("mock nu trebuie să atingă rețeaua")
    result = create_anam_session(settings, "psiholog", fetch_json=boom)
    assert result["mock"] is True


def test_live_flow_signed_url_then_token():
    settings = make_settings(COMISIA_MOCK="0", ANAM_API_KEY="anam-key", ELEVENLABS_API_KEY="el-key", COMISIA_ANAM_AVATAR_PROCUROR="avatar-procuror", COMISIA_ELEVEN_AGENT_PROCUROR="agent_test")
    calls = []
    def fake(method, url, headers, body):
        calls.append((method, url, headers, body))
        if "get-signed-url" in url:
            assert headers["xi-api-key"] == "el-key"
            assert settings.eleven_agents["procuror"] in url
            return 200, {"signed_url": "wss://example/signed"}
        assert headers["Authorization"] == "Bearer anam-key"
        assert body["personaConfig"]["avatarId"] == settings.anam_avatars["procuror"]
        assert body["personaConfig"]["avatarModel"] == "cara-4"
        assert body["personaConfig"]["directorNotes"]["expressivity"] == 0
        assert "same position" in body["personaConfig"]["directorNotes"]["customStylePrompt"]
        assert "Head almost still" in body["personaConfig"]["directorNotes"]["customStylePrompt"]
        assert body["personaConfig"]["maxSessionLengthSeconds"] == 180
        assert body["maxSessions"] == 1
        settings_el = body["environment"]["elevenLabsAgentSettings"]
        assert settings_el["signedUrl"] == "wss://example/signed"
        assert settings_el["dynamicVariables"]["context_summary"] == "rezumat"
        return 200, {"sessionToken": "tok-123"}
    result = create_anam_session(settings, "procuror", context_summary="rezumat", fetch_json=fake)
    assert result["sessionToken"] == "tok-123"
    assert len(calls) == 2


def test_live_missing_keys():
    settings = make_settings(COMISIA_MOCK="0", COMISIA_ANAM_AVATAR_PSIHOLOG="avatar-x", COMISIA_ELEVEN_AGENT_PSIHOLOG="agent_test")
    try:
        create_anam_session(settings, "psiholog", fetch_json=lambda *a: (200, {}))
        raise AssertionError("trebuia AnamError")
    except AnamError as error:
        assert error.status == 503
        assert "ANAM_API_KEY" in error.message


def test_unknown_member():
    settings = make_settings()
    try:
        create_anam_session(settings, "nimeni")
        raise AssertionError("trebuia AnamError")
    except AnamError as error:
        assert error.status == 404


def test_body_without_context_omits_dynamic_variables():
    settings = make_settings()
    body = build_session_token_body(settings, "psiholog", "wss://x")
    assert "dynamicVariables" not in body["environment"]["elevenLabsAgentSettings"]
