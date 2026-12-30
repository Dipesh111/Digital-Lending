"""Loan applications, from draft to decision."""
import hashlib
import logging
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import FileResponse
from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import config as c
from . import controls, rules, tasks
from .accounts import Db, Me, audit, needs
from .config import settings
from .controls import Bug
from .db import SessionLocal
from .errors import AppError, not_found
from .models import Application, Document, Loan, User

log = logging.getLogger("app")
router = APIRouter(tags=["Applications"])
staff = APIRouter(prefix="/staff", tags=["Loan officers and managers"])
CHANNEL = "dl:applications"
KINDS = {"PAN": "PAN card", "SALARY": "Last 3 salary slips", "BANK": "6-month bank statement"}
SIGNATURES = {b"%PDF-": "application/pdf", b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png"}


def _past(v: date) -> date:
    if v >= controls.today() or v.year < 1900:
        raise ValueError("Enter a valid date of birth.")
    return v


class Request(BaseModel):
    date_of_birth: Annotated[date, AfterValidator(_past)]
    monthly_income: int = Field(ge=0, le=100_000_000)
    existing_emis: int = Field(ge=0, le=100_000_000)
    amount: int = Field(ge=c.MIN_AMOUNT, le=c.MAX_AMOUNT)
    months: int = Field(ge=c.MIN_MONTHS, le=c.MAX_MONTHS)


class DecisionIn(BaseModel):
    decision: Literal["APPROVE", "REJECT", "SEND_TO_MANAGER"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""


def check_rules(r, own_emis: int = 0) -> dict:
    """The three rules. own_emis are the EMIs of loans the customer already has with us."""
    new = int(rules.emi(Decimal(r.amount), r.months))
    age = rules.age_on(r.date_of_birth, controls.today())
    other = 0 if controls.on(Bug.OTHER_EMIS_IGNORED) else r.existing_emis + own_emis
    share = rules.emi_share(Decimal(other), Decimal(new), Decimal(r.monthly_income)) if r.monthly_income else None
    top_age = c.MAX_AGE + controls.on(Bug.AGE_61_ACCEPTED)
    checks = [
        {"rule": "AGE", "label": f"Age {c.MIN_AGE} to {c.MAX_AGE}", "passed": c.MIN_AGE <= age <= top_age, "value": age},
        {"rule": "INCOME", "label": f"Income {rules.inr(c.MIN_INCOME)} or more", "passed": r.monthly_income >= c.MIN_INCOME, "value": r.monthly_income},
        {"rule": "EMI_SHARE", "label": "All EMIs within 40% of income", "passed": share is not None and share <= c.MAX_EMI_SHARE,
         "value": None if share is None else round(float(share), 2)},
    ]
    return {"emi": new, "emi_share": checks[2]["value"], "own_emis": own_emis, "checks": checks,
            "eligible": all(x["passed"] for x in checks)}


def own_emis(db: Session, user_id: uuid.UUID) -> int:
    return db.scalar(select(func.coalesce(func.sum(Loan.emi), 0)).where(Loan.user_id == user_id, Loan.status == "ACTIVE"))


def view(db: Session, a: Application) -> dict:
    loan = db.scalar(select(Loan.id).where(Loan.application_id == a.id)) if a.status == "ACCEPTED" else None
    until = (a.decided_at + timedelta(days=c.OFFER_DAYS)) if a.status == "APPROVED" else None
    return {
        "id": a.id, "reference": a.reference, "status": a.status, "date_of_birth": a.date_of_birth,
        "monthly_income": a.monthly_income, "existing_emis": a.existing_emis, "amount": a.amount, "months": a.months,
        "emi": a.emi, "emi_share": a.emi_share, "reason": a.reason if a.status == "REJECTED" else None,
        "created_at": a.created_at, "submitted_at": a.submitted_at, "decided_at": a.decided_at, "offer_until": until, "loan_id": loan,
        "documents": [{"id": d.id, "kind": d.kind, "filename": d.filename, "size": d.size} for d in a.documents],
        "missing_documents": [k for k in KINDS if k not in {d.kind for d in a.documents}],
    }


def changed(application_id: uuid.UUID) -> None:
    """Tells open status pages to look again."""
    try:
        controls.store.publish(CHANNEL, str(application_id))
    except Exception:
        log.exception("Could not announce a status change")


def mine(db: Session, user: User, application_id: uuid.UUID, lock=False) -> Application:
    """Someone else's application looks exactly like one that does not exist."""
    q = select(Application).where(Application.id == application_id)
    a = db.scalar(q.with_for_update() if lock else q)
    if a is None or a.user_id != user.id and (lock or not controls.on(Bug.READ_OTHERS_APPLICATION)):
        raise not_found("Application")
    return a


def needs_status(a: Application, *statuses: str, message: str) -> None:
    if a.status not in statuses:
        raise AppError(409, "WRONG_STATUS", message)


def path_of(document_id: uuid.UUID) -> Path:
    return settings.storage_dir / "documents" / str(document_id)


# ---------- Customer ----------

@router.get("/calculator")
def calculator(amount: int, months: int):
    if not (c.MIN_AMOUNT <= amount <= c.MAX_AMOUNT and c.MIN_MONTHS <= months <= c.MAX_MONTHS):
        raise AppError(422, "VALIDATION_FAILED", "Use ₹50,000 to ₹10,00,000 and 6 to 60 months.")
    rows = rules.schedule(Decimal(amount), months, controls.today())
    interest = int(sum(r.interest for r in rows))
    return {"emi": int(rows[0].emi), "interest": interest, "total": amount + interest}


@router.post("/applications/check")
def check(body: Request):
    """Tells anyone whether they meet the rules, without saving anything."""
    return check_rules(body)


@router.post("/applications", status_code=201)
def create(body: Request, user: Annotated[User, needs("CUSTOMER")], db: Db):
    a = Application(user_id=user.id, status="DRAFT", created_at=controls.now(), emi=check_rules(body)["emi"], **body.model_dump())
    db.add(a)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "OPEN_APPLICATION", "You already have an open application. Finish or withdraw it first.") from None
    db.refresh(a)
    return view(db, a)


@router.get("/applications")
def list_mine(user: Annotated[User, needs("CUSTOMER")], db: Db):
    rows = db.scalars(select(Application).where(Application.user_id == user.id).order_by(Application.number.desc()))
    return [view(db, a) for a in rows]


@router.get("/applications/{application_id}")
def get(application_id: uuid.UUID, user: Annotated[User, needs("CUSTOMER")], db: Db):
    return view(db, mine(db, user, application_id))


@router.put("/applications/{application_id}")
def update(application_id: uuid.UUID, body: Request, user: Annotated[User, needs("CUSTOMER")], db: Db):
    a = mine(db, user, application_id, lock=True)
    needs_status(a, "DRAFT", message="Only a draft can be changed.")
    for k, v in body.model_dump().items():
        setattr(a, k, v)
    a.emi = check_rules(body)["emi"]
    db.commit()
    return view(db, a)


@router.post("/applications/{application_id}/documents", status_code=201)
def upload(application_id: uuid.UUID, user: Annotated[User, needs("CUSTOMER")], db: Db,
           kind: Annotated[Literal["PAN", "SALARY", "BANK"], Form()], file: Annotated[UploadFile, File()]):
    """PDF, JPG or PNG up to 5 MB. A new file of the same kind replaces the old one."""
    data = file.file.read(c.MAX_FILE_BYTES + 1)
    if not data:
        raise AppError(400, "FILE_EMPTY", "This file is empty.")
    if len(data) > c.MAX_FILE_BYTES:
        raise AppError(413, "FILE_TOO_LARGE", "Use a file of 5 MB or less.")
    # The first bytes say what a file really is. Its name can lie.
    content_type = next((t for s, t in SIGNATURES.items() if data.startswith(s)), None)
    if content_type is None:
        if not controls.on(Bug.FILE_TYPE_NOT_CHECKED):
            raise AppError(415, "FILE_TYPE", "Use a PDF, JPG or PNG file.")
        content_type = "application/octet-stream"
    a = mine(db, user, application_id, lock=True)
    needs_status(a, "DRAFT", message="Documents can only be changed in a draft.")
    digest = hashlib.sha256(data).hexdigest()
    if any(d.sha256 == digest and d.kind != kind for d in a.documents):
        raise AppError(409, "FILE_DUPLICATE", "You already added this file as another document.")
    old = next((d for d in a.documents if d.kind == kind), None)
    if old:
        a.documents.remove(old)
        db.flush()
    name = (file.filename or "document").replace("\\", "/").rsplit("/", 1)[-1][-200:]
    d = Document(id=uuid.uuid4(), kind=kind, filename=name, content_type=content_type, size=len(data), sha256=digest,
                 uploaded_at=controls.now())
    a.documents.append(d)
    path_of(d.id).parent.mkdir(parents=True, exist_ok=True)
    path_of(d.id).write_bytes(data)
    db.commit()
    if old:
        path_of(old.id).unlink(missing_ok=True)
    return view(db, a)


@router.delete("/applications/{application_id}/documents/{document_id}")
def remove(application_id: uuid.UUID, document_id: uuid.UUID, user: Annotated[User, needs("CUSTOMER")], db: Db):
    a = mine(db, user, application_id, lock=True)
    needs_status(a, "DRAFT", message="Documents can only be changed in a draft.")
    d = next((d for d in a.documents if d.id == document_id), None)
    if d is None:
        raise not_found("Document")
    a.documents.remove(d)
    db.commit()
    path_of(document_id).unlink(missing_ok=True)
    return view(db, a)


@router.get("/applications/{application_id}/documents/{document_id}")
def download(application_id: uuid.UUID, document_id: uuid.UUID, user: Me, db: Db):
    if user.role == "CUSTOMER":
        a = mine(db, user, application_id)
    elif user.role in ("OFFICER", "MANAGER"):
        a = submitted(db, application_id)
    else:
        raise AppError(403, "FORBIDDEN", "Your account cannot do this.")
    d = next((d for d in a.documents if d.id == document_id), None)
    if d is None or not path_of(d.id).exists():
        raise not_found("Document")
    return FileResponse(path_of(d.id), media_type=d.content_type, filename=d.filename, headers={"X-Content-Type-Options": "nosniff"})


@router.post("/applications/{application_id}/submit")
def submit(application_id: uuid.UUID, user: Annotated[User, needs("CUSTOMER")], db: Db):
    a = mine(db, user, application_id, lock=True)
    needs_status(a, "DRAFT", message="This application has already been submitted.")
    missing = [k for k in KINDS if k not in {d.kind for d in a.documents}]
    if missing:
        raise AppError(409, "DOCUMENTS_MISSING", "Add these documents first: " + ", ".join(KINDS[k] for k in missing) + ".", missing=missing)
    result = check_rules(a, own_emis(db, user.id))
    if not result["eligible"]:
        failed = [x["label"] for x in result["checks"] if not x["passed"]]
        raise AppError(409, "RULES_NOT_MET", "This application does not meet: " + "; ".join(failed) + ".", checks=result["checks"])
    a.status, a.submitted_at, a.emi, a.emi_share = "SCORING", controls.now(), result["emi"], result["emi_share"]
    audit(db, user.email, "SUBMITTED", a.reference, amount=a.amount, emi_share=a.emi_share)
    db.commit()
    changed(a.id)
    tasks.send(tasks.score, str(a.id))
    return view(db, a)


@router.post("/applications/{application_id}/withdraw")
def withdraw(application_id: uuid.UUID, user: Annotated[User, needs("CUSTOMER")], db: Db):
    a = mine(db, user, application_id, lock=True)
    needs_status(a, "DRAFT", "SCORING", "IN_REVIEW", "WITH_MANAGER", "APPROVED", message="This application can no longer be withdrawn.")
    a.status = "WITHDRAWN"
    audit(db, user.email, "WITHDRAWN", a.reference)
    db.commit()
    changed(a.id)
    return view(db, a)


@router.post("/applications/{application_id}/accept", status_code=201)
def accept(application_id: uuid.UUID, user: Annotated[User, needs("CUSTOMER")], db: Db):
    """Turns an approved application into a loan and creates its repayment schedule."""
    from .loans import start_loan
    a = mine(db, user, application_id, lock=True)
    needs_status(a, "APPROVED", message="There is no offer to accept.")
    if controls.now() >= a.decided_at + timedelta(days=c.OFFER_DAYS):
        a.status = "OFFER_EXPIRED"
        db.commit()
        raise AppError(410, "OFFER_EXPIRED", "This offer has expired. You can apply again.")
    loan = start_loan(db, a, controls.today())
    a.status = "ACCEPTED"
    audit(db, user.email, "ACCEPTED", a.reference, amount=a.amount)
    db.commit()
    changed(a.id)
    first = loan.instalments[0]
    tasks.send(tasks.email, user.email, f"Your loan {loan.reference} has started",
               f"Hello {user.full_name},\n\nWe sent {rules.inr(loan.principal)} to your bank account.\n"
               f"Your first EMI of {rules.inr(first.emi)} is due on {first.due_on:%d %b %Y}.")
    return {"loan_id": loan.id, **view(db, a)}


# ---------- Credit score ----------

def waiting_for_score() -> list[uuid.UUID]:
    with SessionLocal() as db:
        return list(db.scalars(select(Application.id).where(Application.status == "SCORING")))


def fetch_score(application_id: uuid.UUID) -> None:
    """Asks the bureau. Without an answer the application simply waits, and is tried again every 10 seconds."""
    with SessionLocal() as db:
        found = db.execute(select(User.email, Application.status).join(Application, Application.user_id == User.id)
                           .where(Application.id == application_id)).first()
    if not found or found.status != "SCORING":
        return
    try:
        res = httpx.get(f"{settings.bureau_url}/scores/{found.email}", timeout=3)
        res.raise_for_status()
        score = int(res.json()["score"])
    except (httpx.HTTPError, KeyError, ValueError) as e:
        log.warning("No credit score for %s yet: %s", application_id, type(e).__name__)
        return
    with SessionLocal() as db:
        a = db.scalar(select(Application).where(Application.id == application_id).with_for_update())
        if a is None or a.status != "SCORING":
            return
        a.score, a.score_result = score, rules.score_result(score)
        if a.score_result == "TOO_LOW":
            a.status, a.decided_at, a.reason = "REJECTED", controls.now(), "Your credit score is below our minimum."
            _tell(a)
        else:
            a.status = "IN_REVIEW"
        audit(db, "system", "SCORED", a.reference, score=score, result=a.score_result)
        db.commit()
    changed(application_id)


def _tell(a: Application) -> None:
    good = a.status == "APPROVED"
    text = (f"Your loan of {rules.inr(a.amount)} is approved. Accept the offer within {c.OFFER_DAYS} days." if good
            else f"We could not approve your loan.\nReason: {a.reason}")
    tasks.send(tasks.email, a.user.email, f"{a.reference}: {'approved' if good else 'not approved'}", f"Hello {a.user.full_name},\n\n{text}")


# ---------- Staff ----------

Staff = Annotated[User, needs("OFFICER", "MANAGER")]


def submitted(db: Session, application_id: uuid.UUID, lock=False) -> Application:
    q = select(Application).where(Application.id == application_id, Application.submitted_at.is_not(None))
    a = db.scalar(q.with_for_update() if lock else q)
    if a is None:
        raise not_found("Application")
    return a


def staff_view(db: Session, a: Application, user: User) -> dict:
    turn = {"OFFICER": "IN_REVIEW", "MANAGER": "WITH_MANAGER"}[user.role] == a.status
    return {**view(db, a), "reason": a.reason, "customer": a.user.full_name, "email": a.user.email, "phone": a.user.phone,
            "age": rules.age_on(a.date_of_birth, controls.today()), "score": a.score, "score_result": a.score_result,
            "above_officer_limit": a.amount > c.OFFICER_LIMIT, "your_turn": turn}


@staff.get("/applications")
def queue(user: Staff, db: Db, status: Literal["IN_REVIEW", "WITH_MANAGER", "SCORING", "DECIDED", "ALL"] = "ALL", q: str = "",
          page: int = 0, size: int = 20):
    if page < 0 or not 1 <= size <= 100:
        raise AppError(422, "VALIDATION_FAILED", "Use a page of 0 or more and a size from 1 to 100.")
    where = [Application.submitted_at.is_not(None)]
    if status == "DECIDED":
        where.append(Application.status.in_(["APPROVED", "REJECTED", "ACCEPTED", "WITHDRAWN", "OFFER_EXPIRED"]))
    elif status != "ALL":
        where.append(Application.status == status)
    if q.strip():
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append(or_(User.full_name.ilike(like), User.email.ilike(like), func.concat("LN-", Application.number).ilike(like)))
    base = select(Application).join(User, Application.user_id == User.id).where(*where)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.scalars(base.order_by(Application.submitted_at, Application.number).offset(page * size).limit(size))
    return {"items": [staff_view(db, a, user) for a in rows], "page": page, "size": size, "total": total}


@staff.get("/applications/{application_id}")
def review(application_id: uuid.UUID, user: Staff, db: Db):
    return staff_view(db, submitted(db, application_id), user)


@staff.post("/applications/{application_id}/decision")
def decide(application_id: uuid.UUID, body: DecisionIn, user: Staff, db: Db):
    """Officers decide up to ₹5,00,000 and send larger loans to a manager. Only managers decide those."""
    a = submitted(db, application_id, lock=True)
    turn = {"OFFICER": "IN_REVIEW", "MANAGER": "WITH_MANAGER"}[user.role]
    needs_status(a, turn, message="This application is not waiting for you.")
    if body.decision == "SEND_TO_MANAGER" and user.role == "MANAGER":
        raise AppError(409, "WRONG_STATUS", "This application is already with you.")
    manual = body.decision == "APPROVE" and a.score_result == "MANUAL"
    if not body.reason and (body.decision == "REJECT" or manual) and not controls.on(Bug.REASON_NOT_REQUIRED):
        raise AppError(422, "REASON_NEEDED", "Write a reason to approve a customer with a low score." if manual
                       else "Write a reason before you reject this loan.", fields={"reason": "This is needed."})
    if (body.decision == "APPROVE" and user.role == "OFFICER" and a.amount > c.OFFICER_LIMIT
            and not controls.on(Bug.OFFICER_LIMIT_IGNORED)):
        raise AppError(409, "ABOVE_LIMIT", "This amount is above your limit. Send it to a manager.")
    if user.role == "OFFICER":
        a.officer_id = user.id
    else:
        a.manager_id = user.id
    a.reason = body.reason or a.reason
    if body.decision == "SEND_TO_MANAGER":
        a.status = "WITH_MANAGER"
    else:
        a.status, a.decided_at = ("APPROVED" if body.decision == "APPROVE" else "REJECTED"), controls.now()
    audit(db, user.email, {"APPROVE": "APPROVED", "REJECT": "REJECTED"}.get(body.decision, "SENT_TO_MANAGER"), a.reference,
          reason=body.reason, amount=a.amount)
    db.commit()
    changed(a.id)
    if a.status in ("APPROVED", "REJECTED"):
        _tell(a)
    return staff_view(db, a, user)
