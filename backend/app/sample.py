"""Sample data for test mode. The accounts' password comes from SEED_PASSWORD, never from this file."""
import hashlib
import logging
import shutil
import time
import uuid
from datetime import timedelta
from decimal import Decimal

from fpdf import FPDF
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from . import controls, rules
from .accounts import audit, hasher
from .applications import KINDS, path_of
from .config import settings
from .db import Base, SessionLocal
from .loans import start_loan
from .models import Application, Document, Payment, User

log = logging.getLogger("app")


def _id(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, "digital-lending:" + name)


def seed_if_empty() -> None:
    with SessionLocal() as db:
        # Several API processes may start together. The lock lets only one of them load the data.
        db.execute(text("select pg_advisory_xact_lock(2001)"))
        if settings.test_mode and db.scalar(select(func.count()).select_from(User)) == 0:
            _fill(db)
            db.commit()
            log.info("Sample data loaded")


def reset() -> None:
    controls.clear()
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    for attempt in range(1, 6):
        try:
            with SessionLocal() as db:
                db.execute(text("select pg_advisory_xact_lock(2001)"))
                db.execute(text(f"truncate {tables} restart identity"))
                shutil.rmtree(settings.storage_dir / "documents", ignore_errors=True)
                _fill(db)
                db.commit()
                return
        except OperationalError:
            # The worker was using the tables. Nothing was changed, so wait a moment and try again.
            if attempt == 5:
                raise
            time.sleep(0.2 * attempt)


def _pdf(title: str) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=16)
    pdf.cell(0, 10, f"Sample {title}. Not a real document.")
    return bytes(pdf.output())


def _fill(db: Session) -> None:
    now, today = controls.now(), controls.today()
    password = hasher.hash(settings.seed_password.get_secret_value())
    files = {k: _pdf(v) for k, v in KINDS.items()}

    def person(key: str, name: str, role="CUSTOMER", phone: str | None = None) -> User:
        u = User(id=_id(key), email=f"{key}@example.com", password_hash=password, full_name=name, phone=phone, role=role,
                 verified=True, created_at=now)
        db.add(u)
        db.flush()
        return u

    def application(u: User, status: str, age: int, income: int, other: int, amount: int, months: int, score: int, at) -> Application:
        emi = int(rules.emi(Decimal(amount), months))
        a = Application(id=_id("application-" + u.email), user_id=u.id, status=status, date_of_birth=rules.add_months(today, -12 * age - 3),
                        monthly_income=income, existing_emis=other, amount=amount, months=months, emi=emi,
                        emi_share=round(float(rules.emi_share(Decimal(other), Decimal(emi), Decimal(income))), 2),
                        score=score, score_result=rules.score_result(score), created_at=at, submitted_at=at)
        for kind, data in files.items():
            d = Document(id=_id(f"{kind}-{u.email}"), kind=kind, filename=f"sample-{kind.lower()}.pdf", content_type="application/pdf",
                         size=len(data), sha256=hashlib.sha256(data).hexdigest(), uploaded_at=at)
            a.documents.append(d)
            path_of(d.id).parent.mkdir(parents=True, exist_ok=True)
            path_of(d.id).write_bytes(data)
        db.add(a)
        db.flush()
        audit(db, u.email, "SUBMITTED", a.reference, amount=amount)
        return a

    def running(u: User, a: Application, days_to_due: int) -> None:
        """A loan with two paid EMIs, whose third is due this many days from today."""
        start = rules.add_months(today + timedelta(days=days_to_due), -3)
        loan = start_loan(db, a, start)
        for i in loan.instalments[:2]:
            i.status, i.paid_on = "PAID", i.due_on
            loan.payments.append(Payment(instalment_number=i.number, kind="EMI", amount=i.emi, status="SUCCESS",
                                         idempotency_key=f"sample-{i.number}", created_at=now))

    person("officer", "Omkar Joshi", "OFFICER")
    person("manager", "Mala Iyer", "MANAGER")
    person("admin", "Admin", "ADMIN")
    # Kavya has no application, so she is free for tests that start from the beginning.
    person("kavya", "Kavya Menon", phone="9876543201")

    hours = lambda n: now - timedelta(hours=n)
    farah, arjun, dev = person("farah", "Farah Khan", phone="9876543202"), person("arjun", "Arjun Rao", phone="9876543203"), person("dev", "Dev Patel", phone="9876543204")
    meera, rohit = person("meera", "Meera Nair", phone="9876543205"), person("rohit", "Rohit Das", phone="9876543206")
    past = now - timedelta(days=100)
    m = application(meera, "ACCEPTED", 34, 60_000, 8_000, 200_000, 24, 742, past)
    running(meera, m, 5)
    r = application(rohit, "ACCEPTED", 41, 45_000, 0, 150_000, 12, 731, past)
    running(rohit, r, -10)
    for a in (m, r):
        a.decided_at, a.officer_id = past, _id("officer")
    application(farah, "IN_REVIEW", 29, 50_000, 5_000, 150_000, 18, 655, hours(5))
    application(arjun, "IN_REVIEW", 45, 150_000, 20_000, 750_000, 36, 768, hours(3))
    d = application(dev, "APPROVED", 38, 80_000, 0, 300_000, 36, 712, hours(26))
    d.decided_at, d.officer_id = hours(2), _id("officer")
