import threading

import pytest

from ledger import db
from ledger.app import create_app


def test_conn_usable_across_threads(tmp_path):
    conn, res = db.connect(str(tmp_path / "x.db")), []
    t = threading.Thread(target=lambda: res.append(conn.execute("select 1").fetchone()[0]))
    t.start(); t.join()
    assert res == [1]


def test_patch_tx_null_date_422(client):
    tid = client.post("/tx", json=[{"type": "expense", "amount": 1, "category": "餐饮"}]).json()[0]["id"]
    assert client.patch(f"/tx/{tid}", json={"date": None}).status_code == 422


@pytest.mark.parametrize("field", ["name", "annual_rate", "monthly_due"])
def test_patch_debt_null_422(client, field):
    i = client.post("/debts", json={"name": "x", "annual_rate": 0.1, "monthly_due": 100, "balance": 1000}).json()["id"]
    assert client.patch(f"/debts/{i}", json={field: None}).status_code == 422


def test_plan_negative_extra_422(client):
    assert client.get("/debts/plan?extra=-500").status_code == 422


def test_annual_rate_must_be_fraction(client):
    r = client.post("/debts", json={"name": "x", "annual_rate": 18, "monthly_due": 100, "balance": 1000})
    assert r.status_code == 422


@pytest.mark.parametrize("m", ["2026-1", "%", "2026-12-01"])
def test_bad_month_422(client, m):
    assert client.get(f"/tx?month={m}").status_code == 422
    assert client.get(f"/summary?month={m}").status_code == 422


def test_empty_token_refused(tmp_path):
    with pytest.raises(ValueError):
        create_app(str(tmp_path / "x.db"), "")
