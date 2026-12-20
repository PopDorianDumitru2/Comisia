"""Declarații de retragere și confirmarea lor pe e-mail."""
from __future__ import annotations

import os
import re
import smtplib
import ssl
import threading
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from .billing import BillingError, Ledger, clean_code

CONTACT = "dorian@memento-media.eu"
EMAIL = re.compile(r"[^\s@<>(),;:\[\]\\]+@[^\s@<>(),;:\[\]\\]+\.[^\s@<>(),;:\[\]\\]+")


def send_acknowledgment(name: str, code: str, email: str, details: str, reference: str, received_at: str) -> bool:
    host = os.getenv("COMISIA_SMTP_HOST", "").strip()
    sender = os.getenv("COMISIA_SMTP_FROM", "").strip()
    if not host or not sender:
        raise BillingError(503, "Confirmarea online nu este disponibilă momentan. Trimiteți cererea la adresa de contact.")
    user = os.getenv("COMISIA_SMTP_USER", "").strip()
    password = os.getenv("COMISIA_SMTP_PASSWORD", "")
    message = EmailMessage()
    message["From"] = sender
    message["To"] = email
    message["Bcc"] = CONTACT
    message["Reply-To"] = CONTACT
    message["Subject"] = f"Comisia – confirmare declarație de retragere {reference}"
    message.set_content(
        f"Am primit declarația dumneavoastră de retragere din contractul cu Comisia.\n\n"
        f"Referință: {reference}\nData și ora primirii (UTC): {received_at}\n"
        f"Nume: {name}\nCodul de acces: {code}\nDetalii despre contract: {details or '—'}\n"
        f"Adresa de e-mail: {email}\n\n"
        "Declarație: solicit retragerea din contract pentru simulările achiziționate cu codul indicat.\n\n"
        f"Pentru clarificări, ne puteți contacta la {CONTACT}."
    )
    try:
        port = int(os.getenv("COMISIA_SMTP_PORT", "465"))
        context = ssl.create_default_context()
        connection = smtplib.SMTP_SSL(host, port, timeout=15, context=context) if port == 465 else smtplib.SMTP(host, port, timeout=15)
        with connection as smtp:
            if port != 465:
                smtp.starttls(context=context)
            if user:
                smtp.login(user, password)
            refused = smtp.send_message(message)
            if email in refused:
                raise smtplib.SMTPRecipientsRefused(refused)
            if CONTACT in refused:
                print("Comisia: copia pentru operator a declarației de retragere nu a fost trimisă.")
            return CONTACT not in refused
    except (OSError, smtplib.SMTPException, ValueError) as error:
        raise BillingError(503, "Declarația a fost înregistrată, dar confirmarea prin e-mail nu a putut fi trimisă. Încercați din nou sau scrieți-ne la adresa de contact.") from error


class Withdrawals:
    def __init__(self, ledger: Ledger, send=send_acknowledgment) -> None:
        self.ledger = ledger
        self.send = send
        self._lock = threading.Lock()

    def submit(self, body: dict[str, object]) -> dict[str, str]:
        name = str(body.get("name") or "").strip()
        email = str(body.get("email") or "").strip()
        details = str(body.get("contract_details") or "").strip()
        code = clean_code(body.get("order_reference"))
        if not (0 < len(name) <= 150 and len(email) <= 254 and EMAIL.fullmatch(email) and len(details) <= 400 and code):
            raise BillingError(400, "Completați numele, codul de acces de pe chitanță și o adresă de e-mail validă.")
        if not self.ledger.known(code):
            raise BillingError(400, "Codul de acces nu a fost găsit. Verificați chitanța sau scrieți-ne la adresa de contact.")
        with self._lock:
            now = datetime.now(timezone.utc)
            record = self.ledger.record_withdrawal(
                {"reference": uuid.uuid4().hex[:16].upper(), "code": code, "name": name, "email": email, "details": details,
                 "received_at": now.isoformat(timespec="seconds")},
                since=(now - timedelta(hours=1)).isoformat(timespec="seconds"), limit=5)
            if record is None:
                raise BillingError(429, "Prea multe declarații pentru acest cod. Încercați mai târziu sau folosiți adresa de contact.")
            reference, received_at = record["reference"], record["received_at"]
            if not record["acknowledged"]:
                notified = self.send(name, code, email, details, reference, received_at)
                self.ledger.acknowledge_withdrawal(reference, bool(notified))
        return {"message": "Declarația de retragere a fost înregistrată. Confirmarea a fost trimisă la adresa dumneavoastră de e-mail.",
                "reference": reference, "received_at": received_at}
