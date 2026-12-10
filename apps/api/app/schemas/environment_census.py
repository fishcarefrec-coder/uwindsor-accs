import re
from datetime import date as date_type
from typing import Optional

from pydantic import BaseModel, Field, field_validator

# Wide enough to catch a typo (250 for 25.0) without refusing a real reading.
MIN_TEMPERATURE_C = -10.0
MAX_TEMPERATURE_C = 60.0

_INITIALS = re.compile(r"^[A-Za-z][A-Za-z.\-]{0,5}$")


class EnvironmentCensusCreate(BaseModel):
    # Left out when the facility has a single room, which is the normal case.
    room_id: Optional[str] = None
    # Defaults to today. Earlier days are allowed so a missed reading can be
    # entered afterwards; the record still carries the time it was entered.
    date: Optional[date_type] = None
    temperature_c: float = Field(ge=MIN_TEMPERATURE_C, le=MAX_TEMPERATURE_C, allow_inf_nan=False)
    humidity_pct: float = Field(ge=0, le=100, allow_inf_nan=False)
    initials: str
    comments: Optional[str] = Field(default=None, max_length=1000)
    request_id: Optional[str] = Field(default=None, max_length=100)

    @field_validator("initials")
    @classmethod
    def _initials(cls, value: str) -> str:
        value = value.strip()
        if not _INITIALS.match(value):
            raise ValueError("Initials must be 1 to 6 letters")
        return value.upper()

    @field_validator("comments")
    @classmethod
    def _comments(cls, value: Optional[str]) -> Optional[str]:
        value = (value or "").strip()
        return value or None
