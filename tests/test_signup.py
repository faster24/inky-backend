from fastapi.testclient import TestClient

from manage import app

client = TestClient(app)
NEW = {"email": "new@x.com", "password": "password123"}


def test_anyone_can_register_and_log_in(test_db):
    assert client.post("/api/v1/auth/register", json=NEW).status_code == 201
    assert client.post("/api/v1/auth/register", json=NEW).status_code == 400  # same email again
    assert client.post("/api/v1/auth/login", json=NEW).status_code == 200


def test_closed_sign_up_refuses_new_accounts_but_not_old_ones(test_db, monkeypatch):
    client.post("/api/v1/auth/register", json=NEW)
    monkeypatch.setattr("core.settings.settings.allow_signups", False)
    refused = client.post("/api/v1/auth/register", json={**NEW, "email": "late@x.com"})
    assert refused.status_code == 403 and "closed" in refused.json()["detail"]
    assert test_db["users"].count_documents({}) == 1
    assert client.post("/api/v1/auth/login", json=NEW).status_code == 200
