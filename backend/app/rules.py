"""Loan arithmetic and rules. Plain functions without a database, so each one is easy to test."""
import calendar
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from . import config as c

RUPEE = Decimal("1")


def rupees(x: Decimal) -> Decimal:
    return x.quantize(RUPEE, ROUND_HALF_UP)


def inr(n) -> str:
    """₹1,85,096: the last three digits, then groups of two."""
    head, tail = str(int(n))[:-3], str(int(n))[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join([*groups, tail])


def age_on(born: date, day: date) -> int:
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def add_months(day: date, months: int) -> date:
    """The same day of a later month, or that month's last day if it is shorter."""
    y, m = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(y, m + 1, min(day.day, calendar.monthrange(y, m + 1)[1]))


def emi(principal: Decimal, months: int, annual_rate: Decimal = c.ANNUAL_RATE) -> Decimal:
    r = annual_rate / 1200
    f = (1 + r) ** months
    return rupees(principal * r * f / (f - 1))


def emi_share(existing: Decimal, new: Decimal, income: Decimal) -> Decimal:
    """All EMIs as a percentage of income, not rounded: 40.001 is over the limit."""
    return (existing + new) / income * 100


@dataclass
class Row:
    number: int
    due_on: date
    emi: Decimal
    interest: Decimal
    principal: Decimal
    balance: Decimal


def schedule(principal: Decimal, months: int, start: date, *, fix_last=True, drift=False) -> list[Row]:
    """Whole-rupee instalments. The last one takes up the rounding, so the balance ends at exactly zero."""
    amount, balance, rows, due = emi(principal, months), principal, [], start
    for n in range(1, months + 1):
        interest = rupees(balance * c.ANNUAL_RATE / 1200)
        part = balance if n == months and fix_last else amount - interest
        balance -= part
        due = add_months(due, 1) if drift else add_months(start, n)
        rows.append(Row(n, due, interest + part, interest, part, balance))
    return rows


def score_result(score: int | None) -> str:
    if score is None:
        return "NO_SCORE"
    if score < c.SCORE_REJECT_BELOW:
        return "TOO_LOW"
    return "PASS" if score >= c.SCORE_PASS else "MANUAL"
