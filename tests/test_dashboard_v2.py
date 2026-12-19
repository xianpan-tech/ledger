from datetime import date

import ledger.app as appmod


def test_summary_by_day(client):
    client.post("/tx", json=[
        {"date": "2026-12-18", "type": "expense", "amount": 35, "category": "餐饮"},
        {"date": "2026-12-18", "type": "income", "amount": 100, "category": "副业"},
        {"date": "2026-12-19", "type": "expense", "amount": 22.5, "category": "交通"},
        {"date": "2026-11-30", "type": "expense", "amount": 9, "category": "交通"},
    ])
    s = client.get("/summary?month=2026-12").json()
    assert s["by_day"] == [
        {"date": "2026-12-19", "income": 0, "expense": 22.5, "repayment": 0},
        {"date": "2026-12-18", "income": 100, "expense": 35, "repayment": 0},
    ]


def test_categories(client):
    c = client.get("/categories").json()
    assert c["expense"][0] == "餐饮" and "工资" in c["income"]


def add(client, balance, rate, due, name):
    return client.post("/debts", json={"name": name, "annual_rate": rate, "monthly_due": due,
                                       "balance": balance}).json()["id"]


def test_debt_overview(client, monkeypatch):
    monkeypatch.setattr(appmod, "today", lambda now=None: date(2026, 12, 19))
    add(client, 10000, 0, 3000, "A")   # 还清 2027-03
    add(client, 6000, 0, 1000, "B")    # 还清 2027-05
    o = client.get("/debts/overview").json()
    assert o == {"count": 2, "total_balance": 16000, "total_monthly_due": 4000,
                 "all_clear_month": "2027-05", "total_interest": 0, "unpayable": []}


def test_debt_overview_unpayable(client):
    add(client, 10000, 0.24, 200, "高息")
    o = client.get("/debts/overview").json()
    assert o["all_clear_month"] is None and o["unpayable"] == ["高息"]


def test_debt_overview_empty(client):
    o = client.get("/debts/overview").json()
    assert o["count"] == 0 and o["total_balance"] == 0 and o["all_clear_month"] is None
