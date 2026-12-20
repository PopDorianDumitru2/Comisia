"""Creează în Anam fețele live, din imaginile pe verde din tools/avatar-sources.

Fiecare imagine (1152x1152) e omul din fotografia sălii, decupat și prelungit sub
marginea mesei; se trimite neschimbată („preserve”). Cheia ANAM_API_KEY se ia din
.env. Nu pornește nicio sesiune.

  python tools/make_avatars.py psiholog procuror
"""
import json
import os
import sys
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from comisia_live.characters import BY_ID  # noqa: E402
from comisia_live.config import Settings  # noqa: E402


def create(member, key):
    edge, body = uuid.uuid4().hex, b""
    for name, value in (("displayName", f"Comisia - {BY_ID[member].name}"), ("imageProcessing", "preserve"), ("avatarModel", "cara-4")):
        body += f'--{edge}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
    body += (f'--{edge}\r\nContent-Disposition: form-data; name="imageFile"; filename="{member}.png"\r\n'
             "Content-Type: image/png\r\n\r\n").encode() + (ROOT / f"tools/avatar-sources/{member}.png").read_bytes() + f"\r\n--{edge}--\r\n".encode()
    request = urllib.request.Request("https://api.anam.ai/v1/avatars", data=body, method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": f"multipart/form-data; boundary={edge}"})
    with urllib.request.urlopen(request, timeout=170) as response:
        return json.loads(response.read())["id"]


if __name__ == "__main__":
    if not sys.argv[1:] or any(m not in BY_ID for m in sys.argv[1:]):
        sys.exit(__doc__)
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        name, _, value = line.partition("=")
        if name.strip() == "ANAM_API_KEY":
            os.environ["ANAM_API_KEY"] = value.strip().strip("\"'")
    for member in sys.argv[1:]:
        print(f"{BY_ID[member].anam_env}={create(member, Settings.from_env().anam_api_key)}")
