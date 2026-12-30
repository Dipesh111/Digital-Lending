"""A stand-in for a credit bureau. It is a service of its own, so that it can be slow or fail like a real one.

Only the test tools change its mode. It holds no real credit data.
"""
import hashlib
import time
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Fake credit bureau")


class Mode(BaseModel):
    mode: Literal["NORMAL", "DOWN", "SLOW"] = "NORMAL"
    # When set, everyone gets this score.
    score: int | None = Field(default=None, ge=300, le=900)


state = Mode()


@app.get("/scores/{email}")
def score(email: str):
    if state.mode == "DOWN":
        raise HTTPException(503, "The bureau is down")
    if state.mode == "SLOW":
        time.sleep(8)
    # The same person always gets the same score, between 700 and 849.
    usual = 700 + int(hashlib.sha256(email.encode()).hexdigest(), 16) % 150
    return {"score": state.score or usual}


@app.get("/mode")
def get_mode() -> Mode:
    return state


@app.put("/mode")
def set_mode(mode: Mode) -> Mode:
    global state
    state = mode
    return state
