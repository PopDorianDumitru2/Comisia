import hashlib
import hmac
import io
import json
import urllib.parse

import pytest

from comisia_live.billing import (MAX_STARTS, MAX_TRIAL_FACES, TERMS_VERSION, TRIALS_PER_ADDRESS, BillingError, Ledger, clean_code, create_checkout,
                                  fetch_checkout, new_code, read_webhook)
from comisia_live.grading import grade_transcript, only_members
from comisia_live.interview import InterviewStore


@pytest.fixture
def ledger(tmp_path):
    clock = [1000.0]
    book = Ledger(tmp_path / "d" / "c.db", trials_per_day=8, clock=lambda: clock[0])
    book.now = clock
    return book


def paid(code, pack="cinci", amount=54900, session="cs_test_1", **extra):
    return {"id": session, "payment_status": "paid", "amount_total": amount, "currency": "ron",
            "metadata": {"comisia_cod": code, "comisia_pachet": pack}, **extra}


def use(ledger, code, name):
    kind = ledger.begin(code, "1.1.1.1", name)
    for _ in range(3):
        ledger.answered(name)
    if kind == "paid":
        ledger.finish(name)
    return kind


def test_one_trial_then_payment(ledger):
    code = new_code()
    assert ledger.state(code, "1.1.1.1") == {"sessions": 0, "trial": True}
    assert use(ledger, code, "a") == "trial"
    assert not ledger.can_start(code, "1.1.1.1")
    with pytest.raises(BillingError) as error:
        ledger.begin(code, "1.1.1.1", "b")
    assert error.value.status == 402


def test_payment_counts_once_and_five_sessions_are_five(ledger):
    code = new_code()
    use(ledger, code, "t")
    assert ledger.fulfil(paid(code)) == code and ledger.fulfil(paid(code)) == code  # webhook + întoarcere
    assert ledger.state(code, "x")["sessions"] == 5
    assert [use(ledger, code, f"i{n}") for n in range(5)] == ["paid"] * 5
    assert not ledger.can_start(code, "x")


@pytest.mark.parametrize("change", [{"payment_status": "unpaid"}, {"amount_total": 100}, {"currency": "usd"}, {"metadata": {}}])
def test_other_payments_give_nothing(ledger, change):
    code = new_code()
    assert ledger.fulfil(paid(code) | change) == "" and not ledger.known(code)


def test_an_interview_that_barely_started_can_be_restarted(ledger):
    code = new_code()
    ledger.grant(code, 1)
    ledger.begin(code, "x", "a")
    ledger.answered("a")
    assert ledger.begin(code, "x", "b") == "paid"
    assert not ledger.is_open("a", code) and ledger.is_open("b", code)  # cel vechi nu mai continuă
    assert not ledger.is_open("b", new_code())
    for n in range(MAX_STARTS - 2):
        ledger.begin(code, "x", f"c{n}")
    assert ledger.state(code, "x")["sessions"] == 0


def test_open_interview_expires(ledger):
    code = new_code()
    ledger.begin(code, "x", "a")
    ledger.now[0] += 4 * 3600
    assert not ledger.is_open("a", code)


def test_paid_interview_can_restart_after_third_answer_and_report_after_completion(ledger):
    code = new_code()
    ledger.grant(code, 1)
    ledger.begin(code, "x", "a")
    for _ in range(3):
        ledger.answered("a")
    assert ledger.state(code, "x")["sessions"] == 1
    assert ledger.begin(code, "x", "b") == "paid"
    assert not ledger.can_report("a", code)
    ledger.finish("b")
    assert ledger.state(code, "x")["sessions"] == 0
    assert not ledger.is_open("b", code)
    assert ledger.can_report("b", code)
    assert not ledger.can_report("b", new_code())


def test_paid_restart_does_not_extend_window(ledger):
    code = new_code()
    ledger.grant(code, 1)
    ledger.begin(code, "x", "a")
    ledger.now[0] += 2 * 3600
    ledger.begin(code, "x", "b")
    ledger.now[0] += 3601
    assert not ledger.is_open("b", code)
    assert ledger.state(code, "x")["sessions"] == 0


def test_trial_face_limit_survives_restart(ledger):
    code = new_code()
    ledger.begin(code, "x", "a")
    assert all(ledger.take_face("a") for _ in range(MAX_TRIAL_FACES))
    assert not ledger.take_face("a")
    ledger.begin(code, "x", "b")
    assert not ledger.take_face("b")


def test_trials_are_capped_per_address_and_per_day(ledger):
    for n in range(TRIALS_PER_ADDRESS):
        use(ledger, new_code(), f"a{n}")
    assert not ledger.state(new_code(), "1.1.1.1")["trial"]
    assert ledger.state(new_code(), "2.2.2.2")["trial"]
    for n in range(3):
        ledger.begin(new_code(), "2.2.2.2", f"b{n}")
    assert not ledger.state(new_code(), "3.3.3.3")["trial"]


def test_code_is_read_as_people_type_it():
    code = new_code()
    assert clean_code(f" {code.lower().replace('-', ' ')} ") == code
    assert clean_code("abc") == "" and clean_code(None) == ""


def test_webhook_signature():
    body = json.dumps({"type": "checkout.session.completed"}).encode()
    good = hmac.new(b"whsec", b"1000." + body, hashlib.sha256).hexdigest()
    assert read_webhook(body, f"t=1000,v1=00,v1={good}", "whsec", now=1100)["type"] == "checkout.session.completed"
    for header, secret, now in ((f"t=1000,v1={good}", "alt", 1100), (f"t=1000,v1={good}", "whsec", 2000),
                                (f"t=1001,v1={good}", "whsec", 1100), (None, "whsec", 1100), (f"t=1000,v1={good}", "", 1100)):
        with pytest.raises(BillingError):
            read_webhook(body, header, secret, now=now)


def test_checkout_asks_for_the_right_price():
    sent = {}

    def opener(request, timeout):
        sent.update(urllib.parse.parse_qsl(request.data.decode()))
        return io.BytesIO(b'{"url": "https://checkout.stripe.com/c/x"}')

    assert create_checkout("sk", "una", "COD", "https://comisia.ro", opener=opener).startswith("https://checkout.stripe.com")
    assert sent["line_items[0][price_data][unit_amount]"] == "14900" and sent["line_items[0][price_data][currency]"] == "ron"
    assert sent["success_url"] == "https://comisia.ro/?plata={CHECKOUT_SESSION_ID}" and "COD" in sent["payment_intent_data[description]"]
    assert sent["metadata[comisia_termeni]"] == TERMS_VERSION == "2026-12-20" and sent["metadata[comisia_cod]"] == "COD"
    with pytest.raises(BillingError):
        create_checkout("sk", "gratis", "COD", "https://comisia.ro", opener=opener)
    with pytest.raises(BillingError):
        fetch_checkout("sk", "../customers", opener=opener)


@pytest.mark.parametrize("seed", range(12))
def test_trial_interview_is_short_and_only_two_members_speak(seed):
    store = InterviewStore()
    interview_id, decision = store.start(sheet={"nume": "Ioana"}, written_analysis="Teza", seed=seed, trial=True)
    assert "Ana Enache" in decision["first_line"] and "președinta" not in decision["first_line"]
    speakers, rows = [], []
    for _ in range(12):
        speakers.append(decision["member_id"])
        rows += [{"role": "agent", "message": decision["first_line"], "member_id": decision["member_id"], "stage": decision["stage"]},
                 {"role": "user", "message": "Aș respecta legea și aș explica decizia pe înțelesul omului, în scris.", "stage": decision["stage"]}]
        decision = store.answer(interview_id, rows[-1]["message"])
        if decision["done"]:
            break
    assert decision["done"] and set(speakers) == {"psiholog", "procuror"} == set(store.members(interview_id))
    assert 5 <= len(speakers) <= 7
    report = only_members(grade_transcript(rows), store.members(interview_id))
    assert [m["id"] for m in report["members"]] == ["psiholog", "procuror"] and "celor 2 membri" in report["grade_method"]


def test_simultaneous_confirmations_grant_one_payment_once(ledger):
    import threading
    code = new_code()
    threads = [threading.Thread(target=ledger.fulfil, args=(paid(code),)) for _ in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert ledger.state(code, "x")["sessions"] == 5
