from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from apps.usage import service as usage
from manage import app

client = TestClient(app)

ADMIN_ROUTES = [
    ("get", "/api/v1/admin/overview", None), ("post", "/api/v1/admin/pause", {"paused": True}),
    ("get", "/api/v1/admin/users", None),
    ("post", "/api/v1/admin/users/u1/block", None), ("post", "/api/v1/admin/users/u1/unblock", None),
]


@pytest.mark.parametrize("method,path,body", ADMIN_ROUTES)
def test_students_get_403(test_db, as_user, method, path, body):
    as_user("s1", role="student")
    assert getattr(client, method)(path, **({"json": body} if body else {})).status_code == 403


def test_overview_and_pause(test_db, as_user):
    as_user("a1", role="admin")
    usage.record("s1", "chat", mode="api", cost_usd=0.4, counted=True)
    usage.record("s2", "chat", mode="api", cost_usd=0.1)
    data = client.get("/api/v1/admin/overview").json()
    assert data["spend_today"] == pytest.approx(0.5) and data["active_users_today"] == 2 and data["paused"] is False
    client.post("/api/v1/admin/pause", json={"paused": True})
    assert usage.is_paused()


def test_users_totals_sorted_by_spend(test_db, as_user):
    for uid in ("light", "heavy"):
        test_db["users"].insert_one({"uid": uid, "email": f"{uid}@x.com"})
    usage.record("light", "chat", mode="api", cost_usd=0.1, counted=True)
    usage.record("heavy", "chat", mode="api", cost_usd=0.5, counted=True)
    usage.record("heavy", "quizzes", mode="api", cost_usd=0.2, counted=True)
    usage.record("heavy", "flashcards", mode="api", cost_usd=0.3)  # billed but unusable: spend, not a set
    usage.record("heavy", "upload", mode="upload", counted=True)
    old = datetime.now(timezone.utc) - timedelta(days=8)
    usage.record("light", "chat", mode="api", cost_usd=9.0, counted=True, now=old)  # outside the window
    as_user("a1", role="admin")
    rows = client.get("/api/v1/admin/users").json()["users"]
    assert [r["uid"] for r in rows] == ["heavy", "light"]
    assert {k: rows[0][k] for k in ("messages", "sets", "uploads")} == {"messages": 1, "sets": 1, "uploads": 1}
    assert rows[0]["spend"] == pytest.approx(1.0) and rows[1]["spend"] == pytest.approx(0.1)


def test_block_ends_the_session_and_unblock_allows_login(test_db, as_user):
    creds = {"email": "s@x.com", "password": "password123"}
    reg = client.post("/api/v1/auth/register", json=creds).json()
    token, uid = reg["tokens"]["access_token"], reg["user"]["uid"]
    auth = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/auth/me", headers=auth).status_code == 200

    as_user("a1", role="admin")
    assert client.post(f"/api/v1/admin/users/{uid}/block").status_code == 200
    assert client.post("/api/v1/admin/users/a1/block").status_code == 400  # not yourself
    app.dependency_overrides = {}

    assert client.get("/api/v1/auth/me", headers=auth).status_code == 401
    assert client.post("/api/v1/auth/login", json=creds).status_code == 401

    as_user("a1", role="admin")
    client.post(f"/api/v1/admin/users/{uid}/unblock")
    app.dependency_overrides = {}
    assert client.post("/api/v1/auth/login", json=creds).status_code == 200
