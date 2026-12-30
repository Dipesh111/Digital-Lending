"""The help assistant. It answers from fixed rules and the customer's own loan. It is not an AI model."""
import re
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select

from . import rules
from .accounts import Db, needs
from .loans import next_due, principal_left
from .models import Application, Loan, User

router = APIRouter(tags=["Help"])


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


@router.post("/help")
def ask(body: Question, user: Annotated[User, needs("CUSTOMER")], db: Db):
    q = body.question.lower()
    has = lambda *words: any(re.search(rf"\b{w}", q) for w in words)
    loan = db.scalar(select(Loan).where(Loan.user_id == user.id, Loan.status == "ACTIVE").order_by(Loan.started_on.desc()))
    refs = {r.upper() for r in re.findall(r"\bln-\d+", q)}
    own = {f"LN-{n}" for n in db.scalars(select(Application.number).where(Application.user_id == user.id))}
    if refs - own or has("someone else", "another customer", "other customer"):
        return {"answer": "I can only talk about your own loan. I cannot share another customer's details.", "source": "Privacy rules"}
    if has("late", "miss", "penalt", "overdue"):
        return {"answer": "You have 3 days after the due date. After that, a late fee of ₹500 is added once for that EMI.", "source": "Loan rules, late payment"}
    if has("close", "closure", "foreclos", "prepay"):
        return {"answer": "You can close your loan early on the Repayments page. You pay the principal left, interest up to today and a 2% charge.", "source": "Loan rules, early closure"}
    if has("guarantee", "will i get", "will my", "approved"):
        return {"answer": "I cannot promise that. A loan officer decides after checking your age, income, credit score and EMIs.", "source": "Loan rules, decisions"}
    if has("next emi", "due", "how much", "balance", "left", "owe"):
        n = next_due(loan) if loan else None
        if n is None:
            return {"answer": "You have no loan to repay right now.", "source": "Your loans"}
        return {"answer": f"Your next EMI of {rules.inr(n.emi + n.late_fee)} is due on {n.due_on:%d %b %Y}. The principal left is {rules.inr(principal_left(loan))}.",
                "source": "Your repayment schedule"}
    if has("document", "upload", "file"):
        return {"answer": "You need your PAN card, last 3 salary slips and a 6-month bank statement, as PDF, JPG or PNG files of up to 5 MB.", "source": "Loan rules, documents"}
    if has("eligib", "age", "income", "rule", "qualif"):
        return {"answer": "You must be 21 to 60 years old, earn ₹25,000 or more a month, and keep all your EMIs within 40% of your income.", "source": "Loan rules, eligibility"}
    if has("interest", "rate"):
        return {"answer": "The interest rate is 12% a year on the principal that is left.", "source": "Loan rules, interest"}
    return {"answer": "I don't know that one. Try asking about EMIs, late fees, documents, eligibility, interest or closing a loan.", "source": None}
