import csv
from datetime import date, datetime, timedelta, timezone
from io import StringIO
from typing import Any, Dict, List, Optional

from bson import ObjectId
from fastapi import HTTPException, status
from pymongo.errors import DuplicateKeyError

from ..models.audit_log import AuditLog
from ..models.environment_census import EnvironmentCensus
from ..models.facility import Room
from ..models.user import User
from ..repositories.audit_repository import AuditRepository
from ..schemas.environment_census import EnvironmentCensusCreate

# How far back a missed reading may still be entered.
MAX_BACKFILL_DAYS = 31
# The longest range a summary or export covers in one request.
MAX_RANGE_DAYS = 366
DEFAULT_RANGE_DAYS = 30
MAX_LISTED_MISSING_DAYS = 62


def _midnight(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time())


def csv_safe(value: Any) -> str:
    """Stop a spreadsheet treating typed text as a formula (=, +, -, @ at the start)."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _stats(values: List[float]) -> Dict[str, Optional[float]]:
    if not values:
        return {"min": None, "max": None, "average": None, "latest": None}
    return {
        "min": round(min(values), 1),
        "max": round(max(values), 1),
        "average": round(sum(values) / len(values), 1),
        "latest": round(values[-1], 1),
    }


def _present(entry: EnvironmentCensus, recorded_by: Optional[str] = None) -> Dict[str, Any]:
    out = entry.model_dump(mode="json")
    out["id"] = str(entry.id)
    out.pop("revision_id", None)
    out["recorded_by"] = recorded_by
    return out


class EnvironmentCensusService:
    """Room temperature and humidity readings. Add-only: nothing here edits or removes a record."""

    @staticmethod
    async def _resolve_room(room_id: Optional[str]) -> Room:
        if room_id:
            room = await Room.get(room_id) if ObjectId.is_valid(room_id) else None
            if not room or room.deleted or not room.active:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Room not found")
            return room

        rooms = await Room.find({"deleted": False, "active": True}).limit(2).to_list()
        if not rooms:
            raise HTTPException(status.HTTP_409_CONFLICT, "No room has been set up yet")
        if len(rooms) > 1:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose which room this reading is for")
        return rooms[0]

    @staticmethod
    def _check_date(day: date) -> None:
        # A day ahead of UTC is allowed: a tablet in the evening is already on
        # tomorrow's date by the server's clock, never the other way round.
        today = datetime.now(timezone.utc).date()
        if day > today + timedelta(days=1):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "The date cannot be in the future")
        if day < today - timedelta(days=MAX_BACKFILL_DAYS):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"A reading can be entered for up to {MAX_BACKFILL_DAYS} days back",
            )

    @staticmethod
    async def create(body: EnvironmentCensusCreate, current_user: User) -> Dict[str, Any]:
        room = await EnvironmentCensusService._resolve_room(body.room_id)
        day = body.date or datetime.now(timezone.utc).date()
        EnvironmentCensusService._check_date(day)

        entry = EnvironmentCensus(
            room_id=str(room.id),
            date=day,
            temperature_c=body.temperature_c,
            humidity_pct=body.humidity_pct,
            initials=body.initials,
            comments=body.comments,
            request_id=body.request_id,
            created_by=str(current_user.id),
        )
        try:
            await entry.insert()
        except DuplicateKeyError:
            if body.request_id is None:
                raise
            # A repeat of a submission that already went through.
            earlier = await EnvironmentCensus.find_one({"request_id": body.request_id})
            return {"message": "Environment census already recorded", "duplicate": True,
                    "entry": _present(earlier) if earlier else None}

        await AuditRepository.insert(AuditLog(
            actor_id=str(current_user.id),
            actor_role=str(current_user.role.value if current_user.role else "none"),
            action="create",
            entity_type="environment_census",
            entity_id=str(entry.id),
            before=None,
            after=entry.model_dump(mode="json"),
        ))
        return {"message": "created", "duplicate": False, "entry": _present(entry)}

    @staticmethod
    def _range(date_from: Optional[date], date_to: Optional[date]) -> tuple:
        end = date_to or datetime.now(timezone.utc).date()
        start = date_from or end - timedelta(days=DEFAULT_RANGE_DAYS - 1)
        if start > end:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "The start date must be on or before the end date")
        if (end - start).days + 1 > MAX_RANGE_DAYS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Choose a range of at most {MAX_RANGE_DAYS} days")
        return start, end

    @staticmethod
    async def _entries_in_range(start: date, end: date, room_id: Optional[str]) -> List[EnvironmentCensus]:
        query: Dict[str, Any] = {"date": {"$gte": _midnight(start), "$lte": _midnight(end)}}
        if room_id:
            query["room_id"] = room_id
        return await EnvironmentCensus.find(query).sort([("date", 1), ("created_at", 1)]).to_list()

    @staticmethod
    async def summary(date_from: Optional[date], date_to: Optional[date], room_id: Optional[str]) -> Dict[str, Any]:
        """Statistics, a per-day series and the days without a reading, for the dashboard and the report."""
        start, end = EnvironmentCensusService._range(date_from, date_to)
        entries = await EnvironmentCensusService._entries_in_range(start, end, room_id)

        by_day: Dict[str, List[EnvironmentCensus]] = {}
        for e in entries:
            by_day.setdefault(e.date.isoformat(), []).append(e)
        series = []
        for day in sorted(by_day):
            rows = by_day[day]
            t = [r.temperature_c for r in rows]
            h = [r.humidity_pct for r in rows]
            series.append({
                "date": day, "readings": len(rows),
                "temperature_min": round(min(t), 1), "temperature_max": round(max(t), 1),
                "temperature_average": round(sum(t) / len(t), 1),
                "humidity_min": round(min(h), 1), "humidity_max": round(max(h), 1),
                "humidity_average": round(sum(h) / len(h), 1),
            })

        days_in_range = (end - start).days + 1
        every_day = [(start + timedelta(days=i)).isoformat() for i in range(days_in_range)]
        missing = [d for d in every_day if d not in by_day]

        latest_query: Dict[str, Any] = {"room_id": room_id} if room_id else {}
        latest = await EnvironmentCensus.find(latest_query).sort([("date", -1), ("created_at", -1)]).limit(1).to_list()
        latest_row = None
        if latest:
            names = {}
            if ObjectId.is_valid(latest[0].created_by):
                who = await User.get(latest[0].created_by)
                names[latest[0].created_by] = f"{who.first_name} {who.last_name}".strip() if who else None
            latest_row = _present(latest[0], names.get(latest[0].created_by))

        today = datetime.now(timezone.utc).date()
        today_query: Dict[str, Any] = {"date": {"$gte": _midnight(today), "$lte": _midnight(today)}}
        if room_id:
            today_query["room_id"] = room_id
        return {
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "total_readings": len(entries),
            "days_in_range": days_in_range,
            "days_with_readings": len(by_day),
            "missing_days": missing[:MAX_LISTED_MISSING_DAYS],
            "missing_days_total": len(missing),
            "temperature_c": _stats([e.temperature_c for e in entries]),
            "humidity_pct": _stats([e.humidity_pct for e in entries]),
            "series": series,
            "latest": latest_row,
            "readings_today": await EnvironmentCensus.find(today_query).count(),
        }

    @staticmethod
    async def export_csv(date_from: Optional[date], date_to: Optional[date], room_id: Optional[str], actor: User) -> tuple:
        start, end = EnvironmentCensusService._range(date_from, date_to)
        entries = await EnvironmentCensusService._entries_in_range(start, end, room_id)

        user_ids = {e.created_by for e in entries if ObjectId.is_valid(e.created_by)}
        users = await User.find({"_id": {"$in": [ObjectId(u) for u in user_ids]}}).to_list() if user_ids else []
        names = {str(u.id): f"{u.first_name} {u.last_name}".strip() for u in users}
        room_ids = {e.room_id for e in entries if ObjectId.is_valid(e.room_id)}
        rooms = await Room.find({"_id": {"$in": [ObjectId(r) for r in room_ids]}}).to_list() if room_ids else []
        room_numbers = {str(r.id): r.room_number for r in rooms}

        buf = StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Date", "Room", "Temperature (°C)", "Humidity (%)", "Initials", "Comments",
                         "Entered At (UTC)", "Entered By"])
        for e in entries:
            writer.writerow([
                e.date.isoformat(), csv_safe(room_numbers.get(e.room_id, "")), e.temperature_c, e.humidity_pct,
                csv_safe(e.initials), csv_safe(e.comments), e.created_at.strftime("%Y-%m-%d %H:%M"),
                csv_safe(names.get(e.created_by, "")),
            ])

        from .export_service import ExportService
        await ExportService.write_export_audit_log(actor, "csv", start, end, {"environment_census": len(entries)})
        # The byte order mark makes Excel read the degree sign correctly.
        return ("\ufeff" + buf.getvalue()).encode("utf-8"), start, end

    @staticmethod
    async def list_entries(
        room_id: Optional[str],
        date_from: Optional[date],
        date_to: Optional[date],
        page: int,
        limit: int,
    ) -> Dict[str, Any]:
        query: Dict[str, Any] = {}
        if room_id:
            query["room_id"] = room_id
        if date_from or date_to:
            query["date"] = {}
            if date_from:
                query["date"]["$gte"] = datetime.combine(date_from, datetime.min.time())
            if date_to:
                query["date"]["$lte"] = datetime.combine(date_to, datetime.min.time())

        total = await EnvironmentCensus.find(query).count()
        items = await (
            EnvironmentCensus.find(query)
            .sort([("date", -1), ("created_at", -1)])
            .skip((page - 1) * limit)
            .limit(limit)
            .to_list()
        )

        user_ids = {i.created_by for i in items if ObjectId.is_valid(i.created_by)}
        users = await User.find({"_id": {"$in": [ObjectId(u) for u in user_ids]}}).to_list() if user_ids else []
        names = {str(u.id): f"{u.first_name} {u.last_name}".strip() for u in users}

        rooms = await Room.find(
            {"_id": {"$in": [ObjectId(r) for r in {i.room_id for i in items} if ObjectId.is_valid(r)]}}
        ).to_list() if items else []
        room_numbers = {str(r.id): r.room_number for r in rooms}

        out = []
        for item in items:
            row = _present(item, names.get(item.created_by))
            row["room_number"] = room_numbers.get(item.room_id)
            out.append(row)
        return {
            "items": out,
            "total": total,
            "page": page,
            "limit": limit,
            "total_pages": (total + limit - 1) // limit if limit > 0 else 1,
        }
