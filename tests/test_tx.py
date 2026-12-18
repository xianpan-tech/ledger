from datetime import date, datetime, timezone

from fastapi.testclient import TestClient

import ledger.app as appmod


def exp(amount, **kw):
    return {"date": "2026-12-19", "type": "expense", "amount": amount, "category": "餐饮", **kw}


def test_no_token_401(app):
    assert TestClient(app).get("/tx").status_code == 401
    assert TestClient(app).get("/tx", headers={"X-Token": "bad"}).status_code == 401


def test_amount_cents_exact(client, db):
    r = client.post("/tx", json=[exp(35.1), exp(0.1), exp(19.99)])
    assert r.status_code == 201
    got = sorted(t["amount"] for t in client.get("/tx?month=2026-12").json())
    assert got == [0.1, 19.99, 35.1]
    assert sorted(r["amount"] for r in db.execute("select amount from transactions")) == [10, 1999, 3510]


def test_default_date_uses_today(client, monkeypatch):
    monkeypatch.setattr(appmod, "today", lambda: date(2026, 12, 20))
    r = client.post("/tx", json=[{"type": "expense", "amount": 5, "category": "交通"}])
    assert r.json()[0]["date"] == "2026-12-20"


def test_today_is_shanghai():
    assert appmod.today(datetime(2026, 12, 19, 16, 30, tzinfo=timezone.utc)) == date(2026, 12, 20)


def test_batch_atomic(client):
    r = client.post("/tx", json=[exp(10), exp(5, category="零食")])
    assert r.status_code == 422
    assert client.get("/tx?month=2026-12").json() == []


def test_repayment_requires_debt(client):
    base = {"date": "2026-12-19", "type": "repayment", "amount": 100, "category": "还款"}
    assert client.post("/tx", json=[base]).status_code == 422
    assert client.post("/tx", json=[{**base, "debt_id": 999}]).status_code == 422


def test_patch_delete(client):
    tid = client.post("/tx", json=[exp(10)]).json()[0]["id"]
    assert client.patch(f"/tx/{tid}", json={"amount": 12.5}).status_code == 200
    assert client.get("/tx?month=2026-12").json()[0]["amount"] == 12.5
    assert client.delete(f"/tx/{tid}").status_code == 204
    assert client.delete(f"/tx/{tid}").status_code == 404
    assert client.patch(f"/tx/{tid}", json={"amount": 1}).status_code == 404
