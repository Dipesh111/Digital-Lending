"""Creates the first admin of a public copy. It asks for the password, so the password is never stored in a file.

docker compose exec api python -m app.create_admin admin@yourcompany.com
"""
import getpass
import sys

from pydantic import TypeAdapter

from . import controls
from .accounts import Email, NewPassword, audit, hasher
from .db import SessionLocal
from .models import User

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.create_admin EMAIL")
    try:
        email = TypeAdapter(Email).validate_python(sys.argv[1])
        password = TypeAdapter(NewPassword).validate_python(getpass.getpass("New password: "))
    except ValueError as e:
        sys.exit(e.errors()[0]["msg"])
    with SessionLocal() as db:
        db.add(User(email=email, password_hash=hasher.hash(password), full_name="Admin", role="ADMIN", verified=True, created_at=controls.now()))
        audit(db, "system", "STAFF_ADDED", email, role="ADMIN")
        db.commit()
    print("Admin created.")
