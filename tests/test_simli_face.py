import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from comisia_live.anam import AnamError
from comisia_live.config import Settings
from comisia_live.simli_face import SIMLI_TOKEN_URL, build_simli_token_body, create_simli_session


def make_settings(**env):
    old = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    try:
        return Settings.from_env()
    finally:
        os.environ.clear()
        os.environ.update(old)


LIVE = dict(
    COMISIA_MOCK="0",
    COMISIA_FACE_PROVIDER="simli",
    SIMLI_API_KEY="simli-key",
    ELEVENLABS_API_KEY="el-key",
    SIMLI_FACE_PROCUROR="face-procuror",
    COMISIA_ELEVEN_AGENT_PROCUROR="agent_procuror",
)


def test_provider_defaults_to_anam_and_accepts_simli():
    assert make_settings().face_provider == "anam"
    assert make_settings(COMISIA_FACE_PROVIDER="SIMLI").face_provider == "simli"
    assert make_settings(COMISIA_FACE_PROVIDER="altceva").face_provider == "anam"


def test_face_ids_follow_provider():
    anam = make_settings(COMISIA_ANAM_AVATAR_PSIHOLOG="a1", SIMLI_FACE_PSIHOLOG="s1")
    simli = make_settings(COMISIA_FACE_PROVIDER="simli", COMISIA_ANAM_AVATAR_PSIHOLOG="a1", SIMLI_FACE_PSIHOLOG="s1")
    assert anam.face_ids()["psiholog"] == "a1"
    assert simli.face_ids()["psiholog"] == "s1"
    assert simli.missing_faces() == ["SIMLI_API_KEY", "ELEVENLABS_API_KEY"]


def test_member_without_face_falls_back():
    settings = make_settings(**LIVE)
    result = create_simli_session(settings, "presedinte", fetch_json=lambda *a: (500, {}))
    assert result["fallback"] is True and result["reason"] == "no_avatar"


def test_mock_never_calls_network():
    settings = make_settings(COMISIA_MOCK="1", SIMLI_FACE_PSIHOLOG="face-x")

    def boom(*args):
        raise AssertionError("mock nu trebuie să atingă rețeaua")

    result = create_simli_session(settings, "psiholog", fetch_json=boom)
    assert result["mock"] is True and result["provider"] == "simli"


def test_live_flow_signed_url_then_simli_token():
    settings = make_settings(**LIVE)
    calls = []

    def fake(method, url, headers, body):
        calls.append(url)
        if "get-signed-url" in url:
            assert headers["xi-api-key"] == "el-key"
            assert "agent_procuror" in url
            return 200, {"signed_url": "wss://example/signed"}
        assert url == SIMLI_TOKEN_URL
        assert headers["x-simli-api-key"] == "simli-key"
        assert body["faceId"] == "face-procuror"
        assert body["handleSilence"] is True
        return 200, {"session_token": "tok", "warnings": []}

    result = create_simli_session(settings, "procuror", context_summary="Întrebări deja puse", fetch_json=fake)
    assert len(calls) == 2
    assert result["sessionToken"] == "tok"
    assert result["signedUrl"] == "wss://example/signed"
    assert result["dynamicVariables"]["context_summary"] == "Întrebări deja puse"
    assert "simli-key" not in str(result) and "el-key" not in str(result)


def test_simli_fail_token_is_error():
    settings = make_settings(**LIVE)

    def fake(method, url, headers, body):
        if "get-signed-url" in url:
            return 200, {"signed_url": "wss://x"}
        return 400, {"session_token": "FAIL TOKEN", "detail": "FACE_NOT_ALLOWED"}

    with pytest.raises(AnamError) as error:
        create_simli_session(settings, "procuror", fetch_json=fake)
    assert error.value.status == 502
    assert "FACE_NOT_ALLOWED" in error.value.message


def test_missing_keys_and_agent():
    with pytest.raises(AnamError) as error:
        create_simli_session(make_settings(COMISIA_MOCK="0", SIMLI_FACE_PSIHOLOG="f"), "psiholog")
    assert error.value.status == 503
    settings = make_settings(COMISIA_MOCK="0", SIMLI_API_KEY="k", ELEVENLABS_API_KEY="e", SIMLI_FACE_PSIHOLOG="f")
    with pytest.raises(AnamError) as error:
        create_simli_session(settings, "psiholog", fetch_json=lambda *a: (200, {}))
    assert "COMISIA_ELEVEN_AGENT_PSIHOLOG" in error.value.message


def test_token_body_caps_session_length():
    settings = make_settings(SIMLI_FACE_PSIHOLOG="f", COMISIA_SIMLI_MAX_SESSION_SECONDS="120")
    body = build_simli_token_body(settings, "psiholog")
    assert body["maxSessionLength"] == 120
    assert body["maxIdleTime"] == 120
