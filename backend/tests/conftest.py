"""Developer tests. They need PostgreSQL and Redis, and all settings come from the environment (see the README).

The tests delete all data, so DATABASE_URL must point to a database whose name ends in _test.
"""
import os
import socket
import threading
import time

import pytest
import uvicorn

if not os.environ.get("DATABASE_URL", "").endswith("_test"):
    pytest.exit("Set DATABASE_URL to a database whose name ends in _test. These tests delete all data.", 2)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORT = free_port()
os.environ["BUREAU_URL"] = f"http://127.0.0.1:{PORT}"
os.environ["TEST_MODE"] = "true"

from fastapi.testclient import TestClient  # noqa: E402

from app import fake_bureau, tasks  # noqa: E402
from app.main import app  # noqa: E402

mails: list[tuple] = []


@pytest.fixture(scope="session")
def client():
    server = uvicorn.Server(uvicorn.Config(fake_bureau.app, port=PORT, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    tasks.worker.conf.task_always_eager = True  # background work happens at once
    tasks.email.delay = lambda *a: mails.append(a)
    with TestClient(app) as c:
        yield c


class Api:
    """Short names for the calls that most tests make."""

    def __init__(self, c: TestClient):
        self.c = c

    def __call__(self, method, path, token=None, **kw):
        headers = kw.pop("headers", {}) | ({"Authorization": f"Bearer {token}"} if token else {})
        return self.c.request(method, "/api/v1" + path, headers=headers, **kw)

    def test(self, method, path, body=None):
        r = self(method, "/test" + path, json=body, headers={"X-Test-Key": os.environ["TEST_KEY"]})
        assert r.status_code == 200, r.text
        return r.json()

    def bug(self, *ids):
        self.test("PUT", "/bugs", {"ids": list(ids)})

    def days(self, n):
        self.test("POST", "/clock", {"minutes": n * 1440})

    def login(self, who):
        r = self("POST", "/auth/login", json={"email": f"{who}@example.com", "password": os.environ["SEED_PASSWORD"]})
        assert r.status_code == 200, r.text
        return r.json()["token"]


@pytest.fixture
def api(client):
    a = Api(client)
    a.test("POST", "/reset")
    mails.clear()
    a.mails = mails
    return a
