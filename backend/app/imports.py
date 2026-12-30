"""Loads customers from a CSV file and reports every row that was refused."""
import csv
import io
import logging
import re
import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, File, UploadFile
from sqlalchemy import insert, select

from . import config as c
from . import controls, tasks
from .accounts import Db, audit, needs
from .config import settings
from .controls import Bug
from .db import SessionLocal
from .errors import AppError, not_found
from .models import CustomerRecord, ImportBatch, ImportError_, User

log = logging.getLogger("app")
router = APIRouter(prefix="/admin/imports", tags=["Admin"])
Admin = Annotated[User, needs("ADMIN")]
COLUMNS = ["full_name", "email", "phone", "date_of_birth", "monthly_income"]


def path_of(batch_id: uuid.UUID):
    return settings.storage_dir / "imports" / f"{batch_id}.csv"


def view(b: ImportBatch, errors=False) -> dict:
    out = {k: getattr(b, k) for k in ("id", "filename", "status", "total", "loaded", "rejected", "created_at")}
    if errors:
        out["errors"] = [{"line": e.line, "message": e.message} for e in b.errors[:200]]
    return out


@router.post("", status_code=202)
def upload(file: Annotated[UploadFile, File()], user: Admin, db: Db):
    """Accepts the file and answers at once. The rows are loaded in the background."""
    data = file.file.read(c.MAX_FILE_BYTES + 1)
    if len(data) > c.MAX_FILE_BYTES:
        raise AppError(413, "FILE_TOO_LARGE", "Use a file of 5 MB or less.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AppError(415, "FILE_TYPE", "Use a CSV file saved as UTF-8.") from None
    rows = csv.reader(io.StringIO(text))
    header = [h.strip().lower() for h in next(rows, [])]
    if header != COLUMNS:
        raise AppError(400, "WRONG_COLUMNS", "The first line must be: " + ",".join(COLUMNS))
    count = sum(1 for r in rows if any(x.strip() for x in r))
    if not 1 <= count <= c.MAX_IMPORT_ROWS:
        raise AppError(400, "ROW_COUNT", f"Use 1 to {c.MAX_IMPORT_ROWS:,} rows.")
    b = ImportBatch(id=uuid.uuid4(), filename=(file.filename or "customers.csv")[-200:], status="RUNNING", total=count, loaded=0,
                    rejected=0, created_at=controls.now())
    path_of(b.id).parent.mkdir(parents=True, exist_ok=True)
    path_of(b.id).write_text(text, "utf-8", newline="")
    db.add(b)
    audit(db, user.email, "IMPORT_STARTED", b.filename, rows=count)
    db.commit()
    tasks.send(tasks.load_customers, str(b.id))
    return view(b)


@router.get("")
def list_all(user: Admin, db: Db):
    return [view(b) for b in db.scalars(select(ImportBatch).order_by(ImportBatch.created_at.desc()).limit(20))]


@router.get("/{batch_id}")
def get(batch_id: uuid.UUID, user: Admin, db: Db):
    b = db.get(ImportBatch, batch_id)
    if b is None:
        raise not_found("Import")
    return view(b, errors=True)


def problem(row: list[str]) -> str | None:
    if len(row) != len(COLUMNS):
        return f"Expected {len(COLUMNS)} values, found {len(row)}"
    name, email, phone, born, income = row
    if not name or len(name) > 120:
        return "full_name is missing or too long"
    if len(email) > 160 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", email):
        return "email is not valid"
    if not re.fullmatch(r"[6-9]\d{9}", phone):
        return "phone must have 10 digits"
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", born) or not 1900 <= date.fromisoformat(born).year or date.fromisoformat(born) >= controls.today():
            return "date_of_birth is not valid"
    except ValueError:
        return "date_of_birth is not valid"
    if not re.fullmatch(r"\d{1,9}", income):
        return "monthly_income must be a whole number"
    return None


def load(batch_id: uuid.UUID) -> None:
    """All good rows go in together with the counts, so a crash half-way leaves nothing behind."""
    try:
        with SessionLocal() as db:
            b = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id).with_for_update())
            if b is None or b.status != "RUNNING":
                return
            known = set(db.scalars(select(CustomerRecord.email)))
            good, bad, dropped = [], [], 0
            reader = csv.reader(io.StringIO(path_of(batch_id).read_text("utf-8"), newline=""))
            next(reader)
            for row in reader:
                row = [x.strip() for x in row]
                if not any(row):
                    continue
                error = problem(row)
                email = row[1].lower() if len(row) > 1 else ""
                if error is None and email in known:
                    if controls.on(Bug.IMPORT_DROPS_DUPLICATES):
                        dropped += 1
                        continue
                    error = "email is already loaded or repeated in this file"
                if error:
                    bad.append({"batch_id": batch_id, "line": reader.line_num, "message": error})
                else:
                    known.add(email)
                    good.append({"batch_id": batch_id, "full_name": row[0], "email": email, "phone": row[2],
                                 "date_of_birth": date.fromisoformat(row[3]), "monthly_income": int(row[4])})
            if good:
                db.execute(insert(CustomerRecord), good)
            if bad:
                db.execute(insert(ImportError_), bad)
            b.loaded, b.rejected, b.status = len(good), len(bad), "DONE"
            db.commit()
    except Exception:
        log.exception("Import %s failed", batch_id)
        with SessionLocal() as db:
            b = db.get(ImportBatch, batch_id)
            if b:
                b.status = "FAILED"
                db.commit()
    finally:
        path_of(batch_id).unlink(missing_ok=True)
