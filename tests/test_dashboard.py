from fastapi.testclient import TestClient


def test_index_public(app):
    r = TestClient(app).get("/")
    assert r.status_code == 200 and "<html" in r.text
