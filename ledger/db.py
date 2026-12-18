import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS debts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    annual_rate REAL NOT NULL,
    monthly_due INTEGER NOT NULL,
    due_day INTEGER,
    note TEXT,
    created_at TEXT NOT NULL,
    closed_at TEXT
);
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('income', 'expense', 'repayment')),
    amount INTEGER NOT NULL,
    category TEXT NOT NULL,
    note TEXT,
    debt_id INTEGER REFERENCES debts(id),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS debt_snapshots (
    id INTEGER PRIMARY KEY,
    debt_id INTEGER NOT NULL REFERENCES debts(id),
    date TEXT NOT NULL,
    balance INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn
