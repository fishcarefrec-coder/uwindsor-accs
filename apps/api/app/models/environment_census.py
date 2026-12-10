from datetime import date, datetime, timezone
from typing import Optional

from beanie import Document
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel


class EnvironmentCensus(Document):
    """
    One reading of the room the tanks are in: air temperature and humidity.

    Immutable, like the water quality log. There is no update and no delete: a
    wrong reading is corrected by recording a new one with a comment, so the
    history of what was written down stays intact.

    This is a collection of its own. It adds nothing to rooms, tanks or any
    other record, so existing data is never touched by it.
    """
    room_id: str
    date: date
    temperature_c: float
    humidity_pct: float
    initials: str
    comments: Optional[str] = None
    # One per submission attempt, supplied by the client. A tap repeated after a
    # reply was lost arrives with the same key and is refused by the unique
    # index rather than recorded twice.
    request_id: Optional[str] = None
    created_by: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "environment_census"
        indexes = [
            [("room_id", ASCENDING), ("date", DESCENDING)],
            [("date", DESCENDING), ("created_at", DESCENDING)],
            # Partial rather than sparse, for the same reason as on census events:
            # only readings that supplied a key take part in the uniqueness check.
            IndexModel(
                [("request_id", ASCENDING)],
                unique=True,
                name="unique_environment_census_request_id",
                partialFilterExpression={"request_id": {"$type": "string"}},
            ),
        ]
