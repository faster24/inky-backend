"""Which AI the person picked in Settings, and their own AI provider key."""
from dataclasses import dataclass, field
from typing import Optional

from cryptography.fernet import InvalidToken

from apps.integrations.service import seal, unseal
from core.mongo import get_database
from core.settings import settings

# A fixed list: with any other LiteLLM provider name, a user could reach one that runs on the server's credentials
PROVIDERS = {"openai": "OpenAI", "anthropic": "Anthropic", "gemini": "Google Gemini", "openrouter": "OpenRouter"}


@dataclass
class OwnKey:
    provider: str
    model: str
    key: str = field(repr=False)


class KeyUnreadable(Exception):
    """INTEGRATIONS_KEY changed or was removed after this key was saved."""


def _keys():
    # Not on the user document, so no user response can ever include it
    return get_database()["ai_keys"]


def picked(user_id: str) -> Optional[str]:
    # Not `llm_provider`: some accounts still have one from an older version, and it must not count as a pick
    return (get_database()["users"].find_one({"uid": user_id}, {"ai_choice": 1}) or {}).get("ai_choice")


def pick(user_id: str, choice: Optional[str]) -> None:
    get_database()["users"].update_one({"uid": user_id}, {"$set": {"ai_choice": choice}})


def ensure_indexes():
    _keys().create_index("user_id", unique=True)


def available() -> bool:
    return bool(settings.integrations_key)


def out(user_id: str) -> dict:
    """What the browser may see: never the key itself."""
    found = _keys().find_one({"user_id": user_id}) or {}
    return {"available": available(), **{name: found.get(name) for name in ("provider", "model", "last4")}}


def save(user_id: str, own: OwnKey) -> None:
    _keys().update_one({"user_id": user_id}, {"$set": {
        "provider": own.provider, "model": own.model, "sealed_key": seal(own.key), "last4": own.key[-4:]}}, upsert=True)


def remove(user_id: str) -> None:
    _keys().delete_one({"user_id": user_id})


def for_user(user_id: str) -> Optional[OwnKey]:
    found = _keys().find_one({"user_id": user_id})
    if not found:
        return None
    try:
        return OwnKey(found["provider"], found["model"], unseal(found["sealed_key"]))
    except (InvalidToken, ValueError):
        raise KeyUnreadable()
