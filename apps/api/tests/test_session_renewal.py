import time

import pytest

from app.core.security import create_access_token, decode_access_token
from app.models.user import StatusEnum
from tests.test_environment_census import client, make_user


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def token_for(user, **kwargs):
    return create_access_token(str(user.id), user.role.value, token_version=user.token_version, **kwargs)


@pytest.mark.asyncio
async def test_a_live_session_is_renewed_and_keeps_its_sign_in_time():
    user = await make_user()
    started = int(time.time()) - 3 * 3600
    async with client() as ac:
        res = await ac.post("/auth/refresh", headers=bearer(token_for(user, signed_in_at=started)))
    assert res.status_code == 200 and res.json()["renewed"] is True
    claims = decode_access_token(res.json()["access_token"])
    assert claims["orig"] == started and claims["rem"] is False
    assert claims["exp"] > time.time() + 11 * 3600


@pytest.mark.asyncio
async def test_renewal_never_goes_past_the_session_limit():
    user = await make_user()
    started = int(time.time()) - 7 * 86400 + 3600  # one hour of the limit left
    async with client() as ac:
        res = await ac.post("/auth/refresh", headers=bearer(token_for(user, signed_in_at=started)))
    assert decode_access_token(res.json()["access_token"])["exp"] <= started + 7 * 86400


@pytest.mark.asyncio
async def test_remembered_sessions_are_not_extended():
    user = await make_user()
    async with client() as ac:
        res = await ac.post("/auth/refresh", headers=bearer(token_for(user, remember_me=True)))
    assert res.status_code == 200 and res.json() == {"renewed": False}


@pytest.mark.asyncio
async def test_revoked_or_suspended_sessions_cannot_renew():
    revoked = await make_user()
    old = token_for(revoked)
    revoked.token_version += 1
    await revoked.save()
    suspended = await make_user()
    held = token_for(suspended)
    suspended.status = StatusEnum.suspended
    await suspended.save()
    async with client() as ac:
        assert (await ac.post("/auth/refresh", headers=bearer(old))).status_code == 401
        assert (await ac.post("/auth/refresh", headers=bearer(held))).status_code == 401
        assert (await ac.post("/auth/refresh", headers=bearer("not-a-token"))).status_code == 401
