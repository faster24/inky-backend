import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import litellm
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from apps.ai_keys import service as ai_keys
from apps.chat import llm
from apps.chat.llm import LLMError
from core.settings import settings
from manage import app

client = TestClient(app)
K = "/api/v1/ai-key"
SECRET = "sk-test-SECRET-1234"
MINE = {"provider": "openrouter", "model": "acme/small:free", "key": SECRET}
CLAUDE = ("from claude", {"provider": "claude", "model": "claude"})


def _reply(text="from my key"):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
                           usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=500))


def _failure(kind, message=f"bad: {SECRET}"):
    return kind(message=message, model="m", llm_provider="p")


@pytest.fixture
def ai(test_db, as_user, monkeypatch):
    monkeypatch.setattr(settings, "integrations_key", Fernet.generate_key().decode())
    as_user("user_a")
    with patch.object(llm.litellm, "acompletion", AsyncMock(return_value=_reply())) as mine, \
            patch.object(llm, "installed", lambda: ["claude"]), \
            patch.object(llm, "call_cli", AsyncMock(return_value=CLAUDE)) as cli:
        yield SimpleNamespace(db=test_db, mine=mine, cli=cli)


async def _ask(uid="user_a"):
    return (await llm.llm_client.complete([{"role": "user", "content": "hi"}], user_id=uid, task="chat")).content


def test_the_key_is_checked_then_stored_encrypted_and_never_sent_back(ai):
    assert client.get(K).json() == {"available": True, "provider": None, "model": None, "last4": None}
    saved = client.put(K, json={**MINE, "key": f" {SECRET}\n"})
    assert saved.json() == client.get(K).json() == {"available": True, "provider": "openrouter", "model": "acme/small:free", "last4": "1234"}
    assert ai.mine.call_args.kwargs["api_key"] == SECRET and ai.mine.call_args.kwargs["model"] == "openrouter/acme/small:free"
    assert "SECRET" not in str(ai.db["ai_keys"].find_one())


@pytest.mark.asyncio
async def test_own_key_is_used_only_for_its_owner_and_costs_nothing_here(ai):
    client.put(K, json=MINE)
    assert await _ask() == "from my key" and await _ask("user_b") == "from claude"
    record = ai.db["ai_usage"].find_one({"user_id": "user_a"})
    assert (record["mode"], record["cost_usd"], record["input_tokens"]) == ("own_key", 0.0, 1000)
    client.delete(K)
    assert await _ask() == "from claude"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,code,says", [
    (litellm.AuthenticationError, 400, "refused your AI key"),
    (litellm.RateLimitError, 429, "out of credit"),
    (litellm.NotFoundError, 400, "no model called"),
    (litellm.BadRequestError, 400, "couldn't use"),
    (litellm.Timeout, 503, "too long"),
    (litellm.APIConnectionError, 503, "unavailable"),
])
async def test_a_failing_own_key_says_why_and_never_uses_another_ai(ai, caplog, kind, code, says):
    client.put(K, json=MINE)
    ai.mine.side_effect = _failure(kind)
    with caplog.at_level(logging.DEBUG), pytest.raises(LLMError) as e:
        await _ask()
    assert e.value.status_code == code and says in e.value.message
    ai.cli.assert_not_called()
    assert "SECRET" not in caplog.text + e.value.message


def test_a_key_that_fails_its_check_is_not_saved(ai):
    ai.mine.side_effect = _failure(litellm.AuthenticationError)
    refused = client.put(K, json=MINE)
    assert refused.status_code == 400 and "OpenRouter refused" in refused.json()["detail"]
    assert client.get(K).json()["provider"] is None


@pytest.mark.asyncio
async def test_own_key_works_past_the_spend_cap(ai, monkeypatch):
    client.put(K, json=MINE)
    monkeypatch.setattr(settings, "ai_daily_spend_cap_usd", 0.0)
    assert await _ask() == "from my key"


@pytest.mark.asyncio
async def test_a_key_that_cant_be_decrypted_any_more_asks_for_it_again(ai, monkeypatch):
    client.put(K, json=MINE)
    for changed in (Fernet.generate_key().decode(), ""):
        monkeypatch.setattr(settings, "integrations_key", changed)
        with pytest.raises(LLMError, match="Add it again"):
            await _ask()
    ai.cli.assert_not_called()


def test_saving_a_key_picks_it_and_it_stays_saved_while_a_cli_is_used(ai):
    ai.db["users"].insert_one({"uid": "user_a"})
    client.put(K, json=MINE)
    using = lambda: client.get("/api/v1/ai").json()["using"]  # noqa: E731
    assert using() == "key"
    client.put("/api/v1/ai", json={"choice": "claude"})
    assert using() == "claude" and client.get(K).json()["last4"] == "1234"
    client.put("/api/v1/ai", json={"choice": "key"})
    client.delete(K)
    assert using() == "claude"


# An empty key or another provider would make LiteLLM use the credentials in .env
@pytest.mark.parametrize("change", [{"key": ""}, {"key": "   "}, {"key": "has space inside"}, {"provider": "bedrock"},
                                    {"provider": "ollama"}, {"model": ""}, {"model": "a b"}])
def test_bad_input_never_reaches_a_provider(ai, change):
    assert client.put(K, json={**MINE, **change}).status_code == 422
    ai.mine.assert_not_called()


def test_a_server_without_an_encryption_key_says_so(ai, monkeypatch):
    monkeypatch.setattr(settings, "integrations_key", "")
    assert client.get(K).json()["available"] is False
    assert client.put(K, json=MINE).status_code == 409
    ai.mine.assert_not_called()


def test_the_key_is_hidden_when_printed():
    assert "SECRET" not in repr(ai_keys.OwnKey("openai", "m", SECRET))
