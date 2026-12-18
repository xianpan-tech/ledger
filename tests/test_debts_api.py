def new_debt(client, balance=10000, rate=0.0, due=1000, name="信用卡"):
    r = client.post("/debts", json={"name": name, "annual_rate": rate, "monthly_due": due,
                                    "due_day": 10, "balance": balance})
    assert r.status_code == 201
    return r.json()["id"]


def repay(client, debt_id, amount):
    assert client.post("/tx", json=[{"type": "repayment", "amount": amount, "debt_id": debt_id}]).status_code == 201


def debt(client, debt_id):
    return next(d for d in client.get("/debts").json() if d["id"] == debt_id)


def test_balance_after_repayment(client):
    i = new_debt(client)
    repay(client, i, 3000)
    assert debt(client, i)["balance"] == 7000


def test_snapshot_same_day_order(client):
    i = new_debt(client)
    repay(client, i, 1000)
    assert client.post(f"/debts/{i}/snapshot", json={"balance": 9000}).status_code == 201
    assert debt(client, i)["balance"] == 9000
    repay(client, i, 500)
    assert debt(client, i)["balance"] == 8500


def test_balance_floor_zero(client):
    i = new_debt(client, balance=100)
    repay(client, i, 300)
    assert debt(client, i)["balance"] == 0


def test_never_payoff_api(client):
    i = new_debt(client, balance=10000, rate=0.24, due=200)
    r = client.get("/debts")
    assert r.status_code == 200
    d = debt(client, i)
    assert d["payoff_month"] is None and d["months"] is None


def test_payoff_fields(client):
    i = new_debt(client, balance=10000, rate=0.0, due=3000)
    d = debt(client, i)
    assert (d["months"], d["total_interest"]) == (4, 0)
    assert d["last_snapshot_date"] and d["annual_rate"] == 0 and d["monthly_due"] == 3000


def test_plan_endpoint(client):
    new_debt(client, balance=5000, rate=0.18, due=200, name="卡")
    new_debt(client, balance=3000, rate=0.06, due=200, name="贷")
    r = client.get("/debts/plan?extra=500").json()
    assert r["interest_saved"] > 0 and r["months_saved"] >= 0
    assert set(r["with_extra"]["per_debt"]) == {"1", "2"} or set(r["with_extra"]["per_debt"]) == {1, 2}


def test_closed_hidden(client):
    i = new_debt(client)
    assert client.patch(f"/debts/{i}", json={"closed": True}).status_code == 200
    assert all(d["id"] != i for d in client.get("/debts").json())


def test_patch_debt_fields(client):
    i = new_debt(client)
    client.patch(f"/debts/{i}", json={"monthly_due": 2500, "annual_rate": 0.1})
    d = debt(client, i)
    assert (d["monthly_due"], d["annual_rate"]) == (2500, 0.1)


def test_unknown_debt_404(client):
    assert client.patch("/debts/99", json={"note": "x"}).status_code == 404
    assert client.post("/debts/99/snapshot", json={"balance": 1}).status_code == 404


def test_payoff_month_stable_after_paying_this_month(client, monkeypatch):
    from datetime import date
    import ledger.app as appmod
    monkeypatch.setattr(appmod, "today", lambda now=None: date(2026, 12, 19))
    i = new_debt(client, balance=10000, rate=0.0, due=3000)
    assert debt(client, i)["payoff_month"] == "2027-03"
    repay(client, i, 3000)
    d = debt(client, i)
    assert (d["balance"], d["payoff_month"]) == (7000, "2027-03")
