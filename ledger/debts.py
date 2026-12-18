"""还款模拟：纯函数，金额单位都是分。"""
from dataclasses import dataclass
from datetime import date
from typing import Optional

MAX_MONTHS = 600


@dataclass
class Payoff:
    months: Optional[int]
    payoff_month: Optional[str]
    total_interest: Optional[int]


@dataclass
class DebtState:
    id: int
    name: str
    balance: int
    annual_rate: float
    monthly_due: int
    paid_this_month: bool = False  # 本月已还过：第 1 个月不再计息、不再扣应还


@dataclass
class PlanResult:
    months: Optional[int]
    total_interest: Optional[int]
    per_debt: dict


def month_label(start: date, n: int) -> str:
    """第 n 个月（从 1 开始，第 1 个月就是 start 所在的月）的 YYYY-MM。"""
    idx = start.year * 12 + start.month - 1 + n - 1
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def next_month(day: date) -> date:
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


def interest_of(balance: int, annual_rate: float) -> int:
    return round(balance * annual_rate / 12)


def simulate(balance: int, annual_rate: float, monthly_due: int, start: date) -> Payoff:
    if balance <= 0:
        return Payoff(0, None, 0)
    if monthly_due <= interest_of(balance, annual_rate):
        return Payoff(None, None, None)
    total = 0
    for n in range(1, MAX_MONTHS + 1):
        i = interest_of(balance, annual_rate)
        total += i
        balance = balance + i - min(monthly_due, balance + i)
        if balance == 0:
            return Payoff(n, month_label(start, n), total)
    return Payoff(None, None, None)


def plan(debts: list, extra: int, start: date) -> PlanResult:
    """雪崩法：各债先计息、还各自应还；extra 加上已还清债务释放的应还，投给利率最高的剩余债。"""
    bal = {d.id: d.balance for d in debts}
    per_debt = {d.id: (None if d.balance > 0 else start.strftime("%Y-%m")) for d in debts}
    order = sorted(debts, key=lambda d: (-d.annual_rate, d.id))
    total = 0
    for n in range(1, MAX_MONTHS + 1):
        if all(b == 0 for b in bal.values()):
            return PlanResult(n - 1, total, per_debt)
        pool = extra
        for d in debts:
            if bal[d.id] == 0:
                pool += d.monthly_due
                continue
            if n == 1 and d.paid_this_month:
                continue
            i = interest_of(bal[d.id], d.annual_rate)
            total += i
            owed = bal[d.id] + i
            pay = min(d.monthly_due, owed)
            pool += d.monthly_due - pay
            bal[d.id] = owed - pay
        for d in order:
            if pool == 0:
                break
            pay = min(pool, bal[d.id])
            bal[d.id] -= pay
            pool -= pay
        for d in debts:
            if bal[d.id] == 0 and per_debt[d.id] is None:
                per_debt[d.id] = month_label(start, n)
    if all(b == 0 for b in bal.values()):
        return PlanResult(MAX_MONTHS, total, per_debt)
    return PlanResult(None, None, per_debt)
