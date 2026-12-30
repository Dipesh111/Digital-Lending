"""Tables. All money is in whole rupees, so there are no fractions to lose."""
import uuid
from datetime import date, datetime

from sqlalchemy import (JSON, CheckConstraint, Date, DateTime, ForeignKey, Identity, Index, Integer, Numeric, String,
                        UniqueConstraint, text)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

When = DateTime(timezone=True)
OPEN = ("DRAFT", "SCORING", "IN_REVIEW", "WITH_MANAGER", "APPROVED")


def one_of(column: str, *values: str) -> CheckConstraint:
    return CheckConstraint(f"{column} in ({', '.join(repr(v) for v in values)})", name=f"ck_{column}_known")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (one_of("role", "CUSTOMER", "OFFICER", "MANAGER", "ADMIN"),)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(160), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(10))
    role: Mapped[str] = mapped_column(String(10))
    verified: Mapped[bool] = mapped_column(default=False)
    failed_logins: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None] = mapped_column(When)
    created_at: Mapped[datetime] = mapped_column(When)


class Otp(Base):
    """The newest code of each user. Only its hash is stored."""
    __tablename__ = "otps"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    sent_at: Mapped[datetime] = mapped_column(When)
    expires_at: Mapped[datetime] = mapped_column(When)
    wrong_tries: Mapped[int] = mapped_column(default=0)


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        one_of("status", *OPEN, "REJECTED", "ACCEPTED", "WITHDRAWN", "OFFER_EXPIRED"),
        # The database itself refuses a second open application for one customer.
        Index("ux_one_open_application", "user_id", unique=True, postgresql_where=text(f"status in {OPEN}")),
        Index("ix_applications_status", "status", "submitted_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(Integer, Identity(start=2001), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(14), default="DRAFT")
    date_of_birth: Mapped[date] = mapped_column(Date)
    monthly_income: Mapped[int]
    existing_emis: Mapped[int]
    amount: Mapped[int]
    months: Mapped[int]
    emi: Mapped[int]
    emi_share: Mapped[float | None] = mapped_column(Numeric(7, 2, asdecimal=False))
    score: Mapped[int | None]
    score_result: Mapped[str | None] = mapped_column(String(10))
    reason: Mapped[str | None] = mapped_column(String(500))
    officer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    manager_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(When)
    submitted_at: Mapped[datetime | None] = mapped_column(When)
    decided_at: Mapped[datetime | None] = mapped_column(When)
    user: Mapped[User] = relationship(foreign_keys=[user_id])
    documents: Mapped[list["Document"]] = relationship(order_by="Document.kind", cascade="all, delete-orphan")

    @property
    def reference(self) -> str:
        return f"LN-{self.number}"


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("application_id", "kind"), one_of("kind", "PAN", "SALARY", "BANK"))
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id"))
    kind: Mapped[str] = mapped_column(String(10))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(80))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    uploaded_at: Mapped[datetime] = mapped_column(When)


class Loan(Base):
    __tablename__ = "loans"
    __table_args__ = (one_of("status", "ACTIVE", "CLOSED"),)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id"), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    reference: Mapped[str] = mapped_column(String(12), unique=True)
    principal: Mapped[int]
    months: Mapped[int]
    emi: Mapped[int]
    status: Mapped[str] = mapped_column(String(8), default="ACTIVE")
    started_on: Mapped[date] = mapped_column(Date)
    closed_on: Mapped[date | None] = mapped_column(Date)
    instalments: Mapped[list["Instalment"]] = relationship(order_by="Instalment.number", cascade="all, delete-orphan")
    payments: Mapped[list["Payment"]] = relationship(order_by="Payment.created_at", cascade="all, delete-orphan")


class Instalment(Base):
    __tablename__ = "instalments"
    __table_args__ = (UniqueConstraint("loan_id", "number"), one_of("status", "DUE", "OVERDUE", "PAID", "CANCELLED"),
                      Index("ix_instalments_due", "status", "due_on"))
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    loan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loans.id"))
    number: Mapped[int]
    due_on: Mapped[date] = mapped_column(Date)
    emi: Mapped[int]
    interest: Mapped[int]
    principal: Mapped[int]
    balance: Mapped[int]
    late_fee: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(10), default="DUE")
    paid_on: Mapped[date | None] = mapped_column(Date)
    reminded_on: Mapped[date | None] = mapped_column(Date)


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (Index("ix_payments_key", "loan_id", "idempotency_key"), one_of("kind", "EMI", "CLOSURE"),
                      one_of("status", "SUCCESS", "FAILED"), CheckConstraint("amount > 0", name="ck_amount_positive"))
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    loan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loans.id"))
    instalment_number: Mapped[int | None]
    kind: Mapped[str] = mapped_column(String(8))
    amount: Mapped[int]
    status: Mapped[str] = mapped_column(String(8))
    idempotency_key: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(When)


class ImportBatch(Base):
    __tablename__ = "import_batches"
    __table_args__ = (one_of("status", "RUNNING", "DONE", "FAILED"),)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    filename: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(8), default="RUNNING")
    total: Mapped[int] = mapped_column(default=0)
    loaded: Mapped[int] = mapped_column(default=0)
    rejected: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(When)
    errors: Mapped[list["ImportError_"]] = relationship(order_by="ImportError_.line", cascade="all, delete-orphan")


class ImportError_(Base):
    __tablename__ = "import_errors"
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("import_batches.id"), index=True)
    line: Mapped[int]
    message: Mapped[str] = mapped_column(String(200))


class CustomerRecord(Base):
    """People loaded from a file. They are leads, not accounts: nobody can sign in with them."""
    __tablename__ = "customer_records"
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("import_batches.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(160), unique=True)
    phone: Mapped[str] = mapped_column(String(10))
    date_of_birth: Mapped[date] = mapped_column(Date)
    monthly_income: Mapped[int]


class Audit(Base):
    """Who did what, and when. The app only ever adds rows here."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(When)
    actor: Mapped[str] = mapped_column(String(160))
    action: Mapped[str] = mapped_column(String(40))
    subject: Mapped[str] = mapped_column(String(60), index=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
