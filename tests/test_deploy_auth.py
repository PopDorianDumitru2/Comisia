import base64

from comisia_live.token_server import is_authorized


def _basic(user: str, password: str) -> str:
    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()


def test_no_access_code_means_open_locally():
    assert is_authorized(None, "")
    assert is_authorized("orice", "")


def test_access_code_requires_matching_password():
    assert is_authorized(_basic("tester", "cod-secret"), "cod-secret")
    assert not is_authorized(_basic("tester", "gresit"), "cod-secret")
    assert not is_authorized(None, "cod-secret")
    assert not is_authorized("Basic nu-i-base64!!", "cod-secret")
