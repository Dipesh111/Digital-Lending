"""Reports, audit history and staff accounts."""
from typing import Annotated

from fastapi import APIRouter
from sqlalchemy import func, select, text

from . import controls
from .accounts import Db, StaffIn, audit, create_staff, needs
from .controls import Bug
from .errors import AppError
from .loans import run_nightly
from .models import Application, Audit, User

router = APIRouter(prefix="/admin", tags=["Admin"])
Admin = Annotated[User, needs("ADMIN")]

MONEY = text("""
select (select coalesce(sum(principal), 0) from loans) disbursed,
       (select count(*) from loans where status = 'ACTIVE') active_loans,
       (select coalesce(sum(amount), 0) from payments where status = 'SUCCESS') collected,
       (select count(*) from instalments where status = 'OVERDUE') overdue_emis,
       (select coalesce(sum(emi + late_fee), 0) from instalments where status = 'OVERDUE') overdue_amount,
       (select coalesce(sum(i.principal), 0) from instalments i join loans l on l.id = i.loan_id
         where l.status = 'ACTIVE' and i.status in ('DUE', 'OVERDUE')) principal_left""")


@router.get("/summary")
def summary(user: Admin, db: Db):
    counts = dict(db.execute(select(Application.status, func.count()).group_by(Application.status)).all())
    drafts = counts.pop("DRAFT", 0)
    total = sum(counts.values()) + (drafts if controls.on(Bug.SUMMARY_COUNTS_DRAFTS) else 0)
    return {"applications": total, "by_status": counts, **db.execute(MONEY).mappings().one()}


@router.get("/audit")
def history(user: Admin, db: Db, q: str = "", page: int = 0, size: int = 20):
    if page < 0 or not 1 <= size <= 100:
        raise AppError(422, "VALIDATION_FAILED", "Use a page of 0 or more and a size from 1 to 100.")
    where = []
    if q.strip():
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append(Audit.subject.ilike(like) | Audit.actor.ilike(like) | Audit.action.ilike(like))
    total = db.scalar(select(func.count()).select_from(Audit).where(*where))
    rows = db.scalars(select(Audit).where(*where).order_by(Audit.id.desc()).offset(page * size).limit(size))
    return {"items": [{k: getattr(a, k) for k in ("id", "at", "actor", "action", "subject", "detail")} for a in rows],
            "page": page, "size": size, "total": total}


@router.post("/staff", status_code=201)
def add_staff(body: StaffIn, user: Admin, db: Db):
    return create_staff(db, body, user)


@router.post("/nightly-run")
def nightly(user: Admin, db: Db):
    """Does the nightly work now. It also runs by itself at 00:30 every night."""
    done = run_nightly()
    audit(db, user.email, "NIGHTLY_RUN", "nightly", **done)
    db.commit()
    return done
