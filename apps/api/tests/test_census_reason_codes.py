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
