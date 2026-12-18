def add_debt(db):
    db.execute("INSERT INTO debts (id, name, annual_rate, monthly_due, created_at) VALUES (1, 'x', 0, 100, 'now')")
    db.commit()


def test_summary_math(client, db):
    add_debt(db)
    d = "2026-12-05"
    client.post("/tx", json=[
        {"date": d, "type": "income", "amount": 8000, "category": "工资"},
        {"date": d, "type": "expense", "amount": 35, "category": "餐饮"},
        {"date": d, "type": "expense", "amount": 22, "category": "交通"},
        {"date": d, "type": "repayment", "amount": 3000, "debt_id": 1},
        {"date": "2026-11-30", "type": "expense", "amount": 100, "category": "购物"},
    ])
    assert client.put("/settings", json={"monthly_budget": 4500}).status_code == 200
    s = client.get("/summary?month=2026-12").json()
    assert (s["income"], s["expense"], s["repayment"]) == (8000, 57, 3000)
    assert (s["balance"], s["budget"], s["budget_left"]) == (4943, 4500, 4443)
    assert s["by_category"] == {"餐饮": 35, "交通": 22}


def test_summary_no_budget(client):
    s = client.get("/summary?month=2026-12").json()
    assert s["budget"] is None and s["budget_left"] is None and s["income"] == 0
