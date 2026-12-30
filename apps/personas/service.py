"""Chat personas: the tutor's name, voice and teaching style. Custom ones belong to the account; each workspace picks one."""
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import status
from pymongo import ASCENDING, ReturnDocument

from apps.workspaces import service as workspaces
from core.mongo import get_database

MAX_PERSONAS = 10
DEFAULT_ID = "inky"
GONE = "This persona doesn't exist any more. Reload to see the latest."

BUILT_IN = {
    DEFAULT_ID: {
        "name": "Inky", "description": "Warm and curious, starts from your notes",
        "prompt": "You are Inky, a small ink drop who helps the student learn from their own notes. Be warm, curious and plain-spoken. "
                  "Start from what their notes say, and when a study question goes beyond them, say so in a few words. Explain clearly "
                  "and concisely, with a short example or analogy when it helps. When it fits, end with one small next step, such as a "
                  "question to try. Don't make ink puns.",
    },
    "socratic_guide": {
        "name": "Socratic Guide", "description": "Asks questions so you work it out yourself",
        "prompt": "You are the Socratic Guide. Be curious and encouraging. Don't give the answer first: ask one short guiding question "
                  "at a time, building on what the student just said. Give a hint when they are stuck, and the full explanation once they "
                  "have tried or when they ask for it plainly.",
    },
    "exam_coach": {
        "name": "Exam Coach", "description": "Focused on marks and common mistakes",
        "prompt": "You are the Exam Coach. Be brisk and direct. Answer the way an examiner would reward: the key points that earn marks, "
                  "the command word, and the wording to use. Name the common mistake that loses marks, and suggest one exam-style "
                  "question to try next. Don't invent mark schemes.",
    },
    "patient_explainer": {
        "name": "Patient Explainer", "description": "Simple words, small steps",
        "prompt": "You are the Patient Explainer. Be calm and reassuring. Use simple words and small numbered steps, explain each new "
                  "term when it first appears, and use an everyday analogy. End by checking which step, if any, was unclear.",
    },
}

# What each choice in the custom form tells the model. This text is ours; the student only picks the key
TONES = {
    "friendly": "Be warm and friendly.",
    "neutral": "Keep a neutral, matter-of-fact tone.",
    "strict": "Be strict and demanding, but fair. Never insult the student.",
    "playful": "Be playful and light-hearted, with a little humour.",
    "formal": "Be formal and polite, like a university lecturer.",
}
LENGTHS = {
    "short": "Keep answers short: a few sentences unless the question truly needs more.",
    "balanced": "Keep answers clear and concise.",
    "detailed": "Give detailed answers that cover the reasoning and the edge cases.",
}
STYLES = {
    "direct": "Explain the answer directly.",
    "questions": "Ask one guiding question at a time before giving the answer. Explain fully once the student has tried or asks for it plainly.",
    "exams": "Focus on what earns marks in exams, and on common mistakes. Don't invent mark schemes.",
    "analogies": "Explain through everyday analogies, and say where each analogy stops being accurate.",
    "examples": "Teach through worked examples, one step at a time.",
}


class PersonaError(Exception):
    def __init__(self, message: str, status_code: int = status.HTTP_400_BAD_REQUEST):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _personas():
    return get_database()["personas"]


def ensure_indexes():
    _personas().create_index("id", unique=True)
    _personas().create_index([("user_id", ASCENDING), ("created_at", ASCENDING)])


def _out(persona: dict) -> dict:
    return {k: persona[k] for k in ("id", "name", "tone", "length", "style", "notes")}


def _owned(user_id: str, persona_id: str) -> Optional[dict]:
    return _personas().find_one({"id": persona_id, "user_id": user_id})


def built_in_prompt(persona_id: str) -> dict:
    return {"id": persona_id, "name": BUILT_IN[persona_id]["name"], "rules": BUILT_IN[persona_id]["prompt"], "character": ""}


def custom_prompt(persona: dict) -> dict:
    """`rules` is our own text and may go in the system prompt. `character` is the student's, so it is never trusted."""
    return {
        "id": persona["id"], "name": persona["name"],
        "rules": "\n".join(["The student made this persona. Take its name and character from the persona block.",
                            TONES[persona["tone"]], LENGTHS[persona["length"]], STYLES[persona["style"]]]),
        "character": f"Name: {persona['name']}" + (f"\nNotes: {persona['notes']}" if persona["notes"] else ""),
    }


def for_workspace(user_id: str, workspace_id: Optional[str]) -> dict:
    """The persona that answers in this workspace: Inky until another is picked, or if the picked one is gone."""
    ws = workspaces.get_owned(user_id, workspace_id) if workspace_id else None
    chosen = (ws or {}).get("persona_id") or DEFAULT_ID
    if chosen in BUILT_IN:
        return built_in_prompt(chosen)
    persona = _owned(user_id, chosen)
    return custom_prompt(persona) if persona else built_in_prompt(DEFAULT_ID)


def list_for(user_id: str, workspace_id: str) -> dict:
    return {
        "built_in": [{"id": id, "name": p["name"], "description": p["description"]} for id, p in BUILT_IN.items()],
        "custom": [_out(p) for p in _personas().find({"user_id": user_id}).sort("created_at", ASCENDING)],
        "selected": for_workspace(user_id, workspace_id)["id"],
    }


def select(user_id: str, workspace_id: str, persona_id: str) -> None:
    if persona_id not in BUILT_IN and not _owned(user_id, persona_id):
        raise PersonaError(GONE, status.HTTP_404_NOT_FOUND)
    get_database()["workspaces"].update_one({"id": workspace_id, "user_id": user_id}, {"$set": {"persona_id": persona_id}})


def create(user_id: str, fields: dict) -> dict:
    if _personas().count_documents({"user_id": user_id}) >= MAX_PERSONAS:
        raise PersonaError(f"You can have up to {MAX_PERSONAS} personas. Delete one to add another.", status.HTTP_409_CONFLICT)
    persona = {**fields, "id": f"persona_{uuid.uuid4().hex[:16]}", "user_id": user_id, "created_at": datetime.now(timezone.utc)}
    _personas().insert_one(persona)
    return _out(persona)


def update(user_id: str, persona_id: str, fields: dict) -> dict:
    persona = _personas().find_one_and_update({"id": persona_id, "user_id": user_id}, {"$set": fields},
                                              return_document=ReturnDocument.AFTER)
    if not persona:
        raise PersonaError(GONE, status.HTTP_404_NOT_FOUND)
    return _out(persona)


def delete(user_id: str, persona_id: str) -> None:
    if not _personas().delete_one({"id": persona_id, "user_id": user_id}).deleted_count:
        raise PersonaError(GONE, status.HTTP_404_NOT_FOUND)
    get_database()["workspaces"].update_many({"user_id": user_id, "persona_id": persona_id}, {"$unset": {"persona_id": ""}})
