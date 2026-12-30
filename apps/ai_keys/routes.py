from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from apps.ai_keys import service
from apps.chat.llm import LLMError, check_own_key
from core.middleware import verify_token

router = APIRouter(prefix="/api/v1/ai-key", tags=["Your AI key"])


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
                            detail="This server can't store keys yet. Whoever runs it has to set INTEGRATIONS_KEY first.")
    own = service.OwnKey(payload.provider, payload.model, payload.key)
    try:
        await check_own_key(own)
    except LLMError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    service.save(user["uid"], own)
    return service.out(user["uid"])


@router.delete("", summary="Remove your AI key and use the server's AI again")
async def remove_key(user: dict = Depends(verify_token)):
    service.remove(user["uid"])
    return service.out(user["uid"])
