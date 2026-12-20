"""Site-ul public prin HTTP adevărat: pagini, antete, cache, limite."""
import dataclasses
import gzip
import http.client
import json
import threading
import time
from pathlib import Path

import pytest

from comisia_live import token_server
from comisia_live.accounts import Accounts
from comisia_live.billing import BillingError, Ledger, new_code
from comisia_live.config import Settings
from comisia_live.gate import SessionGate
from comisia_live.interview import InterviewStore
from comisia_live.token_server import Handler, RateLimiter, Server, client_ip, render
from comisia_live.withdrawal import Withdrawals

PAGE = ('<title>{{LEGAL_NAME}}</title><link rel="canonical" href="{{PUBLIC_URL}}/termeni">{{YEAR}} {{first_line}}'
        '<!--LEGAL--><p>{{LEGAL_DETAILS}}</p><!--/LEGAL-->')


class Site:
    def __init__(self, handler):
        self.handler = handler
        self.server = Server(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()

    def __call__(self, path, method="GET", body=None, **headers):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        data = json.dumps(body) if isinstance(body, dict) else body
        connection.request(method, path, data, {k.replace("_", "-"): v for k, v in headers.items()})
        response = connection.getresponse()
        response.body = response.read()
        connection.close()
        return response

    def use(self, **changes):
        self.handler.settings = dataclasses.replace(self.handler.settings, **changes)


@pytest.fixture
def site(tmp_path, monkeypatch):
    front = tmp_path / "frontend"
    for name, text in {
        "index.html": "<title>Acasă</title>" + "x" * 500, "app.js": "let a = 1;", "app.test.mjs": "secret", "package.json": "{}",
        "anam-test.html": "probă", "anam-test.js": "probă", "anam-live-test-template.html": "secret",
        "pages/404.html": "<p>Nu există</p>", "public/assets/a.webp": "w", "public/assets/f.woff2": "f",
        "public/assets/c.mp4": "0123456789", "public/assets/.ascuns.js": "secret", "public/secret.js": "secret", "../.env": "secret",
        **{f"pages/{name}.html": PAGE for name in ("confidentialitate", "cookies", "termeni", "contact", "retragere")},
    }.items():
        (front / name).parent.mkdir(parents=True, exist_ok=True)
        (front / name).write_text(text, encoding="utf-8")
    monkeypatch.setattr(token_server, "FRONTEND_DIR", front)
    for name in ("COMISIA_ACCESS_CODE", "COMISIA_PUBLIC_URL", "COMISIA_LEGAL_NAME", "COMISIA_LEGAL_DETAILS", "STRIPE_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)
    settings = dataclasses.replace(Settings.from_env(), mock=False, host="0.0.0.0", public_url="https://comisia.ro", proxy_hops=1)
    running = Site(type("TestHandler", (Handler,), {
        "settings": settings, "gate": SessionGate(), "interviews": InterviewStore(), "limiter": RateLimiter(), "ledger": None}))
    yield running
    running.server.shutdown()
    running.server.server_close()


def test_pages_are_filled_and_escaped(site):
    site.use(legal_name='A & "B" {{YEAR}}')
    text = site("/termeni").body.decode()
    assert "<title>A &amp; &quot;B&quot; {{YEAR}}</title>" in text and 'href="https://comisia.ro/termeni"' in text
    assert "<p>" not in text and "LEGAL" not in text and "{{first_line}}" in text
    site.use(legal_details="<SRL>, CUI 1")
    assert "<p>&lt;SRL&gt;, CUI 1</p>" in site("/termeni").body.decode()


def test_every_page_answers_get_and_head(site):
    for path in ("/", "/confidentialitate", "/cookies", "/termeni", "/contact", "/retragere", "/robots.txt", "/sitemap.xml", "/site.webmanifest"):
        full, head = site(path), site(path, "HEAD")
        assert (full.status, head.status, head.body) == (200, 200, b"")
        assert head.headers["Content-Length"] == str(len(full.body)) and full.body


def test_redirects_stay_on_this_site(site):
    for path, target in {"/termeni/": "/termeni", "/index.html?simulare": "/?simulare", "/contact/?a=1": "/contact?a=1"}.items():
        response = site(path)
        assert (response.status, response.headers["Location"]) == (301, target)
    for path in ("//alt.site/", "/necunoscut/", "/pages/termeni.html", "/termeni.html"):
        assert site(path).status == 404


def test_unknown_addresses(site):
    page = site("/nimic/aici")
    assert page.status == 404 and "Nu există" in page.body.decode() and page.headers["Cache-Control"] == "no-store"
    for method in ("GET", "POST"):
        api = site("/api/nimic", method, {} if method == "POST" else None)
        assert api.status == 404 and json.loads(api.body)["error"]
    Path(token_server.FRONTEND_DIR, "pages/404.html").unlink()
    assert site("/nimic").status == 404
    assert site("/", "DELETE").status == 501


@pytest.mark.parametrize("path", [
    "/app.test.mjs", "/package.json", "/anam-test.html", "/anam-test.js", "/Anam-Test.js", "/anam-live-test-template.html",
    "/../.env", "/%2e%2e/.env", "/assets/../../../.env", "/assets/..%5c..%5c..%5c.env", "/assets/../secret.js", "/assets/.ascuns.js",
    "/secret.js", "/assets/", "/C:/Windows/win.ini", "/assets/a%00.webp", "/animatii.html"])
def test_private_files_do_not_exist(site, path):
    response = site(path)
    assert response.status == 404 and b"secret" not in response.body


def test_local_test_page(site):
    site.use(host="127.0.0.1", public_url="")
    assert site("/anam-test.html").status == 200 and site("/anam-live-test-template.html").status == 404
    site.use(host="0.0.0.0", mock=True)
    assert site("/anam-test.js").status == 200


def test_types_and_caching(site):
    for path, kind, cache in (("/", "text/html; charset=utf-8", "no-cache"), ("/app.js", "text/javascript; charset=utf-8", "no-cache"),
                              ("/assets/a.webp", "image/webp", "max-age=3600"), ("/site.webmanifest", "application/manifest+json", "no-cache"),
                              ("/assets/f.woff2", "font/woff2", "max-age=31536000, immutable")):
        response = site(path)
        assert (response.headers["Content-Type"], response.headers["Cache-Control"]) == (kind, cache)
        again = site(path, If_None_Match=f'"altul", {response.headers["ETag"]}')
        assert (again.status, again.body) == (304, b"") and again.headers["ETag"] == response.headers["ETag"]
    assert site("/api/config").headers["Cache-Control"] == "no-store"


def test_gzip_only_when_asked(site):
    packed = site("/", Accept_Encoding="gzip, br")
    assert packed.headers["Content-Encoding"] == "gzip" and gzip.decompress(packed.body) == site("/").body
    assert site("/", Accept_Encoding="gzip;q=0").headers["Content-Encoding"] is None
    assert site("/assets/a.webp", Accept_Encoding="gzip").headers["Content-Encoding"] is None


def test_video_parts(site):
    part = site("/assets/c.mp4", Range="bytes=2-4")
    assert (part.status, part.body, part.headers["Content-Range"]) == (206, b"234", "bytes 2-4/10")
    assert site("/assets/c.mp4", Range="bytes=2-4", If_Range=part.headers["ETag"]).status == 206
    assert site("/assets/c.mp4", Range="bytes=2-4", If_Range='"vechi"').body == b"0123456789"
    assert site("/assets/c.mp4", Range="bytes=50-").status == 416


def test_security_headers_everywhere(site):
    for path, method in (("/", "GET"), ("/termeni", "GET"), ("/nimic", "GET"), ("/api/health", "GET"), ("/termeni/", "GET"), ("/", "PUT")):
        headers = site(path, method).headers
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"] and headers["X-Content-Type-Options"] == "nosniff"
        assert "microphone=(self)" in headers["Permissions-Policy"] and headers["Referrer-Policy"] and headers["Strict-Transport-Security"]
    assert "default-src" not in site("/").headers["Content-Security-Policy"]  # pagina cu interviul live
    assert "default-src 'self'" in site("/termeni").headers["Content-Security-Policy"]
    site.use(public_url="")
    assert site("/").headers["Strict-Transport-Security"] is None


def test_address_comes_from_settings_or_a_clean_host(site):
    assert b"Sitemap: https://comisia.ro/sitemap.xml" in site("/robots.txt", Host="alt.site").body
    site.use(public_url="")
    assert b"http://localhost:9/termeni" in site("/sitemap.xml", Host="localhost:9").body
    assert b"http://localhost/termeni" in site("/sitemap.xml", Host='x"><script>').body


def test_only_our_pages_may_post(site):
    ask = lambda **headers: site("/api/session/acquire", "POST", {}, **headers).status  # noqa: E731
    assert ask() == ask(Origin="https://comisia.ro") == 200
    assert ask(Origin="https://alt.site") == ask(Origin="null") == ask(Origin="http://intern", Host="intern") == 403
    site.use(public_url="")
    assert ask(Origin="http://intern", Host="intern") == 200
    assert ask(Origin="http://alt.site", Host="intern", X_Forwarded_Host="alt.site") == 403


def test_large_and_broken_bodies(site):
    assert site("/api/interview/answer", "POST", "x" * 70000).status == 413
    assert site("/api/interview/answer", "POST", "{nu").status == 400
    assert site("/api/interview/answer", "POST", "", Content_Length="abc").status == 400


def test_errors_stay_on_the_server(site, capsys):
    site.handler.gate = None
    response = site("/api/session/acquire?cheie=1", "POST", {})
    assert response.status == 500 and "NoneType" not in response.body.decode()
    log = capsys.readouterr().out
    assert "AttributeError" in log and "cheie" not in log and "Traceback" not in log


def test_requests_are_limited_per_address(site):
    ask = lambda ip: site("/api/report/evaluation", "POST", {}, X_Forwarded_For=f"9.9.9.9, {ip}")  # noqa: E731
    limit = token_server.LIMITS["/api/report/evaluation"][0]
    assert {ask("1.1.1.1").status for _ in range(limit)} == {200}
    refused = ask("1.1.1.1")
    assert refused.status == 429 and int(refused.headers["Retry-After"]) > 0
    assert ask("2.2.2.2").status == 200
    site.use(mock=True)
    assert ask("1.1.1.1").status == 200


def test_rate_limiter_window():
    clock = [0.0]
    limiter = RateLimiter(lambda: clock[0])
    assert [limiter.wait("r", "a", 2, 10) for _ in range(3)] == [0, 0, 11]
    clock[0] = 10
    assert limiter.wait("r", "a", 2, 10) == 0
    clock[0] = 9000
    limiter.wait("r", "b", 2, 10)
    assert list(limiter._seen) == [("r", "b")]


def test_client_ip_ignores_what_the_visitor_wrote():
    assert client_ip("6.6.6.6, 1.2.3.4", "10.0.0.1", 1) == "1.2.3.4"
    assert client_ip("6.6.6.6, 1.2.3.4, 10.0.0.2", "10.0.0.1", 2) == "1.2.3.4"
    assert client_ip("1.2.3.4", "10.0.0.1", 0) == client_ip("", "10.0.0.1", 1) == client_ip("prostii", "10.0.0.1", 1) == "10.0.0.1"
    assert client_ip("1.2.3.4", "10.0.0.1", 2) == "10.0.0.1"
    assert client_ip("1.2.3.4:5678", "10.0.0.1", 1) == client_ip("::ffff:1.2.3.4", "10.0.0.1", 1) == "1.2.3.4"
    assert client_ip("2001:db8:1:2:3::4", "10.0.0.1", 1) == "2001:db8:1:2::/64"


def test_checkout_needs_the_terms(site, tmp_path, monkeypatch):
    site.handler.ledger = Ledger(tmp_path / "c.db")
    opened = []
    monkeypatch.setattr(token_server, "checkout_icon", lambda key, ledger: {})
    monkeypatch.setattr(token_server, "create_checkout", lambda key, pack, code, *rest: opened.append((pack, code)) or "https://checkout.stripe.com/x")
    for body in ({"pack": "una"}, {"pack": "una", "accept_terms": False}, {"pack": "una", "accept_terms": "true"}):
        response = site("/api/billing/checkout", "POST", body)
        assert response.status == 400 and "termenii" in json.loads(response.body)["error"] and not response.headers["Set-Cookie"]
    assert not opened
    response = site("/api/billing/checkout", "POST", {"pack": "una", "accept_terms": True})
    assert response.status == 200 and opened[0][0] == "una" and "; Secure" in response.headers["Set-Cookie"]


def test_purchases_belong_to_authenticated_account_and_survive_new_login(site, tmp_path, monkeypatch):
    ledger = Ledger(tmp_path / "c.db")
    site.handler.ledger = ledger
    site.handler.accounts = Accounts(ledger, {"projectId": "p"}, verify=lambda cfg, token: {
        "uid": "p:" + token, "email": f"{token}@example.com", "verified": token != "unverified", "expires": time.time() + 3600,
    })
    opened = []
    monkeypatch.setattr(token_server, "checkout_icon", lambda *_: {})
    monkeypatch.setattr(token_server, "create_checkout", lambda key, pack, code, base, icon, **kw: opened.append((code, kw)) or "https://checkout.stripe.com/x")
    checkout_body = {"pack": "una", "accept_terms": True}
    assert site("/api/billing/checkout", "POST", checkout_body).status == 401
    def login(user):
        response = site("/api/auth/session", "POST", {"id_token": user})
        assert response.status == 200
        assert "HttpOnly" in response.headers["Set-Cookie"] and "Secure" in response.headers["Set-Cookie"]
        return response.headers["Set-Cookie"].split(";")[0]

    unverified = login("unverified")
    assert site("/api/billing/checkout", "POST", checkout_body, Cookie=unverified).status == 403
    a = login("alice")
    b = login("bob")
    assert site("/api/billing/checkout", "POST", checkout_body, Cookie=a).status == 200
    code, metadata = opened[0]
    assert metadata == {"account_uid": "p:alice", "account_email": "alice@example.com"}
    paid = {"id": "cs_test_checkout", "payment_status": "paid", "amount_total": 14900, "currency": "ron",
            "metadata": {"comisia_cod": code, "comisia_pachet": "una", "comisia_account": "p:alice"}}
    monkeypatch.setattr(token_server, "fetch_checkout", lambda *_: paid)
    confirm = {"session_id": "cs_test_checkout"}
    assert site("/api/billing/confirm", "POST", confirm, Cookie=b).status == 403
    assert site("/api/billing/confirm", "POST", confirm, Cookie=a).status == 200
    assert site("/api/billing/confirm", "POST", confirm, Cookie=a).status == 200
    assert json.loads(site("/api/billing", Cookie=a).body)["sessions"] == 1
    assert json.loads(site("/api/billing", Cookie=b).body)["sessions"] == 0
    assert json.loads(site("/api/billing", Cookie=f"comisia={code}").body)["sessions"] == 0
    assert site("/api/auth/logout", "POST", {}, Cookie=a).status == 200
    assert json.loads(site("/api/billing", Cookie=a).body)["sessions"] == 0
    new_device = login("alice")
    assert json.loads(site("/api/billing", Cookie=new_device).body)["sessions"] == 1
    old_code = new_code()
    ledger.grant(old_code, 2)
    old_browser = f"{new_device}; comisia={old_code}"
    assert json.loads(site("/api/billing", Cookie=old_browser).body)["legacy_available"]
    claimed = site("/api/billing/redeem", "POST", {"from_browser": True}, Cookie=old_browser)
    assert claimed.status == 200 and json.loads(claimed.body)["sessions"] == 3
    assert site("/api/billing/redeem", "POST", {"code": old_code}, Cookie=b).status == 409


def test_withdrawal_is_saved_and_acknowledged_on_retry(site, tmp_path):
    ledger = Ledger(tmp_path / "c.db")
    code = new_code()
    ledger.grant(code, 1)
    attempts = []

    def send(*arguments):
        attempts.append(arguments)
        if len(attempts) == 1:
            raise BillingError(503, "Încercați din nou")
        return True

    site.handler.ledger = ledger
    site.handler.withdrawals = Withdrawals(ledger, send=send)
    values = {"name": "Ana", "email": "ana@example.org", "order_reference": code, "contract_details": "5 decembrie"}
    assert site("/api/billing/withdrawal", "POST", values).status == 503
    response = site("/api/billing/withdrawal", "POST", values)
    assert response.status == 200
    reference = json.loads(response.body)["reference"]
    assert attempts[0] == attempts[1] and reference == attempts[0][-2]
    assert site("/api/billing/withdrawal", "POST", values).body == response.body
    assert len(attempts) == 2
    assert site("/api/billing/withdrawal", "POST", values | {"order_reference": new_code()}).status == 400
    assert ledger.state(code, "ip")["sessions"] == 1


def test_paid_mode_blocks_legacy_token_and_report_lookup(site, tmp_path):
    site.handler.ledger = Ledger(tmp_path / "c.db")
    start = site("/api/interview/start", "POST", {})
    interview = json.loads(start.body)["interview_id"]
    cookie = start.headers["Set-Cookie"].split(";")[0]
    assert site("/api/token", Cookie=cookie).status == 403
    assert site("/api/report", "POST", {"conversation_ids": ["other-conversation"], "interview_id": interview}, Cookie=cookie).status == 400


def test_paid_interview_uses_only_authorized_lines_and_can_end_early(site, tmp_path, monkeypatch):
    ledger = Ledger(tmp_path / "c.db")
    code = new_code()
    ledger.grant(code, 1)
    site.handler.ledger = ledger
    site.use(anam_enabled=True, face_provider="anam")
    cookie = site("/api/billing/redeem", "POST", {"code": code}).headers["Set-Cookie"].split(";")[0]
    ticket = json.loads(site("/api/session/acquire", "POST", {}, Cookie=cookie).body)["ticket_id"]
    start = json.loads(site("/api/interview/start", "POST", {"ticket_id": ticket}, Cookie=cookie).body)
    decision = start["decision"]
    sent = []
    monkeypatch.setattr(token_server, "create_anam_session", lambda settings, member, **kw: sent.append(kw["first_line"]) or {"sessionToken": "mock"})
    face = {"interview_id": start["interview_id"], "ticket_id": ticket, "member_id": decision["member_id"], "first_line": decision["first_line"]}
    assert site("/api/face/session", "POST", face | {"first_line": "Arbitrary text"}, Cookie=cookie).status == 409
    assert not sent
    assert site("/api/face/session", "POST", face, Cookie=cookie).status == 200 and sent == [decision["first_line"]]
    assert site("/api/interview/end", "POST", {"interview_id": start["interview_id"]}, Cookie=cookie).status == 200
    assert ledger.state(code, "ip")["sessions"] == 0
    assert ledger.can_report(start["interview_id"], code)
    assert site("/api/face/session", "POST", face, Cookie=cookie).status == 402


def test_gate_ticket_belongs_to_customer(site, tmp_path):
    site.handler.ledger = Ledger(tmp_path / "c.db")
    first = site("/api/session/acquire", "POST", {"client_id": "a"})
    ticket = json.loads(first.body)["ticket_id"]
    cookie = first.headers["Set-Cookie"].split(";")[0]
    second = site("/api/session/acquire", "POST", {"client_id": "b"}, Cookie=cookie)
    assert ticket == json.loads(second.body)["ticket_id"]
    assert site("/api/session/heartbeat", "POST", {"ticket_id": ticket}).status == 404
    assert site("/api/session/release", "POST", {"ticket_id": ticket}).status == 404
    assert site(f"/api/session/status?ticket_id={ticket}").status == 404
    assert site("/api/interview/start", "POST", {"ticket_id": ticket}).status == 409
    assert site("/api/session/heartbeat", "POST", {"ticket_id": ticket}, Cookie=cookie).status == 200
    assert site("/api/interview/start", "POST", {"ticket_id": ticket}, Cookie=cookie).status == 200


def test_answer_retry_returns_same_decision(site, tmp_path):
    site.handler.ledger = Ledger(tmp_path / "c.db")
    start = site("/api/interview/start", "POST", {})
    interview = json.loads(start.body)["interview_id"]
    cookie = start.headers["Set-Cookie"].split(";")[0]
    body = {"interview_id": interview, "text": "Un răspuns", "request_id": "1"}
    first = site("/api/interview/answer", "POST", body, Cookie=cookie)
    retry = site("/api/interview/answer", "POST", body, Cookie=cookie)
    assert first.status == retry.status == 200 and first.body == retry.body


def test_render_leaves_other_braces():
    assert render("{{X}}{{YEAR}}<!--LEGAL-->a<!--/LEGAL-->", {"YEAR": "2026", "LEGAL_DETAILS": ""}) == "{{X}}2026"


def test_account_deletion_removes_identity_but_keeps_anonymous_purchases(site, tmp_path):
    ledger = Ledger(tmp_path / "c.db")
    site.handler.ledger = ledger
    site.handler.accounts = Accounts(ledger, {"projectId": "p"}, verify=lambda cfg, token: {
        "uid": "p:" + token, "email": f"{token}@example.com", "verified": True, "expires": time.time() + 3600,
    })
    cookie = site("/api/auth/session", "POST", {"id_token": "carol"}).headers["Set-Cookie"].split(";")[0]
    code = ledger.session_account(cookie.split("=", 1)[1])["code"]
    ledger.grant(code, 1)
    assert site("/api/auth/delete", "POST", {}, Cookie=cookie).status == 401
    assert site("/api/auth/delete", "POST", {"confirm": True}).status == 401
    deleted = site("/api/auth/delete", "POST", {"confirm": True}, Cookie=cookie)
    assert deleted.status == 200 and "Max-Age=0" in deleted.headers["Set-Cookie"]
    assert not json.loads(site("/api/auth", Cookie=cookie).body)["authenticated"]
    assert ledger.session_account(cookie.split("=", 1)[1]) is None
    assert ledger.unclaimed_purchase(code)  # codul rămâne fără proprietar
    assert ledger.state(code, "x")["sessions"] == 1  # evidența rămâne, fără e-mail
    fresh = site("/api/auth/session", "POST", {"id_token": "carol"}).headers["Set-Cookie"].split(";")[0]
    assert json.loads(site("/api/billing", Cookie=fresh).body)["sessions"] == 0


def test_free_trial_needs_an_account_and_is_one_per_account(site, tmp_path):
    ledger = Ledger(tmp_path / "c.db")
    site.handler.ledger = ledger
    site.handler.accounts = Accounts(ledger, {"projectId": "p"}, verify=lambda cfg, token: {
        "uid": "p:" + token, "email": f"{token}@example.com", "verified": True, "expires": time.time() + 3600,
    })
    for path in ("/api/interview/start", "/api/session/acquire", "/api/notes-photo"):
        refused = site(path, "POST", {})
        assert refused.status == 401 and json.loads(refused.body)["account"]
    cookie = site("/api/auth/session", "POST", {"id_token": "dana"}).headers["Set-Cookie"].split(";")[0]
    start = site("/api/interview/start", "POST", {}, Cookie=cookie)
    assert start.status == 200 and json.loads(start.body)["trial"]
    interview = json.loads(start.body)["interview_id"]
    for _ in range(3):
        ledger.answered(interview)
    assert site("/api/interview/start", "POST", {}, Cookie=cookie).status == 402
    fresh_browser = site("/api/auth/session", "POST", {"id_token": "dana"}).headers["Set-Cookie"].split(";")[0]
    assert site("/api/interview/start", "POST", {}, Cookie=fresh_browser).status == 402
