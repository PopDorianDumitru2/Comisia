"""Firebase Auth validează identitatea; registrul local păstrează sesiunile."""
from __future__ import annotations

import base64
import binascii
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from .billing import BillingError, Ledger

SESSION_SECONDS = 3600
FIREBASE_LOOKUP = "https://identitytoolkit.googleapis.com/v1/accounts:lookup"


def verify_firebase_token(config: dict[str, str], token: str, opener=urllib.request.urlopen, clock=time.time) -> dict:
    """Lookup prin API-ul Firebase validează tokenul și întoarce identitatea curentă."""
    invalid = BillingError(401, "Sesiunea de autentificare a expirat. Autentificați-vă din nou.")
    if not isinstance(token, str) or not 1 <= len(token) <= 16384:
        raise invalid
    try:
        _, payload, _ = token.split(".")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        project = config["projectId"]
        expires = int(claims["exp"])
        uid = claims["sub"]
        if (claims["aud"] != project or claims["iss"] != f"https://securetoken.google.com/{project}"
                or not isinstance(uid, str) or not 0 < len(uid) <= 128 or expires <= clock()):
            raise invalid
    except (ValueError, KeyError, TypeError, binascii.Error):
        raise invalid from None
    url = FIREBASE_LOOKUP + "?" + urllib.parse.urlencode({"key": config["apiKey"]})
    request = urllib.request.Request(url, data=json.dumps({"idToken": token}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    try:
        with opener(request, timeout=12) as response:
            result = json.loads(response.read(256 * 1024))
    except urllib.error.HTTPError as error:
        if error.code == 400 or error.code == 401 or error.code == 403:
            raise invalid from None
        raise BillingError(503, "Autentificarea nu este disponibilă momentan. Încercați din nou.") from None
    except (OSError, ValueError):
        raise BillingError(503, "Autentificarea nu este disponibilă momentan. Încercați din nou.") from None
    users = result.get("users", []) if isinstance(result, dict) else []
    user = users[0] if isinstance(users, list) and len(users) == 1 and isinstance(users[0], dict) else {}
    email = user.get("email")
    if user.get("localId") != uid or user.get("disabled") or not isinstance(email, str) or not email:
        raise invalid
    return {"uid": f"{project}:{uid}", "email": email, "verified": user.get("emailVerified") is True,
            "expires": min(expires, clock() + SESSION_SECONDS)}


class Accounts:
    def __init__(self, ledger: Ledger, config: dict[str, str], verify=verify_firebase_token) -> None:
        self.ledger, self.config, self.verify = ledger, config, verify

    def sign_in(self, token: str, previous: str = "", guest_code: str = "") -> tuple[dict, str, int]:
        identity = self.verify(self.config, token)
        account = self.ledger.account(identity["uid"], identity["email"], identity["verified"], guest_code)
        session = self.ledger.create_session(identity["uid"], identity["expires"], previous)
        duration = max(1, int(identity["expires"] - self.ledger._clock()))
        return account, session, duration

    def session(self, token: str) -> dict | None:
        account = self.ledger.session_account(token)
        return account if account and account["uid"].startswith(self.config["projectId"] + ":") else None

    def delete(self, token: str) -> bool:
        account = self.session(token)
        if account:
            self.ledger.delete_account(account["uid"])
        return bool(account)

    def sign_out(self, token: str) -> None:
        self.ledger.end_session(token)

    @staticmethod
    def public(account: dict | None) -> dict:
        if not account:
            return {"authenticated": False}
        return {"authenticated": True, "account_id": account["uid"], "email": account["email"], "email_verified": bool(account["verified"])}
