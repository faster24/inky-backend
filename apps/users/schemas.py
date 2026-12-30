from pydantic import BaseModel, field_validator, ConfigDict
from typing import Optional


class UpdateProfileRequest(BaseModel):
    display_name: Optional[str] = None

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, v):
        if v is None:
            return None
        v = v.strip()
        if len(v) > 100:
            raise ValueError("Display name must be at most 100 characters long")
        return v or None

    model_config = ConfigDict(
        json_schema_extra={"example": {"display_name": "Jane Doe"}}
    )


class PickAccountRequest(BaseModel):
    uid: str
