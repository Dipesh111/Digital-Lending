"""Running loans: schedule, repayments, early closure, statement and the nightly run."""
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Response
from fpdf import FPDF
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config as c
from . import controls, rules, tasks
from .accounts import Db, audit, needs
from .config import settings
from .controls import Bug
from .db import SessionLocal
from .errors import AppError, not_found
from .models import Application, Instalment, Loan, Payment, User

router = APIRouter(prefix="/loans", tags=["Loans and repayments"])
Customer = Annotated[User, needs("CUSTOMER")]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=80)]


class PayIn(BaseModel):
    # What the fake payment service should answer. Only used in test mode.
    simulate: Literal["SUCCESS", "DECLINED"] = "SUCCESS"


def start_loan(db: Session, a: Application, day: date) -> Loan:
    rows = rules.schedule(Decimal(a.amount), a.months, day, fix_last=not controls.on(Bug.LAST_EMI_NOT_ADJUSTED),
                          drift=controls.on(Bug.DUE_DATE_DRIFT))
    loan = Loan(application_id=a.id, user_id=a.user_id, reference=a.reference, principal=a.amount, months=a.months, emi=a.emi,
                status="ACTIVE", started_on=day)
    loan.instalments = [Instalment(number=r.number, due_on=r.due_on, emi=int(r.emi), interest=int(r.interest),
                                   principal=int(r.principal), balance=int(r.balance), late_fee=0, status="DUE") for r in rows]
    db.add(loan)
    db.flush()
    return loan


def principal_left(loan: Loan) -> int:
    paid = [i for i in loan.instalments if i.status == "PAID"]
    return 0 if loan.status == "CLOSED" else paid[-1].balance if paid else loan.principal


def next_due(loan: Loan) -> Instalment | None:
    return next((i for i in loan.instalments if i.status in ("DUE", "OVERDUE")), None)


def payment_view(p: Payment) -> dict:
    return {"id": p.id, "kind": p.kind, "instalment_number": p.instalment_number, "amount": p.amount, "status": p.status,
            "created_at": p.created_at}


def view(loan: Loan, full=True) -> dict:
    n = next_due(loan)
    out = {"id": loan.id, "reference": loan.reference, "status": loan.status, "principal": loan.principal, "months": loan.months,
           "emi": loan.emi, "started_on": loan.started_on, "closed_on": loan.closed_on, "principal_left": principal_left(loan),
           "paid_count": sum(i.status == "PAID" for i in loan.instalments),
           "next": n and {"number": n.number, "due_on": n.due_on, "emi": n.emi, "late_fee": n.late_fee, "to_pay": n.emi + n.late_fee,
                          "overdue": n.status == "OVERDUE"}}
    if full:
        out["instalments"] = [{k: getattr(i, k) for k in ("number", "due_on", "emi", "interest", "principal", "balance", "late_fee",
                                                          "status", "paid_on")} for i in loan.instalments]
        out["payments"] = [payment_view(p) for p in loan.payments]
    return out


def mine(db: Session, user: User, loan_id: uuid.UUID, lock=False) -> Loan:
    q = select(Loan).where(Loan.id == loan_id, Loan.user_id == user.id)
    loan = db.scalar(q.with_for_update() if lock else q)
    if loan is None:
        raise not_found("Loan")
    return loan


def closure(loan: Loan) -> dict:
    """What closing the loan today costs: the principal, interest for the days since the last paid date, and 2%."""
    if loan.status != "ACTIVE":
        raise AppError(409, "LOAN_CLOSED", "This loan is already closed.")
    today = controls.today()
    if any(i.status in ("DUE", "OVERDUE") and i.due_on < today for i in loan.instalments):
        raise AppError(409, "OVERDUE_FIRST", "Pay your overdue EMIs before you close this loan.")
    paid = [i for i in loan.instalments if i.status == "PAID"]
    since = paid[-1].due_on if paid else loan.started_on
    left, days = principal_left(loan), max(0, (today - since).days)
    interest = int(rules.rupees(Decimal(left) * c.ANNUAL_RATE / 100 * days / 365))
    charge = int(rules.rupees(Decimal(left) * c.CLOSURE_CHARGE_PERCENT / 100))
    return {"principal": left, "interest_days": days, "interest": interest, "charge": charge, "total": left + interest + charge}


def _pay(db: Session, loan: Loan, key: str, kind: str, amount: int, body: PayIn, number: int | None = None) -> Payment:
    declined = settings.test_mode and body.simulate == "DECLINED"
    p = Payment(loan_id=loan.id, instalment_number=number, kind=kind, amount=amount, idempotency_key=key,
                status="FAILED" if declined else "SUCCESS", created_at=controls.now())
    db.add(p)
    db.flush()
    return p


def _earlier(db: Session, loan: Loan, key: str) -> Payment | None:
    if controls.on(Bug.DOUBLE_EMI_CHARGE):
        return None
    return db.scalar(select(Payment).where(Payment.loan_id == loan.id, Payment.idempotency_key == key))


@router.get("")
def list_mine(user: Customer, db: Db):
    rows = db.scalars(select(Loan).where(Loan.user_id == user.id).order_by(Loan.started_on.desc(), Loan.reference.desc()))
    return [view(x, full=False) for x in rows]


@router.get("/{loan_id}")
def get(loan_id: uuid.UUID, user: Customer, db: Db):
    return view(mine(db, user, loan_id))


@router.post("/{loan_id}/payments")
def pay(loan_id: uuid.UUID, body: PayIn, key: Key, user: Customer, db: Db, response: Response):
    """Pays the oldest unpaid EMI with its late fee. The same key again returns the first result. 402 means declined."""
    loan = mine(db, user, loan_id, lock=True)
    p = _earlier(db, loan, key)
    if p is None:
        i = next_due(loan)
        if loan.status != "ACTIVE" or i is None:
            raise AppError(409, "LOAN_CLOSED", "This loan is already closed.")
        p = _pay(db, loan, key, "EMI", i.emi + i.late_fee, body, i.number)
        if p.status == "SUCCESS":
            i.status, i.paid_on = "PAID", controls.today()
            audit(db, user.email, "EMI_PAID", loan.reference, number=i.number, amount=p.amount)
            if next_due(loan) is None:
                loan.status, loan.closed_on = "CLOSED", controls.today()
                audit(db, "system", "LOAN_CLOSED", loan.reference)
        db.commit()
        if p.status == "SUCCESS":
            tasks.send(tasks.email, user.email, f"{loan.reference}: payment received",
                       f"Hello {user.full_name},\n\nWe received {rules.inr(p.amount)} for EMI {i.number} of {loan.months}.")
    response.status_code = 402 if p.status == "FAILED" else 200
    return payment_view(p)


@router.get("/{loan_id}/closure")
def closure_quote(loan_id: uuid.UUID, user: Customer, db: Db):
    return closure(mine(db, user, loan_id))


@router.post("/{loan_id}/closure")
def close(loan_id: uuid.UUID, body: PayIn, key: Key, user: Customer, db: Db, response: Response):
    loan = mine(db, user, loan_id, lock=True)
    p = _earlier(db, loan, key)
    if p is None:
        p = _pay(db, loan, key, "CLOSURE", closure(loan)["total"], body)
        if p.status == "SUCCESS":
            for i in loan.instalments:
                if i.status == "DUE":
                    i.status = "CANCELLED"
            loan.status, loan.closed_on = "CLOSED", controls.today()
            audit(db, user.email, "CLOSED_EARLY", loan.reference, amount=p.amount)
        db.commit()
    response.status_code = 402 if p.status == "FAILED" else 200
    return payment_view(p)


@router.get("/{loan_id}/statement")
def statement(loan_id: uuid.UUID, user: Customer, db: Db):
    loan = mine(db, user, loan_id)
    pdf = FPDF()
    pdf.set_title(f"Loan statement {loan.reference}")
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 20)
    pdf.cell(0, 12, "Loan statement", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=11)
    # The built-in PDF fonts have no rupee sign and only Western letters.
    name = user.full_name.encode("latin-1", "replace").decode("latin-1")
    for line in (f"{name}, loan {loan.reference}", f"Amount Rs {rules.inr(loan.principal)[1:]} for {loan.months} months at 12% a year",
                 f"Started on {loan.started_on:%d %b %Y}. Principal left Rs {rules.inr(principal_left(loan))[1:]}",
                 f"Statement date {controls.today():%d %b %Y}"):
        pdf.cell(0, 7, line, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)
    pdf.set_font("Helvetica", size=9)
    with pdf.table(col_widths=(8, 20, 16, 16, 16, 20, 14, 18), text_align=("LEFT", "LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "LEFT")) as t:
        t.row(("No.", "Due date", "EMI", "Interest", "Principal", "Balance", "Late fee", "Status"))
        for i in loan.instalments:
            t.row((str(i.number), f"{i.due_on:%d %b %Y}", rules.inr(i.emi)[1:], rules.inr(i.interest)[1:], rules.inr(i.principal)[1:], rules.inr(i.balance)[1:],
                   rules.inr(i.late_fee)[1:], i.status.capitalize()))
    return Response(bytes(pdf.output()), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="statement-{loan.reference}.pdf"'})


def run_nightly() -> dict:
    """Marks late EMIs, adds late fees, sends reminders and ends old offers. Running it twice on one day changes nothing more."""
    today = controls.today()
    done = {"overdue": 0, "late_fees": 0, "reminders": 0, "offers_expired": 0}
    mails: list[tuple] = []
    with SessionLocal() as db:
        # Locks the loan first, as a payment does, so the two never touch one EMI together.
        due = (Instalment.status.in_(["DUE", "OVERDUE"])) & (Instalment.due_on <= today + timedelta(days=3))
        ids = db.scalars(select(Instalment.loan_id).where(due).distinct().order_by(Instalment.loan_id)).all()
        for loan in db.scalars(select(Loan).where(Loan.id.in_(ids), Loan.status == "ACTIVE").order_by(Loan.id).with_for_update()):
            user = db.get(User, loan.user_id)
            for i in loan.instalments:
                if i.status not in ("DUE", "OVERDUE"):
                    continue
                if i.due_on < today and i.status == "DUE":
                    i.status = "OVERDUE"
                    done["overdue"] += 1
                if i.due_on + timedelta(days=c.GRACE_DAYS) < today and (i.late_fee == 0 or controls.on(Bug.LATE_FEE_REPEATED)):
                    i.late_fee += int(c.LATE_FEE)
                    done["late_fees"] += 1
                    audit(db, "system", "LATE_FEE", loan.reference, number=i.number, amount=int(c.LATE_FEE))
                if today <= i.due_on <= today + timedelta(days=3) and i.reminded_on is None:
                    i.reminded_on = today
                    done["reminders"] += 1
                    mails.append((user.email, f"{loan.reference}: EMI due on {i.due_on:%d %b}",
                                  f"Hello {user.full_name},\n\nYour EMI of {rules.inr(i.emi)} is due on {i.due_on:%d %b %Y}."))
        old = select(Application).where(Application.status == "APPROVED",
                                        Application.decided_at <= controls.now() - timedelta(days=c.OFFER_DAYS)).with_for_update()
        for a in db.scalars(old):
            a.status = "OFFER_EXPIRED"
            done["offers_expired"] += 1
            audit(db, "system", "OFFER_EXPIRED", a.reference)
        db.commit()
    for m in mails:
        tasks.send(tasks.email, *m)
    return done
