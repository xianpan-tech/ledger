import os
import datetime as dt
from datetime import datetime
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, PositiveFloat, model_validator

from . import db
from .money import to_cents, to_yuan

TZ = ZoneInfo("Asia/Shanghai")
EXPENSE_CATEGORIES = ["餐饮", "交通", "购物", "居住", "通讯", "娱乐", "医疗", "人情", "其他"]
INCOME_CATEGORIES = ["工资", "副业", "其他"]
REPAYMENT_CATEGORY = "还款"


def today(now: Optional[datetime] = None) -> dt.date:
    return (now or datetime.now(TZ)).astimezone(TZ).date()


def now_iso() -> str:
    return datetime.now(TZ).isoformat()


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


class Settings(BaseModel):
    monthly_budget: PositiveFloat


def tx_out(row) -> dict:
    d = dict(row)
    d["amount"] = to_yuan(d["amount"])
    return d


def create_app(db_path: str, token: str) -> FastAPI:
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
    def list_tx(month: Optional[str] = None, conn=Depends(get_conn)):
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
    def summary(month: Optional[str] = None, conn=Depends(get_conn)):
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
        row = conn.execute("SELECT value FROM settings WHERE key = 'monthly_budget'").fetchone()
        budget = int(row["value"]) if row else None
        return {
            "month": month,
            **{k: to_yuan(v) for k, v in totals.items()},
            "balance": to_yuan(totals["income"] - totals["expense"] - totals["repayment"]),
            "budget": to_yuan(budget) if budget is not None else None,
            "budget_left": to_yuan(budget - totals["expense"]) if budget is not None else None,
            "by_category": by_category,
        }

    app.include_router(api)
    return app


if "LEDGER_DB" in os.environ and "LEDGER_TOKEN" in os.environ:
    app = create_app(os.environ["LEDGER_DB"], os.environ["LEDGER_TOKEN"])
