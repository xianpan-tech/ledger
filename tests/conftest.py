import pytest
from fastapi.testclient import TestClient
from ledger.app import create_app


@pytest.fixture
def app(tmp_path):
    return create_app(str(tmp_path / "t.db"), "t")


@pytest.fixture
def client(app):
    c = TestClient(app)
    c.headers["X-Token"] = "t"
    return c


@pytest.fixture
def db(app):
    import sqlite3
    conn = sqlite3.connect(app.state.db_path)
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()
