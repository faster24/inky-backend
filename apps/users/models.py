from datetime import datetime, timezone

from pydantic import BaseModel


def _to_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    # pymongo returns naive datetimes that are already in UTC
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


class User(BaseModel):
    uid: str
    display_name: str | None = None
    # Only accounts from before sign-in was removed have one
    email: str | None = None
    created_at: str

    @classmethod
    def from_document(cls, user: dict):
        return cls(uid=user["uid"], display_name=user.get("display_name"), email=user.get("email"),
                   created_at=_to_iso(user["created_at"]))
