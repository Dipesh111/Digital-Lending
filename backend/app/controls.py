"""The clock and the practice bugs. Both live in Redis, so the API and the worker agree.

With test mode off nothing here reads Redis: the clock is real and every bug is off.
SPOILER: the names of the bugs give the answers away.
"""
from datetime import UTC, date, datetime, timedelta
from enum import Enum

import redis

from .config import ZONE, settings

store = redis.Redis.from_url(settings.redis_url, decode_responses=True)
OFFSET, BUGS = "dl:test:clock", "dl:test:bugs"


class Bug(Enum):
    AGE_61_ACCEPTED = ("BUG-01", "EASY")
    REASON_NOT_REQUIRED = ("BUG-02", "EASY")
    FILE_TYPE_NOT_CHECKED = ("BUG-03", "EASY")
    SUMMARY_COUNTS_DRAFTS = ("BUG-04", "EASY")
    OTHER_EMIS_IGNORED = ("BUG-05", "MEDIUM")
    OFFICER_LIMIT_IGNORED = ("BUG-06", "MEDIUM")
    LATE_FEE_REPEATED = ("BUG-07", "MEDIUM")
    OTP_NEVER_EXPIRES = ("BUG-08", "MEDIUM")
    LAST_EMI_NOT_ADJUSTED = ("BUG-09", "HARD")
    DUE_DATE_DRIFT = ("BUG-10", "HARD")
    READ_OTHERS_APPLICATION = ("BUG-11", "HARD")
    DOUBLE_EMI_CHARGE = ("BUG-12", "HARD")
    IMPORT_DROPS_DUPLICATES = ("BUG-13", "HARD")

    @property
    def id(self) -> str:
        return self.value[0]

    @property
    def level(self) -> str:
        return self.value[1]


def on(bug: Bug) -> bool:
    return settings.test_mode and bool(store.sismember(BUGS, bug.id))


def offset_minutes() -> int:
    return int(store.get(OFFSET) or 0) if settings.test_mode else 0


def now() -> datetime:
    return datetime.now(UTC) + timedelta(minutes=offset_minutes())


def today() -> date:
    return now().astimezone(ZONE).date()


def move_clock(minutes: int) -> None:
    store.incrby(OFFSET, minutes)


def active_bugs() -> set[str]:
    return store.smembers(BUGS)


def set_bugs(ids: list[str]) -> None:
    store.delete(BUGS)
    if ids:
        store.sadd(BUGS, *ids)


def clear() -> None:
    store.delete(OFFSET, BUGS)
