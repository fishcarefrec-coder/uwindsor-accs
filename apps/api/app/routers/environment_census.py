from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from ..config import settings
from ..core.limiter import limiter
from ..core.permissions import get_current_user, require_manager_plus
from ..models.user import User
from ..schemas.environment_census import EnvironmentCensusCreate
from ..services.environment_census_service import EnvironmentCensusService

router = APIRouter(prefix="/environment-census", tags=["environment-census"])


# Every signed-in, approved user may record and read. There is deliberately no
# update or delete route: a wrong reading is corrected with a new one.
@router.post("", status_code=201)
@limiter.limit(settings.RATE_LIMIT_DATA_ENTRY)
async def create_environment_census(
    request: Request,
    body: EnvironmentCensusCreate,
    current: User = Depends(get_current_user),
):
    return await EnvironmentCensusService.create(body, current)


@router.get("")
async def list_environment_census(
    room_id: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current: User = Depends(get_current_user),
):
    return await EnvironmentCensusService.list_entries(room_id, date_from, date_to, page, limit)


@router.get("/summary")
async def environment_census_summary(
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    room_id: Optional[str] = None,
    current: User = Depends(require_manager_plus),
):
    """Statistics for the dashboard and the report: the last 30 days unless a range is given."""
    return await EnvironmentCensusService.summary(date_from, date_to, room_id)


@router.get("/export")
async def export_environment_census(
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    room_id: Optional[str] = None,
    current: User = Depends(require_manager_plus),
):
    content, start, end = await EnvironmentCensusService.export_csv(date_from, date_to, room_id, current)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=environment_census_{start}_to_{end}.csv"},
    )
