import pytest
from pydantic import ValidationError

from app.schemas.census import CensusEventCreate


def make(**kw):
    base = dict(tank_assignment_id="ta1", event_type="manual_adjustment", change=-3)
    base.update(kw)
    return CensusEventCreate(**base)


def test_legacy_payload_without_reason_code_still_valid():
    assert make(change=2).reason_code is None


@pytest.mark.parametrize("code", ["removed_for_use", "culled", "adopted"])
def test_removal_codes_accept_negative_change(code):
    assert make(reason_code=code).reason_code == code


def test_removal_code_rejects_positive_change():
    with pytest.raises(ValidationError):
        make(reason_code="culled", change=3)


def test_correction_may_go_either_way():
    assert make(reason_code="correction", change=4).change == 4
    assert make(reason_code="correction", change=-4).change == -4


def test_other_removal_requires_description():
    with pytest.raises(ValidationError):
        make(reason_code="other_removal")
    assert make(reason_code="other_removal", reason="Donated to lab").reason == "Donated to lab"


def test_reason_code_only_on_manual_adjustment():
    with pytest.raises(ValidationError):
        make(event_type="death", reason_code="culled")


def test_unknown_reason_code_rejected():
    with pytest.raises(ValidationError):
        make(reason_code="vanished")


# --- Through the service, against the local test database --------------------

from app.models.census_event import CensusEvent  # noqa: E402
from app.models.tank_assignment import TankAssignment  # noqa: E402
from app.services.census_service import CensusService  # noqa: E402
from app.utils.census_reconcile import find_drift  # noqa: E402
from tests.test_concurrency import env, _stock  # noqa: E402,F401


@pytest.mark.asyncio
@pytest.mark.parametrize("code,label", [
    ("removed_for_use", "Removed for use"),
    ("culled", "Culled"),
    ("adopted", "Adopted"),
])
async def test_removal_reduces_count_and_records_reason(env, code, label):
    ta = await _stock(env, env["tank_a"], env["project"], 20)

    res = await CensusService.create_census_event(
        make(tank_assignment_id=str(ta.id), reason_code=code, change=-5), env["manager"]
    )

    assert res["new_count"] == 15
    ev = await CensusEvent.find_one({"tank_assignment_id": str(ta.id), "reason_code": code})
    assert ev.event_type == "manual_adjustment"
    assert ev.change == -5
    assert ev.reason == label

    history = await CensusService.get_tank_assignment_history(str(ta.id), env["manager"])
    row = next(h for h in history if h.get("reason_code") == code)
    assert row["reason"] == label


@pytest.mark.asyncio
async def test_custom_reason_text_is_kept_over_the_label(env):
    ta = await _stock(env, env["tank_a"], env["project"], 10)
    await CensusService.create_census_event(
        make(tank_assignment_id=str(ta.id), reason_code="other_removal", reason="Donated to lab", change=-2),
        env["manager"],
    )
    ev = await CensusEvent.find_one({"tank_assignment_id": str(ta.id), "reason_code": "other_removal"})
    assert ev.reason == "Donated to lab"


@pytest.mark.asyncio
async def test_removal_cannot_take_count_below_zero(env):
    ta = await _stock(env, env["tank_a"], env["project"], 3)
    with pytest.raises(Exception):
        await CensusService.create_census_event(
            make(tank_assignment_id=str(ta.id), reason_code="culled", change=-4), env["manager"]
        )
    assert (await TankAssignment.get(ta.id)).current_count == 3


@pytest.mark.asyncio
async def test_ledger_still_reconciles_after_removals(env):
    ta = await _stock(env, env["tank_a"], env["project"], 30)
    for code, n in (("culled", -4), ("removed_for_use", -6), ("correction", 2)):
        await CensusService.create_census_event(
            make(tank_assignment_id=str(ta.id), reason_code=code, change=n), env["manager"]
        )
    assert (await TankAssignment.get(ta.id)).current_count == 22
    assert not [d for d in await find_drift() if d.assignment_id == str(ta.id)]
