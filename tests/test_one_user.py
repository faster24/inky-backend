from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from apps.auth.service import auth_service
from manage import app

client = TestClient(app)
ME, ACCOUNTS, ACCOUNT = "/api/v1/auth/me", "/api/v1/auth/accounts", "/api/v1/auth/account"


def _account(db, uid, **fields):
    db["users"].insert_one({"uid": uid, "email": f"{uid}@x.com", "created_at": datetime.now(timezone.utc), **fields})


def test_an_empty_database_gets_one_account_even_when_requests_arrive_together(test_db):
    auth_service.ensure_indexes()
    try:
        with ThreadPoolExecutor(8) as pool:
            uids = {u["uid"] for u in pool.map(lambda _: auth_service.current_user(), range(16))}
    finally:
        test_db["users"].drop_indexes()  # tests share the collections, and others add users without an email
    assert len(uids) == 1 and test_db["users"].count_documents({}) == 1
    assert client.get(ME).json()["uid"] in uids
    assert client.patch(ME, json={"display_name": " Mya "}).json()["display_name"] == "Mya"


def test_the_only_account_is_opened_without_asking(test_db):
    _account(test_db, "old", disabled=True)  # blocked back when there was an admin: it's still this person's data
    assert client.get(ME).json() == {**client.get(ME).json(), "uid": "old", "email": "old@x.com"}
    assert client.get(ACCOUNTS).json()["current"] == "old"


def test_several_accounts_wait_for_a_pick_and_none_is_changed(test_db):
    for uid in ("empty", "full"):
        _account(test_db, uid)
    test_db["notebook_pages"].insert_many([{"id": "p1", "user_id": "full"}, {"id": "p2", "user_id": "full"}])
    test_db["documents"].insert_one({"id": "d1", "user_id": "full"})
    before = list(test_db["users"].find())

    assert client.get(ME).status_code == 409 and client.get("/api/v1/workspaces").status_code == 409
    shown = client.get(ACCOUNTS).json()
    assert shown["current"] is None and [a["uid"] for a in shown["accounts"]] == ["full", "empty"]
    assert {k: shown["accounts"][0][k] for k in ("pages", "files", "chats")} == {"pages": 2, "files": 1, "chats": 0}
    assert "password_hash" not in str(shown)

    assert client.put(ACCOUNT, json={"uid": "nobody"}).status_code == 404
    client.put(ACCOUNT, json={"uid": "empty"})
    assert client.get(ME).json()["uid"] == "empty"
    client.delete(ACCOUNT)
    assert client.get(ME).status_code == 409
    assert list(test_db["users"].find()) == before


@pytest.mark.parametrize("headers", [
    {},                                                                                  # curl, scripts
    {"host": "127.0.0.1:8000"}, {"host": "[::1]:8000"},
    {"host": "localhost:5174", "origin": "http://localhost:5174"},                       # Vite on another free port
    {"host": "localhost:8000", "origin": "http://localhost:5173", "sec-fetch-site": "same-site"},
    {"host": "localhost:8000", "origin": "app://obsidian.md"},
    {"host": "localhost:8000", "sec-fetch-site": "none"},
])
def test_this_computer_gets_in(test_db, headers):
    assert client.get(ME, headers=headers).status_code == 200


@pytest.mark.parametrize("headers", [
    {"host": "192.168.1.20:8000"}, {"host": "evil.example"}, {"host": "localhost.evil.example"}, {"host": ""}, {"host": "[::1"},
    {"host": "evil.example", "origin": "http://evil.example"},                           # its name pointed at 127.0.0.1
    {"host": "localhost:8000", "origin": "https://evil.example"}, {"host": "localhost:8000", "origin": "null"},
    {"host": "localhost:8000", "origin": "http://localhost:9999"},
    {"host": "localhost:8000", "sec-fetch-site": "cross-site"},
])
def test_other_computers_and_websites_are_refused(test_db, headers):
    for call in (client.get, client.delete, client.options):
        assert call(ACCOUNT if call is client.delete else ME, headers=headers).status_code == 403
    assert test_db["users"].count_documents({}) == 0


def test_the_server_listens_on_this_computer_only():
    source = open("manage.py").read()
    assert 'host="127.0.0.1"' in source and "settings.host" not in source
