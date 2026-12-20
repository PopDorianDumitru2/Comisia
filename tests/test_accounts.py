import base64
import io
import json

import pytest

from comisia_live.accounts import verify_firebase_token
from comisia_live.billing import BillingError, Ledger, new_code


CONFIG = {"projectId": "test-project", "apiKey": "test-key"}


def encoded_token(**updates):
    claims = {"aud": CONFIG["projectId"], "iss": "https://securetoken.google.com/test-project",
              "sub": "firebase-uid", "exp": 2000, **updates}
    return "header." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".signature"


def test_firebase_identity_is_checked_against_project_and_lookup():
    token = encoded_token()
    def lookup(request, timeout):
        assert json.loads(request.data) == {"idToken": token}
        assert "accounts:lookup" in request.full_url
        return io.BytesIO(b'{"users":[{"localId":"firebase-uid","email":"user@example.com","emailVerified":true}]}')
    result = verify_firebase_token(CONFIG, token, opener=lookup, clock=lambda: 1000)
    assert result == {"uid": "test-project:firebase-uid", "email": "user@example.com", "verified": True, "expires": 2000}
    for bad in (encoded_token(aud="foreign-project"), encoded_token(exp=999), "not-a-token"):
        with pytest.raises(BillingError) as error:
            verify_firebase_token(CONFIG, bad, opener=lambda *args: pytest.fail("must reject before lookup"), clock=lambda: 1000)
        assert error.value.status == 401
    with pytest.raises(BillingError):
        verify_firebase_token(CONFIG, token, opener=lambda *args, **kwargs: io.BytesIO(b'{"users":[{"localId":"other-user","email":"user@example.com"}]}'), clock=lambda: 1000)


def test_account_sessions_expire_and_logout_invalidates_them(tmp_path):
    now = [1000]
    ledger = Ledger(tmp_path / "c.db", clock=lambda: now[0])
    account = ledger.account("uid", "user@example.com", True)
    token = ledger.create_session("uid", 1200)
    assert ledger.session_account(token)["code"] == account["code"]
    assert ledger.create_session("uid", 1300, token) == token
    assert ledger.session_account("forged-token") is None
    ledger.end_session(token)
    assert ledger.session_account(token) is None
    token = ledger.create_session("uid", 1300)
    now[0] = 1301
    assert ledger.session_account(token) is None


def test_legacy_code_can_only_be_claimed_once_and_late_payment_follows_owner(tmp_path):
    ledger = Ledger(tmp_path / "c.db")
    legacy = new_code()
    ledger.grant(legacy, 1)
    first = ledger.account("uid-a", "a@example.com", True)
    second = ledger.account("uid-b", "b@example.com", True)
    assert ledger.guest_code(legacy) == ""
    assert ledger.unclaimed_purchase(legacy)
    assert ledger.claim("uid-a", legacy) == first["code"]
    assert not ledger.unclaimed_purchase(legacy)
    assert ledger.claim("uid-a", legacy) == first["code"]
    with pytest.raises(BillingError):
        ledger.claim("uid-b", legacy)
    with pytest.raises(BillingError):
        ledger.claim("uid-b", first["code"])
    assert ledger.state(first["code"], "x")["sessions"] == 1
    assert ledger.state(second["code"], "y")["sessions"] == 0
    late = {"id": "cs_test_late", "payment_status": "paid", "amount_total": 14900, "currency": "ron",
            "metadata": {"comisia_cod": legacy, "comisia_pachet": "una"}}
    assert ledger.fulfil(late) == first["code"]
    assert ledger.fulfil(late) == first["code"]
    assert ledger.state(first["code"], "x")["sessions"] == 2
    assert ledger.guest_code(first["code"]) == ""
    forged = late | {"id": "cs_test_wrong_owner", "metadata": {"comisia_cod": first["code"], "comisia_pachet": "una", "comisia_account": "uid-b"}}
    assert ledger.fulfil(forged) == ""


def test_guest_trial_follows_sign_in_without_granting_a_second_trial(tmp_path):
    ledger = Ledger(tmp_path / "c.db")
    guest = new_code()
    ledger.begin(guest, "ip", "first")
    for _ in range(3):
        ledger.answered("first")
    account = ledger.account("uid", "a@example.com", True, guest)
    assert not ledger.state(account["code"], "another-ip")["trial"]
    assert ledger.guest_code(guest) == ""
