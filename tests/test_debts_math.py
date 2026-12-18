import time
from datetime import date

from ledger.debts import DebtState, plan, simulate

START = date(2026, 12, 1)


def test_zero_rate():
    p = simulate(10000, 0, 3000, START)
    assert (p.months, p.payoff_month, p.total_interest) == (4, "2027-03", 0)


def test_with_interest():
    bal, interest, months = 1_000_000, 0, 0
    while bal > 0:
        i = round(bal * 0.12 / 12)
        interest += i
        bal = bal + i - min(100_000, bal + i)
        months += 1
    p = simulate(1_000_000, 0.12, 100_000, START)
    assert p.months == months == 11
    assert p.total_interest == interest
    assert p.payoff_month == "2027-10"


def test_never_payoff():
    t = time.perf_counter()
    p = simulate(1_000_000, 0.24, 20_000, START)
    assert (p.months, p.payoff_month, p.total_interest) == (None, None, None)
    assert time.perf_counter() - t < 0.5


def two_debts():
    return [DebtState(1, "卡", 500_000, 0.18, 20_000), DebtState(2, "贷", 300_000, 0.06, 20_000)]


def test_plan_extra_saves_interest():
    base, more = plan(two_debts(), 0, START), plan(two_debts(), 50_000, START)
    assert more.total_interest < base.total_interest
    assert more.months < base.months


def test_plan_avalanche_order():
    r = plan(two_debts(), 50_000, START)
    assert r.per_debt[1] <= r.per_debt[2]


def test_plan_never_payoff():
    r = plan([DebtState(1, "x", 1_000_000, 0.24, 20_000)], 0, START)
    assert (r.months, r.total_interest, r.per_debt) == (None, None, {1: None})


def test_plan_paid_this_month_skips_first_month():
    r = plan([DebtState(1, "x", 7000, 0, 3000, paid_this_month=True)], 0, START)
    assert r.per_debt[1] == "2027-03" and r.months == 4
