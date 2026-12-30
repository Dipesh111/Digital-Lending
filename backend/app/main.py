import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

import redis.asyncio as aredis
from fastapi import APIRouter, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import text

from . import accounts, admin, applications, controls, errors, help, imports, loans, sample
from . import config as c
from .config import settings
from .db import SessionLocal
from .models import Application

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    await run_in_threadpool(sample.seed_if_empty)
    yield


app = FastAPI(title="Digital Lending API", version="1", lifespan=lifespan, docs_url="/docs" if settings.test_mode else None,
              openapi_url="/openapi.json" if settings.test_mode else None, redoc_url=None)
errors.install(app)
v1 = APIRouter(prefix="/api/v1")


@v1.get("/config", tags=["General"])
def config():
    return {"test_mode": settings.test_mode, "annual_rate": float(c.ANNUAL_RATE), "min_amount": c.MIN_AMOUNT, "max_amount": c.MAX_AMOUNT,
            "min_months": c.MIN_MONTHS, "max_months": c.MAX_MONTHS, "today": controls.today()}


@v1.get("/health", tags=["General"])
def health():
    with SessionLocal() as db:
        db.execute(text("select 1"))
    controls.store.ping()
    return {"status": "UP"}


for r in (accounts.router, applications.router, applications.staff, loans.router, help.router, admin.router, imports.router):
    v1.include_router(r)
if settings.test_mode:
    from .testtools import router as test_router
    v1.include_router(test_router)
app.include_router(v1)


def _may_watch(token: str, application_id: uuid.UUID) -> bool:
    with SessionLocal() as db:
        user, a = accounts.user_from_token(db, token), db.get(Application, application_id)
        return bool(user and a and a.user_id == user.id)


@app.websocket("/ws/applications/{application_id}")
async def watch(ws: WebSocket, application_id: uuid.UUID):
    """The first message must be the sign-in token. It is not in the address, because addresses end up in logs."""
    await ws.accept()
    try:
        token = await asyncio.wait_for(ws.receive_text(), 10)
        if not await run_in_threadpool(_may_watch, token, application_id):
            await ws.close(4401)
            return
        client = aredis.from_url(settings.redis_url, decode_responses=True)
        async with client, client.pubsub() as channel:
            await channel.subscribe(applications.CHANNEL)
            await ws.send_json({"type": "READY"})

            async def announce():
                async for m in channel.listen():
                    if m["type"] == "message" and m["data"] == str(application_id):
                        await ws.send_json({"type": "STATUS_CHANGED"})

            sender = asyncio.create_task(announce())
            try:
                while True:
                    await ws.receive_text()
            finally:
                sender.cancel()
    except (WebSocketDisconnect, TimeoutError):
        pass
