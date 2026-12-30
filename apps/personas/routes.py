from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator

from apps.personas import service
from apps.personas.service import PersonaError
from apps.workspaces.deps import current_workspace
from core.middleware import verify_token

router = APIRouter(prefix="/api/v1/personas", tags=["Chat personas"])


class PersonaFields(BaseModel):
    name: str = Field(max_length=40)
    # The keys of TONES, LENGTHS and STYLES in the service
    tone: Literal["friendly", "neutral", "strict", "playful", "formal"] = "friendly"
    length: Literal["short", "balanced", "detailed"] = "balanced"
    style: Literal["direct", "questions", "exams", "analogies", "examples"] = "direct"
    notes: str = Field(default="", max_length=500)

    @field_validator("name")
    @classmethod
    def named(cls, value: str) -> str:
        value = " ".join(value.split())  # it's a one-line label above each reply
        if not value:
            raise ValueError("Give the persona a name.")
        return value

    @field_validator("notes")
    @classmethod
    def trimmed(cls, value: str) -> str:
        return value.strip()


class PersonaChoice(BaseModel):
    id: str = Field(max_length=64)


def _run(fn, *args):
    try:
        return fn(*args)
    except PersonaError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)


@router.get("", summary="Built-in personas, your own, and the one this workspace uses")
async def list_personas(user: dict = Depends(current_workspace)):
    return service.list_for(user["uid"], user["workspace_id"])


@router.put("/selected", summary="Choose who answers in this workspace's chat")
async def select_persona(payload: PersonaChoice, user: dict = Depends(current_workspace)):
    _run(service.select, user["uid"], user["workspace_id"], payload.id)
    return {"selected": payload.id}


@router.post("", status_code=status.HTTP_201_CREATED, summary="Create a persona")
async def create_persona(payload: PersonaFields, user: dict = Depends(verify_token)):
    return _run(service.create, user["uid"], payload.model_dump())


@router.patch("/{persona_id}", summary="Change a persona. The name is always sent; other fields left out stay as they are")
async def update_persona(persona_id: str, payload: PersonaFields, user: dict = Depends(verify_token)):
    return _run(service.update, user["uid"], persona_id, payload.model_dump(exclude_unset=True))


@router.delete("/{persona_id}", summary="Delete a persona. Workspaces using it go back to StudyBuddy")
async def delete_persona(persona_id: str, user: dict = Depends(verify_token)):
    _run(service.delete, user["uid"], persona_id)
    return {"deleted": persona_id}
