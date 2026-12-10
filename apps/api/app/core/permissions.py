from fastapi import Depends, HTTPException, status, Cookie, Request
from .security import decode_access_token
from ..models.user import User, RoleEnum, StatusEnum

async def get_authenticated_user(
    request: Request,
    access_token: str | None = Cookie(default=None)
) -> User:
    token = None
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header.split(" ", 1)[1]

    if not token:
        token = access_token

    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")

    try:
        payload = decode_access_token(token)
    except Exception:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    user = await User.get(payload["sub"])
    if not user or user.status != StatusEnum.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not active")
    # Tokens issued before this field existed carry no "ver" and count as 0.
    if payload.get("ver", 0) != user.token_version:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Your session has ended. Please sign in again.",
        )
    return user

async def get_current_user(user: User = Depends(get_authenticated_user)) -> User:
    """The signed-in user, refused while a temporary password is still in place.

    Use get_authenticated_user only for what such a user must still be able to
    do: read their own profile, change the password, and sign out.
    """
    if user.must_change_password:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "You must change your temporary password before continuing.",
        )
    return user

def require_roles(*roles: RoleEnum):
    async def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role")
        return user
    return checker

require_super_admin = require_roles(RoleEnum.super_admin)
require_chair_or_admin = require_roles(RoleEnum.chair, RoleEnum.admin, RoleEnum.super_admin)
require_manager_plus = require_roles(RoleEnum.manager, RoleEnum.chair, RoleEnum.admin, RoleEnum.super_admin)
require_any_active = get_current_user
