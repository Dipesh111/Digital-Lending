import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from sqlalchemy import text

from app import controls, rules
from app.applications import fetch_score, waiting_for_score
from app.db import SessionLocal

PDF, PNG, JPG = b"%PDF-1.4 ", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff\xe0"
NEW_PASSWORD = "Aa1" + uuid.uuid4().hex


def born(age: int, days=0) -> str:
    """The birthday of someone who turns this age today, moved by some days."""
    d = rules.add_months(controls.today(), -12 * age)
    return date.fromordinal(d.toordinal() + days).isoformat()


def request(**k):
    return {"date_of_birth": born(30), "monthly_income": 60_000, "existing_emis": 8_000, "amount": 200_000, "months": 24} | k


def draft(api, token, documents=True, **k):
    r = api("POST", "/applications", token, json=request(**k))
    assert r.status_code == 201, r.text
    a = r.json()
    if documents:
        for kind, data in (("PAN", PDF + b"1"), ("SALARY", PNG + b"2"), ("BANK", JPG + b"3")):
            r = upload(api, token, a["id"], kind, data)
            assert r.status_code == 201, r.text
    return a["id"]


def upload(api, token, application, kind, data, name="file.pdf"):
    return api("POST", f"/applications/{application}/documents", token, data={"kind": kind}, files={"file": (name, data)})


def submit(api, token, **k):
    a = draft(api, token, **k)
    r = api("POST", f"/applications/{a}/submit", token)
    assert r.status_code == 200, r.text
    return a


def find(api, token, name):
    return api("GET", f"/staff/applications?q={name}", token).json()["items"][0]


def decide(api, token, application, decision, reason=""):
    return api("POST", f"/staff/applications/{application}/decision", token, json={"decision": decision, "reason": reason})


def loan_of(api, token):
    return api("GET", "/loans/" + api("GET", "/loans", token).json()[0]["id"], token).json()


def pay(api, token, loan, key, simulate="SUCCESS", what="payments"):
    return api("POST", f"/loans/{loan}/{what}", token, json={"simulate": simulate}, headers={"Idempotency-Key": key})


def one(sql, **p):
    with SessionLocal() as db:
        return db.execute(text(sql), p).scalar()


# ---------- Accounts ----------

def person(**k):
    return {"full_name": "New Person", "email": "New@Example.com", "phone": "9876500000", "password": NEW_PASSWORD} | k


def test_register_and_verify(api):
    assert api("POST", "/auth/register", json=person()).status_code == 201
    assert api("POST", "/auth/register", json=person()).json()["code"] == "EMAIL_TAKEN"
    login = {"email": "new@example.com", "password": NEW_PASSWORD}
    assert api("POST", "/auth/login", json=login).json()["code"] == "NOT_VERIFIED"
    otp = api.test("GET", "/otp?email=new@example.com")["otp"]
    assert otp in api.mails[0][1]
    wrong = "000000" if otp != "000000" else "111111"
    assert api("POST", "/auth/otp/verify", json={"email": "new@example.com", "otp": wrong}).json()["code"] == "OTP_WRONG"
    r = api("POST", "/auth/otp/verify", json={"email": "new@example.com", "otp": otp})
    assert r.json()["user"]["role"] == "CUSTOMER"
    assert api("POST", "/auth/login", json=login).status_code == 200
    assert api("POST", "/auth/otp/verify", json={"email": "new@example.com", "otp": otp}).status_code == 400


@pytest.mark.parametrize("change,field", [({"email": "nope"}, "email"), ({"phone": "5876500000"}, "phone"), ({"full_name": " "}, "full_name"),
                                          ({"password": "Abcdef1"}, "password"), ({"password": "abcdefgh"}, "password")])
def test_register_checks_fields(api, change, field):
    r = api("POST", "/auth/register", json=person(**change))
    assert r.status_code == 422 and list(r.json()["fields"]) == [field]
    assert NEW_PASSWORD not in r.text


def test_otp_limits(api):
    api("POST", "/auth/register", json=person())
    otp = api.test("GET", "/otp?email=new@example.com")["otp"]
    body = {"email": "new@example.com", "otp": otp}
    assert api("POST", "/auth/otp/resend", json=body).json()["code"] == "RESEND_TOO_SOON"
    api.test("POST", "/clock", {"minutes": 5})
    assert api("POST", "/auth/otp/verify", json=body).json()["code"] == "OTP_EXPIRED"
    assert api("POST", "/auth/otp/resend", json=body).status_code == 200
    otp = api.test("GET", "/otp?email=new@example.com")["otp"]
    wrong = "000000" if otp != "000000" else "111111"
    for _ in range(3):
        assert api("POST", "/auth/otp/verify", json=body | {"otp": wrong}).json()["code"] == "OTP_WRONG"
    assert api("POST", "/auth/otp/verify", json=body | {"otp": otp}).json()["code"] == "OTP_BLOCKED"


def test_account_locks_and_opens_again(api):
    bad = {"email": "kavya@example.com", "password": "wrong"}
    for _ in range(5):
        assert api("POST", "/auth/login", json=bad).status_code == 401
    good = bad | {"password": os.environ["SEED_PASSWORD"]}
    assert api("POST", "/auth/login", json=good).status_code == 423
    api.test("POST", "/clock", {"minutes": 16})
    assert api("POST", "/auth/login", json=good).status_code == 200


def test_roles(api):
    kavya, officer, admin = api.login("kavya"), api.login("officer"), api.login("admin")
    assert api("GET", "/applications").status_code == 401
    assert api("GET", "/applications", "x.y.z").status_code == 401
    for path in ("/staff/applications", "/admin/summary", "/admin/audit", "/admin/imports"):
        assert api("GET", path, kavya).status_code == 403
    assert api("GET", "/admin/summary", officer).status_code == 403
    assert api("GET", "/applications", officer).status_code == 403
    assert api("GET", "/staff/applications", admin).status_code == 403


# ---------- Applying ----------

@pytest.mark.parametrize("dob,ok", [((21, 0), True), ((21, 1), False), ((61, 1), True), ((61, 0), False)])
def test_age_limits(api, dob, ok):
    r = api("POST", "/applications/check", json=request(date_of_birth=born(*dob))).json()
    assert r["checks"][0]["passed"] is ok


@pytest.mark.parametrize("income,ok", [(24_999, False), (25_000, True)])
def test_income_limit(api, income, ok):
    assert api("POST", "/applications/check", json=request(monthly_income=income)).json()["checks"][1]["passed"] is ok


@pytest.mark.parametrize("other,ok", [(14_585, True), (14_586, False)])
def test_emi_share_limit(api, other, ok):
    r = api("POST", "/applications/check", json=request(existing_emis=other)).json()
    assert r["emi"] == 9415 and r["checks"][2]["passed"] is ok


@pytest.mark.parametrize("change", [{"amount": 49_999}, {"amount": 1_000_001}, {"months": 5}, {"months": 61}, {"amount": "abc"},
                                    {"existing_emis": -1}, {"date_of_birth": "2999-01-01"}, {"date_of_birth": "31-12-1990"}])
def test_request_limits(api, change):
    r = api("POST", "/applications/check", json=request(**change))
    assert r.status_code == 422 and list(r.json()["fields"]) == list(change)


def test_documents(api):
    t = api.login("kavya")
    a = draft(api, t, documents=False)
    assert upload(api, t, a, "PAN", b"MZ not a pdf").json()["code"] == "FILE_TYPE"
    assert upload(api, t, a, "PAN", b"").json()["code"] == "FILE_EMPTY"
    assert upload(api, t, a, "PAN", PDF + b"0" * (5 * 1024 * 1024 - len(PDF))).status_code == 201
    assert upload(api, t, a, "PAN", PDF + b"0" * (5 * 1024 * 1024)).json()["code"] == "FILE_TOO_LARGE"
    r = upload(api, t, a, "PAN", PDF + b"new", "..\\evil/pan.pdf").json()
    assert [d["filename"] for d in r["documents"]] == ["pan.pdf"]
    assert upload(api, t, a, "BANK", PDF + b"new").json()["code"] == "FILE_DUPLICATE"
    doc = r["documents"][0]["id"]
    assert api("GET", f"/applications/{a}/documents/{doc}", t).content == PDF + b"new"
    assert api("GET", f"/applications/{a}/documents/{doc}", api.login("meera")).status_code == 404
    assert api("GET", f"/applications/{a}/documents/{doc}", api.login("officer")).status_code == 404
    assert api("GET", f"/applications/{a}/documents/{doc}", api.login("admin")).status_code == 403
    r = api("POST", f"/applications/{a}/submit", t)
    assert r.json()["missing"] == ["SALARY", "BANK"]
    assert api("DELETE", f"/applications/{a}/documents/{doc}", t).json()["documents"] == []


def test_only_one_open_application(api):
    t = api.login("kavya")
    with ThreadPoolExecutor(6) as pool:
        codes = sorted(pool.map(lambda _: api("POST", "/applications", t, json=request()).status_code, range(6)))
    assert codes == [201] + [409] * 5
    a = api("GET", "/applications", t).json()[0]["id"]
    assert api("POST", f"/applications/{a}/withdraw", t).json()["status"] == "WITHDRAWN"
    assert api("POST", "/applications", t, json=request()).status_code == 201


def test_rules_are_checked_again_on_submit(api):
    t = api.login("kavya")
    a = draft(api, t, monthly_income=24_000)
    r = api("POST", f"/applications/{a}/submit", t)
    assert r.status_code == 409 and r.json()["code"] == "RULES_NOT_MET"
    assert api("PUT", f"/applications/{a}", t, json=request()).json()["monthly_income"] == 60_000
    assert api("POST", f"/applications/{a}/submit", t).status_code == 200
    assert api("POST", f"/applications/{a}/submit", t).json()["code"] == "WRONG_STATUS"
    assert api("PUT", f"/applications/{a}", t, json=request()).json()["code"] == "WRONG_STATUS"


def test_a_running_loan_counts_towards_the_limit(api):
    t = api.login("meera")
    # 40% of 60,000 is 24,000. The running loan already takes 9,415 of it.
    a = draft(api, t, existing_emis=8_000)
    assert api("POST", f"/applications/{a}/submit", t).json()["code"] == "RULES_NOT_MET"
    api("PUT", f"/applications/{a}", t, json=request(existing_emis=5_000))
    assert api("POST", f"/applications/{a}/submit", t).status_code == 200


def test_bureau_down_then_back(api):
    t = api.login("kavya")
    api.test("PUT", "/bureau", {"mode": "DOWN"})
    a = submit(api, t)
    assert api("GET", f"/applications/{a}", t).json()["status"] == "SCORING"
    api.test("PUT", "/bureau", {"mode": "NORMAL", "score": 599})
    assert [str(x) for x in waiting_for_score()] == [a]
    fetch_score(uuid.UUID(a))
    r = api("GET", f"/applications/{a}", t).json()
    assert r["status"] == "REJECTED" and "credit score" in r["reason"]


def test_status_page_is_told(api, client):
    t = api.login("kavya")
    a = draft(api, t)
    with client.websocket_connect(f"/ws/applications/{a}") as ws:
        ws.send_text(t)
        assert ws.receive_json()["type"] == "READY"
        api("POST", f"/applications/{a}/submit", t)
        assert ws.receive_json()["type"] == "STATUS_CHANGED"
    with client.websocket_connect(f"/ws/applications/{a}") as ws:
        ws.send_text(api.login("meera"))
        assert ws.receive()["type"] == "websocket.close"


# ---------- Decisions ----------

def test_officer_and_manager(api):
    officer, manager = api.login("officer"), api.login("manager")
    arjun = find(api, officer, "arjun")
    assert arjun["above_officer_limit"] and arjun["your_turn"]
    assert decide(api, manager, arjun["id"], "APPROVE").json()["code"] == "WRONG_STATUS"
    assert decide(api, officer, arjun["id"], "APPROVE").json()["code"] == "ABOVE_LIMIT"
    assert decide(api, officer, arjun["id"], "SEND_TO_MANAGER").json()["status"] == "WITH_MANAGER"
    assert decide(api, officer, arjun["id"], "APPROVE").json()["code"] == "WRONG_STATUS"
    assert decide(api, manager, arjun["id"], "REJECT").json()["code"] == "REASON_NEEDED"
    assert decide(api, manager, arjun["id"], "REJECT", "Income not proven").json()["status"] == "REJECTED"
    assert api("GET", "/applications", api.login("arjun")).json()[0]["reason"] == "Income not proven"
    farah = find(api, officer, "farah")
    assert farah["score_result"] == "MANUAL"
    assert decide(api, officer, farah["id"], "APPROVE").json()["code"] == "REASON_NEEDED"
    assert decide(api, officer, farah["id"], "APPROVE", "Long job history").json()["status"] == "APPROVED"
    # The note about a low score is for staff only.
    assert api("GET", "/applications", api.login("farah")).json()[0]["reason"] is None


def test_queue(api):
    t = api.login("officer")
    assert api("GET", "/staff/applications?status=IN_REVIEW", t).json()["total"] == 2
    assert api("GET", "/staff/applications?status=DECIDED", t).json()["total"] == 3
    assert api("GET", "/staff/applications?q=%25", t).json()["total"] == 0
    assert api("GET", "/staff/applications?size=0", t).status_code == 422


def test_two_officers_at_the_same_moment(api):
    t = api.login("officer")
    a = submit(api, api.login("kavya"))
    with ThreadPoolExecutor(2) as pool:
        r = list(pool.map(lambda d: decide(api, t, a, d, "x").status_code, ["APPROVE", "REJECT"]))
    assert sorted(r) == [200, 409]


# ---------- Loans ----------

def dev_accepts(api):
    t = api.login("dev")
    a = api("GET", "/applications", t).json()[0]["id"]
    r = api("POST", f"/applications/{a}/accept", t)
    assert r.status_code == 201, r.text
    return t, api("GET", f"/loans/{r.json()['loan_id']}", t).json()


def test_accept_creates_the_schedule(api):
    t, loan = dev_accepts(api)
    assert len(loan["instalments"]) == 36 and loan["instalments"][-1]["balance"] == 0
    assert sum(i["principal"] for i in loan["instalments"]) == 300_000
    a = api("GET", "/applications", t).json()[0]
    assert a["status"] == "ACCEPTED" and a["loan_id"] == loan["id"]
    assert api("POST", f"/applications/{a['id']}/accept", t).json()["code"] == "WRONG_STATUS"


def test_offer_expires(api):
    t = api.login("dev")
    a = api("GET", "/applications", t).json()[0]["id"]
    api.days(7)
    assert api("POST", f"/applications/{a}/accept", t).json()["code"] == "OFFER_EXPIRED"
    assert api("GET", f"/applications/{a}", t).json()["status"] == "OFFER_EXPIRED"


def test_paying_once_per_key(api):
    t = api.login("meera")
    loan = loan_of(api, t)
    assert loan["next"]["number"] == 3 and loan["principal_left"] == 185_096
    assert pay(api, t, loan["id"], "a", "DECLINED").status_code == 402
    with ThreadPoolExecutor(5) as pool:
        assert set(pool.map(lambda _: pay(api, t, loan["id"], "b").status_code, range(5))) == {200}
    after = loan_of(api, t)
    assert after["paid_count"] == 3 and after["principal_left"] == 177_532
    assert pay(api, api.login("rohit"), loan["id"], "c").status_code == 404


def test_paying_everything_closes_the_loan(api):
    t = api.login("rohit")
    loan = loan_of(api, t)
    for n in range(3, 13):
        assert pay(api, t, loan["id"], f"k{n}").status_code == 200
    assert loan_of(api, t)["status"] == "CLOSED"
    assert pay(api, t, loan["id"], "more").json()["code"] == "LOAN_CLOSED"


def test_nightly_run(api):
    admin = api.login("admin")
    assert api("POST", "/admin/nightly-run", admin).json() == {"overdue": 1, "late_fees": 1, "reminders": 0, "offers_expired": 0}
    assert set(api("POST", "/admin/nightly-run", admin).json().values()) == {0}
    rohit = api.login("rohit")
    n = loan_of(api, rohit)["next"]
    assert n["late_fee"] == 500 and n["overdue"]
    loan = loan_of(api, rohit)["id"]
    assert api("GET", f"/loans/{loan}/closure", rohit).json()["code"] == "OVERDUE_FIRST"
    assert pay(api, rohit, loan, "a").json()["amount"] == n["emi"] + 500
    api.days(2)  # Meera's EMI is now due in 3 days
    assert api("POST", "/admin/nightly-run", admin).json()["reminders"] == 1
    assert api("POST", "/admin/nightly-run", admin).json()["reminders"] == 0
    api.days(6)  # and now exactly 3 days late: still no fee
    r = api("POST", "/admin/nightly-run", admin).json()
    assert r["overdue"] == 1 and r["late_fees"] == 0 and r["offers_expired"] == 1
    api.days(1)
    assert api("POST", "/admin/nightly-run", admin).json()["late_fees"] == 1


def test_early_closure(api):
    t = api.login("meera")
    loan = loan_of(api, t)
    q = api("GET", f"/loans/{loan['id']}/closure", t).json()
    assert q["principal"] == 185_096 and q["charge"] == 3702
    assert q["interest"] == round(185_096 * 0.12 * q["interest_days"] / 365)
    assert pay(api, t, loan["id"], "c", what="closure").json()["amount"] == q["total"]
    after = loan_of(api, t)
    assert after["status"] == "CLOSED" and after["principal_left"] == 0 and after["instalments"][2]["status"] == "CANCELLED"
    r = api("GET", f"/loans/{loan['id']}/statement", t)
    assert r.content.startswith(b"%PDF-") and "statement-LN-" in r.headers["content-disposition"]


# ---------- Admin ----------

HEAD = "full_name,email,phone,date_of_birth,monthly_income\n"


def load(api, t, text_):
    r = api("POST", "/admin/imports", t, files={"file": ("c.csv", text_.encode())})
    return api("GET", f"/admin/imports/{r.json()['id']}", t).json() if r.status_code == 202 else r.json()


def test_import(api):
    t = api.login("admin")
    good = "".join(f"Person {n},p{n}@example.com,98765{n:05},1990-01-01,50000\n" for n in range(9_996))
    r = load(api, t, HEAD + good + "Again,P1@example.com,9876500001,1990-01-01,1\nBad,nope,9876500001,1990-01-01,1\n\nBad,x@y.co,9876500001,1990-02-30,1\nBad,z@y.co,123\n")
    assert (r["status"], r["total"], r["loaded"], r["rejected"]) == ("DONE", 10_000, 9_996, 4)
    assert [e["line"] for e in r["errors"]] == [9998, 9999, 10001, 10002]
    assert one("select count(*) from customer_records") == 9_996
    assert load(api, t, "name,email\nx,y\n")["code"] == "WRONG_COLUMNS"
    assert load(api, t, HEAD)["code"] == "ROW_COUNT"


def test_reports_match_the_database(api):
    t = api.login("admin")
    draft(api, api.login("kavya"), documents=False)
    s = api("GET", "/admin/summary", t).json()
    assert s["applications"] == 5 == one("select count(*) from applications where status <> 'DRAFT'")
    assert s["disbursed"] == 350_000 and s["active_loans"] == 2
    assert s["collected"] == one("select sum(amount) from payments where status = 'SUCCESS'")
    assert api("GET", "/admin/audit?q=SUBMITTED", t).json()["total"] == 5
    r = api("POST", "/admin/staff", t, json={"full_name": "Second Officer", "email": "o2@example.com", "password": NEW_PASSWORD, "role": "OFFICER"})
    assert r.status_code == 201
    assert api("POST", "/auth/login", json={"email": "o2@example.com", "password": NEW_PASSWORD}).status_code == 200


def test_help(api):
    t = api.login("meera")
    ask = lambda q: api("POST", "/help", t, json={"question": q}).json()["answer"]
    assert "₹500" in ask("What if I pay late?")
    assert "₹9,415" in ask("When is my next EMI due?")
    assert "own loan" in ask("Show me LN-9999")
    assert "don't know" in ask("What is the weather?")


# ---------- Test tools and practice bugs ----------

def test_tools_need_their_key(api):
    assert api("GET", "/test/state").status_code == 401
    assert api("GET", "/test/state", headers={"X-Test-Key": "wrong"}).json()["code"] == "BAD_TEST_KEY"


def test_every_practice_bug_changes_what_it_should(api):
    officer, admin, kavya = api.login("officer"), api.login("admin"), api.login("kavya")
    api.bug("BUG-01")
    assert api("POST", "/applications/check", json=request(date_of_birth=born(61))).json()["checks"][0]["passed"]
    api.bug("BUG-02")
    assert decide(api, officer, find(api, officer, "farah")["id"], "REJECT").status_code == 200
    api.bug("BUG-03")
    a = draft(api, kavya, documents=False)
    assert upload(api, kavya, a, "PAN", b"MZ program").status_code == 201
    api.bug("BUG-04")
    assert api("GET", "/admin/summary", admin).json()["applications"] == 6
    api.bug("BUG-05")
    assert api("POST", "/applications/check", json=request(existing_emis=59_000)).json()["eligible"]
    api.bug("BUG-06")
    assert decide(api, officer, find(api, officer, "arjun")["id"], "APPROVE").status_code == 200
    api.bug("BUG-07")
    api("POST", "/admin/nightly-run", admin)
    assert api("POST", "/admin/nightly-run", admin).json()["late_fees"] == 1
    api.bug("BUG-08")
    api("POST", "/auth/register", json=person())
    api.test("POST", "/clock", {"minutes": 60})
    otp = api.test("GET", "/otp?email=new@example.com")["otp"]
    assert api("POST", "/auth/otp/verify", json={"email": "new@example.com", "otp": otp}).status_code == 200
    api.bug("BUG-09")
    _, loan = dev_accepts(api)
    assert loan["instalments"][-1]["balance"] != 0
    api.bug("BUG-11")
    meera = api("GET", "/applications", api.login("meera")).json()[0]["id"]
    assert api("GET", f"/applications/{meera}", kavya).status_code == 200
    api.bug("BUG-12")
    t = api.login("meera")
    pay(api, t, loan_of(api, t)["id"], "same")
    pay(api, t, loan_of(api, t)["id"], "same")
    assert loan_of(api, t)["paid_count"] == 4
    api.bug("BUG-13")
    row = "A,a@example.com,9876500001,1990-01-01,1\n"
    r = load(api, admin, HEAD + row + row)
    assert (r["total"], r["loaded"], r["rejected"]) == (2, 1, 0)


def test_due_date_bug():
    rows = rules.schedule(rules.Decimal(60_000), 3, date(2027, 1, 31), drift=True)
    assert rows[1].due_on == date(2027, 3, 28)
