from dateutil.parser import parse
from datetime import date
from typing import Literal, Optional
from pydantic import BaseModel, field_validator, model_validator

# Why a population was reduced or corrected, when "death" is not the answer.
# Carried on a manual_adjustment so the ledger keeps its existing event types
# (reports and reconciliation already sum those) while the reason is structured
# enough to report on.
ReasonCode = Literal["correction", "removed_for_use", "culled", "adopted", "other_removal"]

REASON_LABELS = {
    "correction": "Count correction",
    "removed_for_use": "Removed for use",
    "culled": "Culled",
    "adopted": "Adopted",
    "other_removal": "Other removal",
}


class CensusEventCreate(BaseModel):
    tank_assignment_id: str
    event_type: Literal[
        "arrival",
        "death",
        "transfer_in",
        "transfer_out",
        "hatch",
        "manual_adjustment",
        "quarantine_placed",
        "quarantine_lifted"
    ]
    change: int
    reason_code: Optional[ReasonCode] = None
    reason: Optional[str] = None
    notes: Optional[str] = None
    date: Optional[date] = None
    # One per submission attempt, so a retry after a dropped response is
    # recognised instead of applied a second time.
    request_id: Optional[str] = None

    @field_validator("date", mode="before")
    @classmethod
    def parse_date(cls, v):
        if isinstance(v, str):
            try:
                return parse(v).date()
            except Exception:
                raise ValueError("Invalid date format")
        return v

    @model_validator(mode="after")
    def check_reason_code(self):
        if self.reason_code is None:
            return self
        if self.event_type != "manual_adjustment":
            raise ValueError("reason_code is only valid on a manual_adjustment")
        if self.reason_code != "correction" and self.change >= 0:
            raise ValueError(f"{REASON_LABELS[self.reason_code]} must reduce the population")
        if self.reason_code == "other_removal" and not (self.reason or "").strip():
            raise ValueError("Describe the reason for an other removal")
        return self
