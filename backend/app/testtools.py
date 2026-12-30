"""Exists only in test mode. Every call needs the X-Test-Key header."""
import hmac
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field

from . import controls, sample
from .accounts import test_otp
from .config import settings
from .controls import Bug
from .errors import AppError
from .fake_bureau import Mode


def check_key(key: Annotated[str, Header(alias="X-Test-Key")] = "") -> None:
    if not hmac.compare_digest(key.encode(), settings.test_key.get_secret_value().encode()):
        raise AppError(401, "BAD_TEST_KEY", "Send the right X-Test-Key header.")


router = APIRouter(prefix="/test", tags=["Test tools"], dependencies=[Depends(check_key)])


class ClockIn(BaseModel):
    minutes: int = Field(ge=1, le=525_600)


class BugsIn(BaseModel):
    """The complete list of what should be on."""
    ids: list[str]


def _bureau(mode: Mode | None = None) -> dict:
    try:
        res = httpx.put(f"{settings.bureau_url}/mode", json=mode.model_dump(), timeout=3) if mode else httpx.get(f"{settings.bureau_url}/mode", timeout=3)
        return res.raise_for_status().json()
    except httpx.HTTPError:
        raise AppError(503, "BUREAU_UNREACHABLE", "The fake credit bureau is not running.") from None


@router.get("/state")
def state():
    active = controls.active_bugs()
    return {"now": controls.now(), "clock_ahead_minutes": controls.offset_minutes(), "bureau": _bureau(),
            "bugs": [{"id": b.id, "level": b.level, "on": b.id in active} for b in Bug]}


@router.post("/reset")
def reset():
    """Loads the sample data again, sets the clock and the bureau right and turns every bug off."""
    _bureau(Mode())
    sample.reset()
    return state()


@router.post("/clock")
def clock(body: ClockIn):
    """Moves the app's clock forward. Reset puts it back."""
    controls.move_clock(body.minutes)
    return state()


@router.put("/bureau")
def bureau(body: Mode):
    """Makes the credit bureau slow or unavailable, or gives everyone the same score."""
    _bureau(body)
    return state()


@router.put("/bugs")
def bugs(body: BugsIn):
    unknown = set(body.ids) - {b.id for b in Bug}
    if unknown:
        raise AppError(422, "UNKNOWN_BUG", "There is no bug called " + ", ".join(sorted(unknown)) + ".")
    controls.set_bugs(body.ids)
    return state()


@router.get("/otp")
def otp(email: str):
    """The last code sent to this address, so an automated test does not have to read emails."""
    return test_otp(email)
