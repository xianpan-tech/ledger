import os
import datetime as dt
from datetime import datetime
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, PositiveFloat, model_validator

from . import db
from .debts import DebtState, next_month, plan, simulate
from .money import to_cents, to_yuan

TZ = ZoneInfo("Asia/Shanghai")
INDEX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "index.html")
EXPENSE_CATEGORIES = ["餐饮", "交通", "购物", "居住", "通讯", "娱乐", "医疗", "人情", "其他"]
INCOME_CATEGORIES = ["工资", "副业", "其他"]
REPAYMENT_CATEGORY = "还款"


def today(now: Optional[datetime] = None) -> dt.date:
    return (now or datetime.now(TZ)).astimezone(TZ).date()


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="microseconds")


class TxIn(BaseModel):
    date: Optional[dt.date] = None
    type: Literal["income", "expense", "repayment"]
    amount: PositiveFloat
    category: Optional[str] = None
    note: Optional[str] = None
    debt_id: Optional[int] = None

    @model_validator(mode="after")
    def check(self):
        if self.type == "repayment":
            if self.debt_id is None:
                raise ValueError("repayment 需要 debt_id")
            self.category = REPAYMENT_CATEGORY
        else:
            allowed = EXPENSE_CATEGORIES if self.type == "expense" else INCOME_CATEGORIES
            if self.category not in allowed:
                raise ValueError(f"category 必须是 {allowed} 之一")
            self.debt_id = None
        return self


class TxPatch(BaseModel):
    date: Optional[dt.date] = None
    type: Optional[Literal["income", "expense", "repayment"]] = None
    amount: Optional[PositiveFloat] = None
    category: Optional[str] = None
    note: Optional[str] = None
    debt_id: Optional[int] = None


class DebtIn(BaseModel):
    name: str
    annual_rate: float = Field(ge=0, le=1, description="用小数，18% 写 0.18")
    monthly_due: PositiveFloat
    due_day: Optional[int] = Field(None, ge=1, le=31)
    balance: float = Field(ge=0)
    note: Optional[str] = None


class DebtPatch(BaseModel):
    name: Optional[str] = None
    annual_rate: Optional[float] = Field(None, ge=0, le=1, description="用小数，18% 写 0.18")
    monthly_due: Optional[PositiveFloat] = None
    due_day: Optional[int] = Field(None, ge=1, le=31)
    note: Optional[str] = None
    closed: Optional[bool] = None


class SnapshotIn(BaseModel):
    balance: float = Field(ge=0)
    date: Optional[dt.date] = None


class Settings(BaseModel):
    monthly_budget: PositiveFloat


def tx_out(row) -> dict:
    d = dict(row)
    d["amount"] = to_yuan(d["amount"])
    return d


def latest_snapshot(conn, debt_id):
    return conn.execute(
        "SELECT * FROM debt_snapshots WHERE debt_id = ? ORDER BY date DESC, created_at DESC LIMIT 1",
        (debt_id,),
    ).fetchone()


def paid_in_month(conn, debt_id, month: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM transactions WHERE type = 'repayment' AND debt_id = ? AND date LIKE ?",
        (debt_id, f"{month}-%"),
    ).fetchone() is not None


def current_balance(conn, debt_id) -> int:
    """最近一次校准余额 − 校准之后的还款，最小为 0（单位：分）。"""
    snap = latest_snapshot(conn, debt_id)
    paid = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE type = 'repayment' AND debt_id = ?"
        " AND (date > ? OR (date = ? AND created_at > ?))",
        (debt_id, snap["date"], snap["date"], snap["created_at"]),
    ).fetchone()[0]
    return max(snap["balance"] - paid, 0)


MONTH = Query(None, pattern=r"^\d{4}-\d{2}$")
NOT_NULL_DEBT_FIELDS = {"name", "annual_rate", "monthly_due", "closed"}


def create_app(db_path: str, token: str) -> FastAPI:
    if not token:
        raise ValueError("LEDGER_TOKEN 不能为空")
    app = FastAPI(title="ledger")
    app.state.db_path = db_path
    db.connect(db_path).close()

    def get_conn():
        conn = db.connect(db_path)
        try:
            yield conn
        finally:
            conn.close()

    def auth(x_token: Optional[str] = Header(None)):
        if x_token != token:
            raise HTTPException(401, "bad token")

    api = APIRouter(dependencies=[Depends(auth)])

    def check_debt(conn, debt_id):
        if debt_id is not None and conn.execute(
            "SELECT 1 FROM debts WHERE id = ?", (debt_id,)
        ).fetchone() is None:
            raise HTTPException(422, f"debt_id {debt_id} 不存在")

    def insert_tx(conn, t: TxIn) -> int:
        cur = conn.execute(
            "INSERT INTO transactions (date, type, amount, category, note, debt_id, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            ((t.date or today()).isoformat(), t.type, to_cents(t.amount), t.category,
             t.note, t.debt_id, now_iso()),
        )
        return cur.lastrowid

    @api.post("/tx", status_code=201)
    def add_tx(items: list[TxIn], conn=Depends(get_conn)):
        for t in items:
            check_debt(conn, t.debt_id)
        with conn:
            ids = [insert_tx(conn, t) for t in items]
        q = f"SELECT * FROM transactions WHERE id IN ({','.join('?' * len(ids))}) ORDER BY id"
        return [tx_out(r) for r in conn.execute(q, ids)]

    @api.get("/tx")
    def list_tx(month: Optional[str] = MONTH, conn=Depends(get_conn)):
        month = month or today().strftime("%Y-%m")
        rows = conn.execute(
            "SELECT * FROM transactions WHERE date LIKE ? ORDER BY date DESC, id DESC",
            (f"{month}-%",),
        )
        return [tx_out(r) for r in rows]

    def get_tx(conn, tx_id):
        row = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "not found")
        return row

    @api.patch("/tx/{tx_id}")
    def patch_tx(tx_id: int, patch: TxPatch, conn=Depends(get_conn)):
        merged = tx_out(get_tx(conn, tx_id))
        merged.update(patch.model_dump(exclude_unset=True))
        try:
            t = TxIn(**{k: merged[k] for k in TxIn.model_fields})
        except ValueError as e:
            raise HTTPException(422, str(e))
        if t.date is None:
            raise HTTPException(422, "date 不能为空")
        check_debt(conn, t.debt_id)
        with conn:
            conn.execute(
                "UPDATE transactions SET date=?, type=?, amount=?, category=?, note=?, debt_id=?"
                " WHERE id=?",
                (t.date.isoformat(), t.type, to_cents(t.amount), t.category, t.note,
                 t.debt_id, tx_id),
            )
        return tx_out(get_tx(conn, tx_id))

    @api.delete("/tx/{tx_id}", status_code=204)
    def delete_tx(tx_id: int, conn=Depends(get_conn)):
        get_tx(conn, tx_id)
        with conn:
            conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
        return Response(status_code=204)

    @api.put("/settings")
    def put_settings(s: Settings, conn=Depends(get_conn)):
        with conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES ('monthly_budget', ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(to_cents(s.monthly_budget)),),
            )
        return s

    @api.get("/summary")
    def summary(month: Optional[str] = MONTH, conn=Depends(get_conn)):
        month = month or today().strftime("%Y-%m")
        totals = {"income": 0, "expense": 0, "repayment": 0}
        by_category = {}
        rows = conn.execute(
            "SELECT type, category, SUM(amount) AS s FROM transactions"
            " WHERE date LIKE ? GROUP BY type, category ORDER BY s DESC",
            (f"{month}-%",),
        )
        for r in rows:
            totals[r["type"]] += r["s"]
            if r["type"] == "expense":
                by_category[r["category"]] = to_yuan(r["s"])
        by_day = []
        for r in conn.execute(
            "SELECT date, type, SUM(amount) AS s FROM transactions WHERE date LIKE ?"
            " GROUP BY date, type ORDER BY date DESC",
            (f"{month}-%",),
        ):
            if not by_day or by_day[-1]["date"] != r["date"]:
                by_day.append({"date": r["date"], "income": 0, "expense": 0, "repayment": 0})
            by_day[-1][r["type"]] = to_yuan(r["s"])
        row = conn.execute("SELECT value FROM settings WHERE key = 'monthly_budget'").fetchone()
        budget = int(row["value"]) if row else None
        return {
            "month": month,
            **{k: to_yuan(v) for k, v in totals.items()},
            "balance": to_yuan(totals["income"] - totals["expense"] - totals["repayment"]),
            "budget": to_yuan(budget) if budget is not None else None,
            "budget_left": to_yuan(budget - totals["expense"]) if budget is not None else None,
            "by_category": by_category,
            "by_day": by_day,
        }

    def get_debt(conn, debt_id):
        row = conn.execute("SELECT * FROM debts WHERE id = ?", (debt_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "not found")
        return row

    def add_snapshot(conn, debt_id, balance_yuan, day):
        conn.execute(
            "INSERT INTO debt_snapshots (debt_id, date, balance, created_at) VALUES (?, ?, ?, ?)",
            (debt_id, (day or today()).isoformat(), to_cents(balance_yuan), now_iso()),
        )

    def open_debts(conn) -> list[DebtState]:
        rows = conn.execute("SELECT * FROM debts WHERE closed_at IS NULL ORDER BY id").fetchall()
        month = today().strftime("%Y-%m")
        return [DebtState(r["id"], r["name"], current_balance(conn, r["id"]),
                          r["annual_rate"], r["monthly_due"], paid_in_month(conn, r["id"], month))
                for r in rows]

    @api.post("/debts", status_code=201)
    def add_debt(d: DebtIn, conn=Depends(get_conn)):
        with conn:
            cur = conn.execute(
                "INSERT INTO debts (name, annual_rate, monthly_due, due_day, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (d.name, d.annual_rate, to_cents(d.monthly_due), d.due_day, d.note, now_iso()),
            )
            add_snapshot(conn, cur.lastrowid, d.balance, None)
        return {"id": cur.lastrowid}

    @api.patch("/debts/{debt_id}")
    def patch_debt(debt_id: int, p: DebtPatch, conn=Depends(get_conn)):
        get_debt(conn, debt_id)
        fields = p.model_dump(exclude_unset=True)
        nulls = [k for k in NOT_NULL_DEBT_FIELDS if k in fields and fields[k] is None]
        if nulls:
            raise HTTPException(422, f"{nulls} 不能为 null")
        if "monthly_due" in fields:
            fields["monthly_due"] = to_cents(fields["monthly_due"])
        if "closed" in fields:
            fields["closed_at"] = now_iso() if fields.pop("closed") else None
        with conn:
            for k, v in fields.items():
                conn.execute(f"UPDATE debts SET {k} = ? WHERE id = ?", (v, debt_id))
        return {"id": debt_id}

    @api.post("/debts/{debt_id}/snapshot", status_code=201)
    def snapshot(debt_id: int, s: SnapshotIn, conn=Depends(get_conn)):
        get_debt(conn, debt_id)
        with conn:
            add_snapshot(conn, debt_id, s.balance, s.date)
        return {"id": debt_id, "balance": to_yuan(current_balance(conn, debt_id))}

    @api.get("/categories")
    def categories():
        return {"expense": EXPENSE_CATEGORIES, "income": INCOME_CATEGORIES}

    @api.get("/debts")
    def list_debts(conn=Depends(get_conn)):
        return debt_rows(conn)

    @api.get("/debts/overview")
    def debts_overview(conn=Depends(get_conn)):
        rows = debt_rows(conn)
        unpayable = [d["name"] for d in rows if d["payoff_month"] is None and d["balance"] > 0]
        ok = rows and not unpayable
        return {
            "count": len(rows),
            "total_balance": to_yuan(sum(to_cents(d["balance"]) for d in rows)),
            "total_monthly_due": to_yuan(sum(to_cents(d["monthly_due"]) for d in rows)),
            "all_clear_month": max((d["payoff_month"] for d in rows if d["payoff_month"]), default=None) if ok else None,
            "total_interest": to_yuan(sum(to_cents(d["total_interest"]) for d in rows)) if ok or not rows else None,
            "unpayable": unpayable,
        }

    def debt_rows(conn):
        out = []
        start = today()
        for d in open_debts(conn):
            row = get_debt(conn, d.id)
            snap = latest_snapshot(conn, d.id)
            p = simulate(d.balance, d.annual_rate, d.monthly_due,
                         next_month(start) if d.paid_this_month else start)
            out.append({
                "id": d.id, "name": d.name, "annual_rate": d.annual_rate,
                "monthly_due": to_yuan(d.monthly_due), "due_day": row["due_day"], "note": row["note"],
                "balance": to_yuan(d.balance),
                "last_snapshot_balance": to_yuan(snap["balance"]),
                "last_snapshot_date": snap["date"],
                "payoff_month": p.payoff_month, "months": p.months,
                "total_interest": to_yuan(p.total_interest) if p.total_interest is not None else None,
            })
        return out

    @api.get("/debts/plan")
    def debt_plan(extra: float = Query(0, ge=0), conn=Depends(get_conn)):
        debts, start = open_debts(conn), today()
        base = plan(debts, 0, start)
        more = plan(debts, to_cents(extra), start)

        def diff(a, b):
            return None if a is None or b is None else a - b

        def yuan(c):
            return None if c is None else to_yuan(c)

        return {
            "baseline": {"months": base.months, "total_interest": yuan(base.total_interest)},
            "with_extra": {"months": more.months, "total_interest": yuan(more.total_interest),
                           "per_debt": more.per_debt},
            "months_saved": diff(base.months, more.months),
            "interest_saved": yuan(diff(base.total_interest, more.total_interest)),
        }

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(INDEX)

    app.include_router(api)
    return app


if "LEDGER_DB" in os.environ and "LEDGER_TOKEN" in os.environ:
    app = create_app(os.environ["LEDGER_DB"], os.environ["LEDGER_TOKEN"])
