import time

from fastapi import APIRouter, Depends, status, Request, Response
from ..core.limiter import limiter
from ..config import settings
from ..models.user import User
from ..schemas.auth import (
    SignupRequest, LoginRequest, TokenResponse, MeResponse,
    ChangePasswordRequest, ChangeEmailRequest, VerifyPasswordRequest,
    UpdateEmailNotificationsRequest
)
from ..services.auth_service import AuthService
from ..core.permissions import get_current_user, get_authenticated_user
from ..core.security import token_lifetime, create_access_token, decode_access_token

router = APIRouter(prefix="/auth", tags=["auth"])

@router.post("/signup", status_code=201)
async def signup(body: SignupRequest):
    user_id = await AuthService.signup(body)
    return {"message": "Signup received. Awaiting approval.", "id": user_id}

@router.post("/login", response_model=TokenResponse)
@limiter.limit(settings.RATE_LIMIT_LOGIN)
async def login(request: Request, response: Response, body: LoginRequest):
    token, role, user_status, must_change = await AuthService.login(body)
    response.set_cookie(
        key="access_token",
        value=token,
        httponly=True,
        samesite="lax",
        # Kept in step with the JWT's exp claim, so the cookie never outlives
        # the token it carries.
        max_age=int(token_lifetime(body.remember_me).total_seconds()),
    )
    return TokenResponse(
        access_token=token,
        role=role,
        status=user_status,
        must_change_password=must_change,
    )

@router.post("/refresh")
async def refresh(
    request: Request, response: Response, user: User = Depends(get_authenticated_user)
):
    """Swap a still-valid session token for a fresh one.

    Only unremembered sessions are renewed: a "keep me signed in" session keeps
    its fixed 30 days, and tokens issued before renewal existed are left alone.
    An expired, revoked or suspended session never gets here.
    """
    header = request.headers.get("Authorization", "")
    token = header.split(" ", 1)[1] if header.startswith("Bearer ") else request.cookies.get("access_token")
    claims = decode_access_token(token)
    signed_in_at = claims.get("orig")
    if claims.get("rem") is not False or signed_in_at is None:
        return {"renewed": False}
    if time.time() - signed_in_at >= settings.SESSION_MAX_DAYS * 86400:
        return {"renewed": False}
    fresh = create_access_token(
        str(user.id), user.role.value, False, user.token_version, signed_in_at=signed_in_at
    )
    response.set_cookie(
        key="access_token", value=fresh, httponly=True, samesite="lax",
        max_age=max(0, int(decode_access_token(fresh)["exp"] - time.time())),
    )
    return {"renewed": True, "access_token": fresh}

@router.post("/logout")
async def logout(response: Response, current: User = Depends(get_authenticated_user)):
    await AuthService.logout(current)
    response.delete_cookie("access_token")
    return {"message": "Logged out"}

@router.get("/me", response_model=MeResponse)
async def me(user: User = Depends(get_authenticated_user)):
    return await AuthService.get_me(user)

@router.patch("/email-notifications")
async def update_email_notifications(
    body: UpdateEmailNotificationsRequest,
    current: User = Depends(get_current_user),
):
    return await AuthService.update_email_notifications(current, body.email_notifications_enabled)

@router.post("/verify-password")
async def verify_password(body: VerifyPasswordRequest, current: User = Depends(get_authenticated_user)):
    return await AuthService.verify_password_current(current, body.password)

@router.post("/change-password")
async def change_password(body: ChangePasswordRequest, current: User = Depends(get_authenticated_user)):
    return await AuthService.change_password(current, body)

@router.post("/change-email")
async def change_email(body: ChangeEmailRequest, current: User = Depends(get_current_user)):
    return await AuthService.change_email(current, body)


