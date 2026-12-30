"""Registration, one-time codes, sign-in and roles."""
import hashlib
import hmac
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import AfterValidator, BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import controls, tasks
from .config import settings
from .controls import Bug
from .db import get_db
from .errors import AppError, not_found
from .models import Audit, Otp, User

TOKEN_LIFE = timedelta(hours=2)
OTP_LIFE, OTP_TRIES, OTP_WAIT = timedelta(minutes=5), 3, timedelta(seconds=30)
MAX_FAILED, LOCK = 5, timedelta(minutes=15)

router = APIRouter(prefix="/auth", tags=["Accounts"])
hasher = PasswordHasher()
bearer = HTTPBearer(auto_error=False)
Db = Annotated[Session, Depends(get_db)]


def _email(v: str) -> str:
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", v):
        raise ValueError("Enter a valid email address.")
    return v.lower()


def _password(v: str) -> str:
    if len(v) < 8 or not re.search(r"[A-Za-z]", v) or not re.search(r"\d", v):
        raise ValueError("Use 8 or more characters with at least one letter and one number.")
    return v


def _phone(v: str) -> str:
    if not re.fullmatch(r"[6-9]\d{9}", v):
        raise ValueError("Enter a 10-digit mobile number.")
    return v


Email = Annotated[str, StringConstraints(strip_whitespace=True, max_length=160), AfterValidator(_email)]
NewPassword = Annotated[str, StringConstraints(max_length=128), AfterValidator(_password)]
Phone = Annotated[str, AfterValidator(_phone)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class RegisterIn(BaseModel):
    full_name: Name
    email: Email
    phone: Phone
    password: NewPassword


class LoginIn(BaseModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, to_lower=True)]
    password: Annotated[str, StringConstraints(min_length=1)]


class EmailIn(BaseModel):
    email: Email


class OtpIn(EmailIn):
    otp: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{6}$")]


class StaffIn(BaseModel):
    full_name: Name
    email: Email
    password: NewPassword
    role: Literal["OFFICER", "MANAGER", "ADMIN"]


def view(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "phone": u.phone, "role": u.role}


def session_for(u: User) -> dict:
    # Tokens use the real clock: the test clock moves loans, not sign-ins.
    expires = datetime.now(UTC) + TOKEN_LIFE
    token = jwt.encode({"sub": str(u.id), "exp": expires}, settings.jwt_secret.get_secret_value(), "HS256")
    return {"token": token, "expires_at": expires, "user": view(u)}


def user_from_token(db: Session, token: str) -> User | None:
    try:
        claims = jwt.decode(token, settings.jwt_secret.get_secret_value(), ["HS256"], options={"require": ["exp", "sub"]})
        return db.get(User, uuid.UUID(claims["sub"]))
    except (jwt.InvalidTokenError, ValueError):
        return None


def current_user(db: Db, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> User:
    user = user_from_token(db, credentials.credentials) if credentials else None
    if user is None:
        raise AppError(401, "UNAUTHORIZED", "Sign in to continue.")
    return user


Me = Annotated[User, Depends(current_user)]


def needs(*roles: str):
    def check(user: Me) -> User:
        if user.role not in roles:
            raise AppError(403, "FORBIDDEN", "Your account cannot do this.")
        return user
    return Depends(check)


def audit(db: Session, actor: str, action: str, subject: str, **detail) -> None:
    db.add(Audit(at=controls.now(), actor=actor, action=action, subject=subject, detail=detail))


def _hash(user_id: uuid.UUID, code: str) -> str:
    return hmac.new(settings.jwt_secret.get_secret_value().encode(), f"{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def _send_otp(db: Session, user: User) -> None:
    code = f"{secrets.randbelow(1_000_000):06}"
    sent = controls.now()
    otp = db.get(Otp, user.id) or Otp(user_id=user.id)
    otp.code_hash, otp.sent_at, otp.expires_at, otp.wrong_tries = _hash(user.id, code), sent, sent + OTP_LIFE, 0
    db.add(otp)
    db.commit()
    if settings.test_mode:
        controls.store.set(f"dl:test:otp:{user.email}", code, ex=3600)
    tasks.send(tasks.email, user.email, "Your code is " + code,
               f"Hello {user.full_name},\n\nYour code is {code}. It works for 5 minutes.\nDo not share it with anyone.")


@router.post("/register", status_code=201)
def register(body: RegisterIn, db: Db):
    """Creates an account and emails a 6-digit code. The account works after the code is entered."""
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise AppError(409, "EMAIL_TAKEN", "An account with this email already exists.")
    user = User(email=body.email, password_hash=hasher.hash(body.password), full_name=body.full_name, phone=body.phone,
                role="CUSTOMER", verified=False, created_at=controls.now())
    db.add(user)
    db.flush()
    _send_otp(db, user)
    return {"email": user.email, "message": "We sent a 6-digit code to your email."}


@router.post("/otp/resend")
def resend(body: EmailIn, db: Db):
    """The answer is the same whether or not the account exists, so it reveals nothing."""
    user = db.scalar(select(User).where(User.email == body.email, User.verified.is_(False)).with_for_update())
    if user:
        otp = db.get(Otp, user.id)
        if otp and controls.now() < otp.sent_at + OTP_WAIT:
            raise AppError(429, "RESEND_TOO_SOON", "Wait 30 seconds before you ask for another code.")
        _send_otp(db, user)
    return {"message": "If this account needs a code, we have sent one."}


@router.post("/otp/verify")
def verify(body: OtpIn, db: Db):
    user = db.scalar(select(User).where(User.email == body.email, User.verified.is_(False)).with_for_update())
    otp = db.get(Otp, user.id) if user else None
    if otp is None:
        raise AppError(400, "OTP_WRONG", "This code is not right.")
    if otp.wrong_tries >= OTP_TRIES:
        raise AppError(400, "OTP_BLOCKED", "Too many wrong tries. Ask for a new code.")
    if controls.now() >= otp.expires_at and not controls.on(Bug.OTP_NEVER_EXPIRES):
        raise AppError(400, "OTP_EXPIRED", "This code has expired. Ask for a new one.")
    if not hmac.compare_digest(otp.code_hash, _hash(user.id, body.otp)):
        otp.wrong_tries += 1
        db.commit()
        raise AppError(400, "OTP_WRONG", "This code is not right.")
    user.verified = True
    db.delete(otp)
    db.commit()
    return session_for(user)


@router.post("/login")
def login(body: LoginIn, db: Db):
    wrong = AppError(401, "BAD_CREDENTIALS", "The email or password is wrong.")
    user = db.scalar(select(User).where(User.email == body.email).with_for_update())
    if user is None:
        raise wrong
    if user.locked_until and user.locked_until > controls.now():
        raise AppError(423, "ACCOUNT_LOCKED", "Too many wrong passwords. Try again in 15 minutes.")
    try:
        hasher.verify(user.password_hash, body.password)
    except VerifyMismatchError:
        user.failed_logins += 1
        if user.failed_logins >= MAX_FAILED:
            user.failed_logins, user.locked_until = 0, controls.now() + LOCK
        db.commit()
        raise wrong from None
    if not user.verified:
        raise AppError(403, "NOT_VERIFIED", "Enter the code from your email first.")
    user.failed_logins, user.locked_until = 0, None
    db.commit()
    return session_for(user)


@router.get("/me")
def me(user: Me):
    return view(user)


def create_staff(db: Session, body: StaffIn, admin: User) -> dict:
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise AppError(409, "EMAIL_TAKEN", "An account with this email already exists.")
    user = User(email=body.email, password_hash=hasher.hash(body.password), full_name=body.full_name, role=body.role,
                verified=True, created_at=controls.now())
    db.add(user)
    audit(db, admin.email, "STAFF_ADDED", body.email, role=body.role)
    db.commit()
    return view(user)


def test_otp(email: str) -> dict:
    code = controls.store.get(f"dl:test:otp:{email.strip().lower()}")
    if code is None:
        raise not_found("A code for this email")
    return {"otp": code}
