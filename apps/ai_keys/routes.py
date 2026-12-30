from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from apps.ai_keys import service
from apps.chat.clis import CLIS, installed
from apps.chat.llm import LLMError, check_own_key, choice_for, llm_client
from apps.usage import service as usage
from core.middleware import verify_token
from core.settings import settings

router = APIRouter(prefix="/api/v1/ai-key", tags=["Your AI key"])
ai_router = APIRouter(prefix="/api/v1/ai", tags=["Your AI"])


class AiChoice(BaseModel):
    choice: Literal["claude", "codex", "gemini", "key", "server"]  # the keys of CLIS, a saved key, or LLM_MODE=api


def _ai(user_id: str) -> dict:
    ready = installed()
    return {
        "using": choice_for(user_id),
        "clis": [{"id": cli, "name": about.name, "login": about.login, "installed": cli in ready} for cli, about in CLIS.items()],
        # Only when .env sets it up, since that's the only one with a bill Inky counts
        "server": {"spend_today": round(usage.spend_today_utc(), 4), "cap": settings.ai_daily_spend_cap_usd}
        if settings.llm_mode == "api" else None,
    }


@ai_router.get("", summary="Which AI answers, and what else could")
async def get_ai(user: dict = Depends(verify_token)):
    return _ai(user["uid"])


@ai_router.put("", summary="Pick which AI answers")
async def pick_ai(payload: AiChoice, user: dict = Depends(verify_token)):
    choice = payload.choice
    if choice in CLIS and choice not in installed():
        problem = f"{CLIS[choice].name} isn't installed on this computer."
    elif choice == "key" and not service.out(user["uid"])["provider"]:
        problem = "Add your AI key first."
    elif choice == "server" and settings.llm_mode != "api":
        problem = "Set LLM_MODE=api in .env first."
    else:
        service.pick(user["uid"], choice)
        return _ai(user["uid"])
    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=problem)


@ai_router.post("/test", summary="Ask one AI a tiny question, without picking it")
async def test_ai(payload: AiChoice, user: dict = Depends(verify_token)):
    # A real question, because a CLI can say it's signed in when its sign-in has expired
    try:
        await llm_client.complete([{"role": "user", "content": "Reply with exactly: OK"}],
                                  user_id=user["uid"], task="chat", timeout=60, choice=payload.choice)
    except LLMError as e:
        return {"ok": False, "message": e.message}
    return {"ok": True, "message": None}


class AiKeyRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    provider: Literal["openai", "anthropic", "gemini", "openrouter"]  # the keys of PROVIDERS in the service
    model: str = Field(max_length=200, pattern=r"^[\w.:@/-]+$")
    # Visible ASCII only, since it's sent as a header. Never empty: LiteLLM would then use the server's own key
    key: str = Field(min_length=8, max_length=500, pattern=r"^[!-~]+$", repr=False)


@router.get("", summary="The AI key you saved: its provider, model and last 4 characters")
async def get_key(user: dict = Depends(verify_token)):
    return service.out(user["uid"])


@router.put("", summary="Save your own AI key, after checking that it works")
async def save_key(payload: AiKeyRequest, user: dict = Depends(verify_token)):
    if not service.available():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Set INTEGRATIONS_KEY in the backend's .env first, so the key can be stored safely.")
    own = service.OwnKey(payload.provider, payload.model, payload.key)
    try:
        await check_own_key(own)
    except LLMError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    service.save(user["uid"], own)
    service.pick(user["uid"], "key")
    return service.out(user["uid"])


@router.delete("", summary="Remove your AI key")
async def remove_key(user: dict = Depends(verify_token)):
    service.remove(user["uid"])
    if service.picked(user["uid"]) == "key":
        service.pick(user["uid"], None)
    return service.out(user["uid"])
