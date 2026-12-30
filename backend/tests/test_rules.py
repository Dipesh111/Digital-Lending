from datetime import date
from decimal import Decimal as D

import pytest

from app import rules


def test_emi_matches_a_known_value():
    assert rules.emi(D(200_000), 24) == 9415


@pytest.mark.parametrize("amount", [50_000, 199_999, 1_000_000])
@pytest.mark.parametrize("months", [6, 24, 60])
def test_schedule_always_ends_at_zero(amount, months):
    rows = rules.schedule(D(amount), months, date(2027, 1, 31))
    assert len(rows) == months
    assert rows[-1].balance == 0
    assert sum(r.principal for r in rows) == amount
    assert all(r.emi == r.interest + r.principal for r in rows)


def test_due_dates_survive_short_months():
    rows = rules.schedule(D(60_000), 6, date(2027, 1, 31))
    assert [r.due_on for r in rows] == [date(2027, 2, 28), date(2027, 3, 31), date(2027, 4, 30), date(2027, 5, 31), date(2027, 6, 30), date(2027, 7, 31)]
    assert rules.add_months(date(2027, 11, 30), 3) == date(2028, 2, 29)


@pytest.mark.parametrize("day,age", [(date(2027, 2, 28), 20), (date(2027, 3, 1), 21)])
def test_age_changes_on_the_birthday(day, age):
    assert rules.age_on(date(2006, 3, 1), day) == age


@pytest.mark.parametrize("score,result", [(599, "TOO_LOW"), (600, "MANUAL"), (699, "MANUAL"), (700, "PASS"), (None, "NO_SCORE")])
def test_score_bands(score, result):
    assert rules.score_result(score) == result


@pytest.mark.parametrize("n,text", [(0, "₹0"), (500, "₹500"), (9415, "₹9,415"), (185_096, "₹1,85,096"), (12_345_678, "₹1,23,45,678")])
def test_rupees_are_grouped_the_indian_way(n, text):
    assert rules.inr(n) == text
