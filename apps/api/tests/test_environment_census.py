import random
import string
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient, ASGITransport

from app.core.security import hash_password
from app.db import init_db
from app.main import app
from app.models.audit_log import AuditLog
from app.models.environment_census import EnvironmentCensus
from app.models.facility import Facility, Room, Tank
from app.models.user import User, RoleEnum, StatusEnum
from app.repositories.audit_repository import AuditRepository

PASSWORD = "EnvPass123!"
ALL_ROLES = [RoleEnum.super_admin, RoleEnum.chair, RoleEnum.admin, RoleEnum.manager, RoleEnum.staff]


def client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def make_user(role=RoleEnum.staff, status=StatusEnum.active):
    user = User(
        email=f"env_{uuid.uuid4().hex[:10]}@uwindsor.ca",
        password_hash=hash_password(PASSWORD),
        first_name="Env",
        last_name="Tester",
        requested_role=role or RoleEnum.staff,
        role=role,
        status=status,
    )
    await user.insert()
    return user


async def headers_for(ac, user):
    res = await ac.post("/auth/login", json={"email": user.email, "password": PASSWORD})
    assert res.status_code == 200, res.text
    ac.cookies.clear()
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def only_room(monkeypatch=None):
    """The database already holds the facility's one room; make sure there is exactly one."""
    await init_db()
    return await Room.find_one({"deleted": False, "active": True})


def reading(**over):
    body = {"temperature_c": 22.5, "humidity_pct": 55, "initials": "ab", "comments": "  morning round "}
    body.update(over)
    return body


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ALL_ROLES)
async def test_every_role_can_record_and_read(role):
    room = await only_room()
    user = await make_user(role)
    async with client() as ac:
        h = await headers_for(ac, user)
        res = await ac.post("/environment-census", json=reading(room_id=str(room.id)), headers=h)
        assert res.status_code == 201, res.text
        entry = res.json()["entry"]
        assert entry["initials"] == "AB" and entry["comments"] == "morning round"
        assert entry["temperature_c"] == 22.5 and entry["humidity_pct"] == 55
        assert entry["created_by"] == str(user.id)
        listing = await ac.get("/environment-census", headers=h)
        assert listing.status_code == 200
        assert entry["id"] in [i["id"] for i in listing.json()["items"]]


@pytest.mark.asyncio
async def test_unapproved_and_signed_out_users_are_refused():
    await only_room()
    pending = await make_user(None, StatusEnum.pending)
    async with client() as ac:
        assert (await ac.post("/environment-census", json=reading())).status_code in (401, 403)
        assert (await ac.get("/environment-census")).status_code in (401, 403)
        res = await ac.post("/auth/login", json={"email": pending.email, "password": PASSWORD})
        ac.cookies.clear()
        if res.status_code == 200:  # pending accounts must not get a working session
            h = {"Authorization": f"Bearer {res.json()['access_token']}"}
            assert (await ac.post("/environment-census", json=reading(), headers=h)).status_code in (401, 403)


@pytest.mark.asyncio
async def test_room_is_filled_in_when_there_is_only_one():
    room = await only_room()
    user = await make_user()
    # Other tests leave rooms behind. Set them aside for this test, then put them back.
    others = await Room.find({"deleted": False, "active": True, "_id": {"$ne": room.id}}).to_list()
    for other in others:
        other.active = False
        await other.save()
    try:
        async with client() as ac:
            h = await headers_for(ac, user)
            res = await ac.post("/environment-census", json=reading(), headers=h)
        assert res.status_code == 201, res.text
        assert res.json()["entry"]["room_id"] == str(room.id)
    finally:
        for other in others:
            other.active = True
            await other.save()


@pytest.mark.asyncio
async def test_no_room_set_up_is_reported_clearly():
    await only_room()
    user = await make_user()
    active = await Room.find({"deleted": False, "active": True}).to_list()
    for r in active:
        r.active = False
        await r.save()
    try:
        async with client() as ac:
            h = await headers_for(ac, user)
            res = await ac.post("/environment-census", json=reading(), headers=h)
        assert res.status_code == 409 and "room" in res.json()["detail"].lower()
    finally:
        for r in active:
            r.active = True
            await r.save()


@pytest.mark.asyncio
async def test_must_choose_a_room_when_there_are_several():
    await only_room()
    fac = Facility(name=f"Env Fac {uuid.uuid4().hex[:6]}", active=True)
    await fac.insert()
    extra = Room(facility_id=str(fac.id), room_number=f"E{uuid.uuid4().hex[:4]}", active=True)
    await extra.insert()
    user = await make_user()
    try:
        async with client() as ac:
            h = await headers_for(ac, user)
            assert (await ac.post("/environment-census", json=reading(), headers=h)).status_code == 400
            ok = await ac.post("/environment-census", json=reading(room_id=str(extra.id)), headers=h)
            assert ok.status_code == 201 and ok.json()["entry"]["room_id"] == str(extra.id)
            listing = await ac.get("/environment-census", params={"room_id": str(extra.id)}, headers=h)
            assert [i["room_id"] for i in listing.json()["items"]] == [str(extra.id)]
            assert listing.json()["items"][0]["room_number"] == extra.room_number
            assert (await ac.post("/environment-census", json=reading(room_id="not-an-id"), headers=h)).status_code == 404
    finally:
        extra.active = False
        await extra.save()


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [
    {"temperature_c": 61}, {"temperature_c": -11}, {"humidity_pct": 101}, {"humidity_pct": -1},
    {"temperature_c": "warm"}, {"humidity_pct": None}, {"initials": ""}, {"initials": "ABCDEFG"},
    {"initials": "A B"}, {"initials": "12"}, {"comments": "x" * 1001}, {"date": "tomorrow"},
])
async def test_bad_values_are_refused(bad):
    room = await only_room()
    user = await make_user()
    before = await EnvironmentCensus.find({"created_by": str(user.id)}).count()
    async with client() as ac:
        h = await headers_for(ac, user)
        res = await ac.post("/environment-census", json=reading(room_id=str(room.id), **bad), headers=h)
    assert res.status_code == 422, res.text
    assert await EnvironmentCensus.find({"created_by": str(user.id)}).count() == before


@pytest.mark.asyncio
async def test_missing_fields_are_refused():
    room = await only_room()
    user = await make_user()
    async with client() as ac:
        h = await headers_for(ac, user)
        for field in ("temperature_c", "humidity_pct", "initials"):
            body = reading(room_id=str(room.id))
            body.pop(field)
            assert (await ac.post("/environment-census", json=body, headers=h)).status_code == 422


@pytest.mark.asyncio
async def test_dates():
    room = await only_room()
    user = await make_user()
    today = datetime.now(timezone.utc).date()
    async with client() as ac:
        h = await headers_for(ac, user)
        post = lambda d: ac.post("/environment-census", json=reading(room_id=str(room.id), date=d.isoformat()), headers=h)
        assert (await post(today)).status_code == 201
        assert (await post(today - timedelta(days=31))).status_code == 201
        assert (await post(today - timedelta(days=32))).status_code == 400
        assert (await post(today + timedelta(days=2))).status_code == 400
        default = await ac.post("/environment-census", json=reading(room_id=str(room.id)), headers=h)
        assert default.json()["entry"]["date"] == today.isoformat()


@pytest.mark.asyncio
async def test_repeating_a_submission_does_not_record_it_twice():
    room = await only_room()
    user = await make_user()
    key = f"rid-{uuid.uuid4()}"
    async with client() as ac:
        h = await headers_for(ac, user)
        first = await ac.post("/environment-census", json=reading(room_id=str(room.id), request_id=key), headers=h)
        again = await ac.post("/environment-census", json=reading(room_id=str(room.id), request_id=key, temperature_c=30), headers=h)
    assert first.status_code == 201 and first.json()["duplicate"] is False
    assert again.json()["duplicate"] is True
    assert again.json()["entry"]["id"] == first.json()["entry"]["id"]
    assert await EnvironmentCensus.find({"request_id": key}).count() == 1
    assert (await EnvironmentCensus.find_one({"request_id": key})).temperature_c == 22.5


@pytest.mark.asyncio
async def test_readings_without_a_key_are_all_kept():
    room = await only_room()
    user = await make_user()
    async with client() as ac:
        h = await headers_for(ac, user)
        for _ in range(3):
            assert (await ac.post("/environment-census", json=reading(room_id=str(room.id)), headers=h)).status_code == 201
    assert await EnvironmentCensus.find({"created_by": str(user.id)}).count() == 3


@pytest.mark.asyncio
async def test_records_cannot_be_changed_or_removed_through_the_api():
    room = await only_room()
    user = await make_user(RoleEnum.super_admin)
    async with client() as ac:
        h = await headers_for(ac, user)
        entry = (await ac.post("/environment-census", json=reading(room_id=str(room.id)), headers=h)).json()["entry"]
        url = f"/environment-census/{entry['id']}"
        for method in ("put", "patch", "delete"):
            res = await ac.request(method.upper(), url, json=reading(), headers=h)
            assert res.status_code in (404, 405), (method, res.status_code)
    stored = await EnvironmentCensus.get(entry["id"])
    assert stored is not None and stored.temperature_c == 22.5


@pytest.mark.asyncio
async def test_listing_is_newest_first_filtered_and_paged():
    room = await only_room()
    user = await make_user()
    today = datetime.now(timezone.utc).date()
    mark = "".join(random.choices(string.ascii_uppercase, k=5))  # the test database keeps earlier runs' readings
    async with client() as ac:
        h = await headers_for(ac, user)
        for offset, temp in [(5, 20.0), (3, 21.0), (1, 22.0)]:
            await ac.post("/environment-census", json=reading(room_id=str(room.id), date=(today - timedelta(days=offset)).isoformat(), temperature_c=temp, initials=mark), headers=h)
        window = await ac.get("/environment-census", params={
            "date_from": (today - timedelta(days=4)).isoformat(), "date_to": (today - timedelta(days=1)).isoformat(), "room_id": str(room.id), "limit": 100}, headers=h)
        mine = [i for i in window.json()["items"] if i["initials"] == mark]
        assert [i["temperature_c"] for i in mine] == [22.0, 21.0]
        assert all(i["recorded_by"] for i in mine)
        paged = await ac.get("/environment-census", params={"limit": 1, "page": 2}, headers=h)
        assert paged.status_code == 200 and len(paged.json()["items"]) == 1
        assert (await ac.get("/environment-census", params={"limit": 101}, headers=h)).status_code == 422


@pytest.mark.asyncio
async def test_each_reading_is_written_to_the_audit_log():
    room = await only_room()
    user = await make_user()
    async with client() as ac:
        h = await headers_for(ac, user)
        entry = (await ac.post("/environment-census", json=reading(room_id=str(room.id)), headers=h)).json()["entry"]
    log = await AuditLog.find_one({"entity_type": "environment_census", "entity_id": entry["id"]})
    assert log and log.action == "create" and log.actor_id == str(user.id)
    name = await AuditRepository.get_entity_display_name("environment_census", entry["id"])
    bulk = await AuditRepository.get_entity_display_names_bulk([("environment_census", entry["id"])])
    assert name == bulk[("environment_census", entry["id"])] == f"Environment Census {entry['date']}"


@pytest.mark.asyncio
async def test_a_reading_changes_nothing_else():
    """Recording a reading adds one record and one audit entry. Rooms and tanks are untouched."""
    room = await only_room()
    user = await make_user()
    rooms_before = [r.model_dump(mode="json") for r in await Room.find_all().to_list()]
    tanks_before = [t.model_dump(mode="json") for t in await Tank.find_all().to_list()]
    users_before = (await User.get(user.id)).model_dump(mode="json")
    async with client() as ac:
        h = await headers_for(ac, user)
        users_before = (await User.get(user.id)).model_dump(mode="json")  # login records no change, but be exact
        await ac.post("/environment-census", json=reading(room_id=str(room.id)), headers=h)
    assert [r.model_dump(mode="json") for r in await Room.find_all().to_list()] == rooms_before
    assert [t.model_dump(mode="json") for t in await Tank.find_all().to_list()] == tanks_before
    assert (await User.get(user.id)).model_dump(mode="json") == users_before


# ---------------------------------------------------------------- summary, export, backup

import csv as csv_module
import io
import json
import zipfile


async def isolated_room():
    """A room of its own, so statistics are not mixed with readings left by other tests."""
    await init_db()
    fac = Facility(name=f"Env Stats {uuid.uuid4().hex[:6]}", active=True)
    await fac.insert()
    room = Room(facility_id=str(fac.id), room_number=f"S{uuid.uuid4().hex[:4]}", active=True)
    await room.insert()
    return room


async def record(ac, headers, room, day, temp, hum, initials="ZZ", comments=None):
    res = await ac.post("/environment-census", headers=headers, json=reading(
        room_id=str(room.id), date=day.isoformat(), temperature_c=temp, humidity_pct=hum, initials=initials, comments=comments))
    assert res.status_code == 201, res.text


@pytest.mark.asyncio
async def test_summary_statistics_series_and_missing_days():
    room = await isolated_room()
    manager = await make_user(RoleEnum.manager)
    today = datetime.now(timezone.utc).date()
    try:
        async with client() as ac:
            h = await headers_for(ac, manager)
            await record(ac, h, room, today - timedelta(days=4), 20.0, 40)
            await record(ac, h, room, today - timedelta(days=4), 22.0, 50)
            await record(ac, h, room, today - timedelta(days=2), 24.0, 60)
            await record(ac, h, room, today, 26.5, 70, initials="LT")
            res = await ac.get("/environment-census/summary", params={"room_id": str(room.id),
                               "date_from": (today - timedelta(days=4)).isoformat(), "date_to": today.isoformat()}, headers=h)
        assert res.status_code == 200, res.text
        s = res.json()
        assert s["total_readings"] == 4 and s["days_in_range"] == 5 and s["days_with_readings"] == 3
        assert s["temperature_c"] == {"min": 20.0, "max": 26.5, "average": 23.1, "latest": 26.5}
        assert s["humidity_pct"] == {"min": 40.0, "max": 70.0, "average": 55.0, "latest": 70.0}
        assert s["missing_days"] == [(today - timedelta(days=3)).isoformat(), (today - timedelta(days=1)).isoformat()]
        assert s["missing_days_total"] == 2
        first = s["series"][0]
        assert first["date"] == (today - timedelta(days=4)).isoformat() and first["readings"] == 2
        assert (first["temperature_min"], first["temperature_max"], first["temperature_average"]) == (20.0, 22.0, 21.0)
        assert s["latest"]["initials"] == "LT" and s["latest"]["temperature_c"] == 26.5 and s["latest"]["recorded_by"]
        assert s["readings_today"] == 1
    finally:
        room.active = False
        await room.save()


@pytest.mark.asyncio
async def test_summary_defaults_to_thirty_days_and_handles_no_readings():
    room = await isolated_room()
    manager = await make_user(RoleEnum.manager)
    try:
        async with client() as ac:
            h = await headers_for(ac, manager)
            res = await ac.get("/environment-census/summary", params={"room_id": str(room.id)}, headers=h)
        s = res.json()
        assert res.status_code == 200 and s["days_in_range"] == 30 and s["total_readings"] == 0
        assert s["temperature_c"]["average"] is None and s["series"] == [] and s["latest"] is None
        assert s["missing_days_total"] == 30 and len(s["missing_days"]) == 30
    finally:
        room.active = False
        await room.save()


@pytest.mark.asyncio
async def test_summary_and_export_are_for_managers_and_above():
    room = await isolated_room()
    try:
        async with client() as ac:
            for role, allowed in [(RoleEnum.staff, False), (RoleEnum.manager, True), (RoleEnum.admin, True),
                                  (RoleEnum.chair, True), (RoleEnum.super_admin, True)]:
                h = await headers_for(ac, await make_user(role))
                for path in ("/environment-census/summary", "/environment-census/export"):
                    res = await ac.get(path, params={"room_id": str(room.id)}, headers=h)
                    assert (res.status_code == 200) is allowed, (role, path, res.status_code)
            assert (await ac.get("/environment-census/summary")).status_code in (401, 403)
    finally:
        room.active = False
        await room.save()


@pytest.mark.asyncio
@pytest.mark.parametrize("params", [
    {"date_from": "2026-02-01", "date_to": "2026-01-01"},
    {"date_from": "2020-01-01", "date_to": "2026-01-01"},
])
async def test_bad_ranges_are_refused(params):
    manager = await make_user(RoleEnum.manager)
    async with client() as ac:
        h = await headers_for(ac, manager)
        for path in ("/environment-census/summary", "/environment-census/export"):
            assert (await ac.get(path, params=params, headers=h)).status_code == 400


@pytest.mark.asyncio
async def test_csv_export_contents_and_formula_safety():
    room = await isolated_room()
    manager = await make_user(RoleEnum.manager)
    today = datetime.now(timezone.utc).date()
    try:
        async with client() as ac:
            h = await headers_for(ac, manager)
            await record(ac, h, room, today, 21.5, 48, comments="=HYPERLINK(\"http://example.com\")")
            await record(ac, h, room, today - timedelta(days=1), 22.0, 50, comments="ok, with comma")
            res = await ac.get("/environment-census/export", params={"room_id": str(room.id)}, headers=h)
        assert res.status_code == 200 and res.headers["content-type"].startswith("text/csv")
        assert "attachment" in res.headers["content-disposition"] and ".csv" in res.headers["content-disposition"]
        rows = list(csv_module.reader(io.StringIO(res.content.decode("utf-8-sig"))))
        assert rows[0] == ["Date", "Room", "Temperature (°C)", "Humidity (%)", "Initials", "Comments", "Entered At (UTC)", "Entered By"]
        assert [r[0] for r in rows[1:]] == [(today - timedelta(days=1)).isoformat(), today.isoformat()]
        assert rows[1][1] == room.room_number and rows[1][5] == "ok, with comma" and rows[1][7] == "Env Tester"
        assert rows[2][5].startswith("'=")  # not a live formula
        assert await AuditLog.find_one({"action": "data_export", "actor_id": str(manager.id)})
    finally:
        room.active = False
        await room.save()


@pytest.mark.asyncio
async def test_full_data_export_includes_environment_census():
    room = await isolated_room()
    admin = await make_user(RoleEnum.super_admin)
    today = datetime.now(timezone.utc).date()
    try:
        async with client() as ac:
            h = await headers_for(ac, admin)
            await record(ac, h, room, today, 23.0, 52, initials="FB", comments="+evil")
            preview = await ac.get("/export/preview", headers=h)
            assert preview.json()["record_counts"]["environment_census"] >= 1
            as_json = await ac.get("/export/backup", params={"format": "json"}, headers=h)
            data = json.loads(as_json.content)
            ours = [r for r in data["environment_census"] if r["room_id"] == str(room.id)]
            assert len(ours) == 1 and ours[0]["temperature_c"] == 23.0 and ours[0]["humidity_pct"] == 52 and ours[0]["initials"] == "FB"
            as_zip = await ac.get("/export/backup", params={"format": "csv"}, headers=h)
        z = zipfile.ZipFile(io.BytesIO(as_zip.content))
        assert "environment_census.csv" in z.namelist()
        sheet = list(csv_module.reader(io.StringIO(z.read("environment_census.csv").decode("utf-8"))))
        assert sheet[0][:4] == ["Date", "Room", "Temperature (°C)", "Humidity (%)"]
        mine = [r for r in sheet[1:] if r[1].startswith(f"Room {room.room_number}")]
        assert mine and mine[0][2] == "23.0" and mine[0][4] == "FB" and mine[0][5] == "'+evil"
        assert "Environment Census" in z.read("manifest.csv").decode("utf-8")
    finally:
        room.active = False
        await room.save()
