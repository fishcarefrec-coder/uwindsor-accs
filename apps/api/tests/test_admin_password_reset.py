import uuid

import pytest
from httpx import AsyncClient, ASGITransport

from app.core.security import hash_password
from app.db import init_db
from app.main import app
from app.models.audit_log import AuditLog
from app.models.user import User, RoleEnum, StatusEnum

PASSWORD = "OldPass123!"
TEMP = "TempPass456!"


async def make_user(role, status=StatusEnum.active, requested=None):
    user = User(
        email=f"reset_{uuid.uuid4().hex[:10]}@uwindsor.ca",
        password_hash=hash_password(PASSWORD),
        first_name="Reset",
        last_name="Tester",
        requested_role=requested or role or RoleEnum.staff,
        role=role,
        status=status,
    )
    await user.insert()
    return user


async def sign_in(ac, user, password=PASSWORD):
    res = await ac.post("/auth/login", json={"email": user.email, "password": password})
    ac.cookies.clear()  # every request below authenticates with its header only
    return res


async def headers_for(ac, user, password=PASSWORD):
    res = await sign_in(ac, user, password)
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def reset(ac, actor_headers, target, password=TEMP):
    return await ac.post(
        f"/users/{target.id}/reset-password",
        json={"new_password": password},
        headers=actor_headers,
    )


ALL = [RoleEnum.super_admin, RoleEnum.chair, RoleEnum.admin, RoleEnum.manager, RoleEnum.staff]
LOWER = {RoleEnum.manager, RoleEnum.staff}


@pytest.mark.asyncio
@pytest.mark.parametrize("actor_role", ALL)
@pytest.mark.parametrize("target_role", ALL)
async def test_who_may_reset_whom(actor_role, target_role):
    await init_db()
    actor = await make_user(actor_role)
    target = await make_user(target_role)
    allowed = actor_role == RoleEnum.super_admin or (
        actor_role in (RoleEnum.chair, RoleEnum.admin) and target_role in LOWER
    )

    async with client() as ac:
        res = await reset(ac, await headers_for(ac, actor), target)

    assert res.status_code == (200 if allowed else 403), res.text
    after = await User.get(target.id)
    assert (after.password_hash != target.password_hash) is allowed
    assert after.must_change_password is allowed


@pytest.mark.asyncio
async def test_reset_then_forced_change_flow():
    await init_db()
    boss = await make_user(RoleEnum.super_admin)
    staff = await make_user(RoleEnum.staff)

    async with client() as ac:
        old_session = await headers_for(ac, staff)
        assert (await reset(ac, await headers_for(ac, boss), staff)).status_code == 200

        # Existing session is signed out and the old password no longer works
        assert (await ac.get("/auth/me", headers=old_session)).status_code == 401
        assert (await sign_in(ac, staff)).status_code == 401

        res = await sign_in(ac, staff, TEMP)
        assert res.status_code == 200
        assert res.json()["must_change_password"] is True
        temp_session = {"Authorization": f"Bearer {res.json()['access_token']}"}

        # Only profile, password change and sign-out are open until it is changed
        me = await ac.get("/auth/me", headers=temp_session)
        assert me.status_code == 200 and me.json()["must_change_password"] is True
        for path in ("/notifications", "/projects", "/dashboard/summary"):
            blocked = await ac.get(path, headers=temp_session)
            assert blocked.status_code == 403, path
            assert "temporary password" in blocked.json()["detail"]
        blocked = await ac.post("/auth/change-email", headers=temp_session, json={
            "new_email": f"x_{uuid.uuid4().hex[:8]}@uwindsor.ca", "current_password": TEMP,
        })
        assert blocked.status_code == 403

        # Keeping the temporary password is refused
        same = await ac.post("/auth/change-password", headers=temp_session, json={
            "old_password": TEMP, "new_password": TEMP, "confirm_password": TEMP,
        })
        assert same.status_code == 400

        ok = await ac.post("/auth/change-password", headers=temp_session, json={
            "old_password": TEMP, "new_password": "MyOwnPass789!", "confirm_password": "MyOwnPass789!",
        })
        assert ok.status_code == 200

        # The same session now has normal access
        assert (await ac.get("/notifications", headers=temp_session)).status_code == 200
        res = await sign_in(ac, staff, "MyOwnPass789!")
        assert res.status_code == 200 and res.json()["must_change_password"] is False

    after = await User.get(staff.id)
    assert (after.role, after.status, after.email) == (staff.role, staff.status, staff.email)

    log = await AuditLog.find_one({"action": "admin_password_reset", "entity_id": str(staff.id)})
    assert log is not None and log.actor_id == str(boss.id)
    recorded = str(log.before) + str(log.after)
    assert TEMP not in recorded and "argon2" not in recorded


@pytest.mark.asyncio
async def test_reset_guards():
    await init_db()
    boss = await make_user(RoleEnum.super_admin)
    admin = await make_user(RoleEnum.admin)
    pending_admin = await make_user(None, StatusEnum.pending, RoleEnum.admin)
    pending_staff = await make_user(None, StatusEnum.pending, RoleEnum.staff)
    suspended = await make_user(RoleEnum.staff, StatusEnum.suspended)

    async with client() as ac:
        boss_h = await headers_for(ac, boss)
        admin_h = await headers_for(ac, admin)

        assert (await reset(ac, boss_h, boss)).status_code == 400          # own account
        assert (await reset(ac, boss_h, suspended, "short")).status_code == 400
        assert (await reset(ac, admin_h, pending_admin)).status_code == 403
        assert (await reset(ac, admin_h, pending_staff)).status_code == 200

        # A reset must not reactivate a suspended account
        assert (await reset(ac, boss_h, suspended)).status_code == 200
        assert (await sign_in(ac, suspended, TEMP)).status_code == 403

        missing = await ac.post("/users/000000000000000000000000/reset-password",
                                json={"new_password": TEMP}, headers=boss_h)
        assert missing.status_code == 404
        anon = await ac.post(f"/users/{suspended.id}/reset-password", json={"new_password": TEMP})
        assert anon.status_code == 401

        # An admin who has been given a temporary password cannot reset others
        assert (await reset(ac, boss_h, admin)).status_code == 200
        locked_h = await headers_for(ac, admin, TEMP)
        assert (await reset(ac, locked_h, pending_staff)).status_code == 403


@pytest.mark.asyncio
async def test_token_issued_before_this_change_still_works():
    """Deploying must not sign everyone out: old tokens carry no version."""
    from datetime import datetime, timedelta, timezone
    from jose import jwt
    from app.config import settings

    await init_db()
    staff = await make_user(RoleEnum.staff)
    legacy = jwt.encode(
        {"sub": str(staff.id), "role": "staff",
         "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
        settings.SECRET_KEY, algorithm=settings.ALGORITHM,
    )
    async with client() as ac:
        res = await ac.get("/auth/me", headers={"Authorization": f"Bearer {legacy}"})
    assert res.status_code == 200
