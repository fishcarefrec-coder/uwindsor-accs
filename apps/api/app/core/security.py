from passlib.context import CryptContext
from jose import jwt
from datetime import datetime, timedelta, timezone
from ..config import settings

pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)

def token_lifetime(remember_me: bool = False) -> timedelta:
    """How long a freshly issued token stays valid.

    Exposed separately so the login cookie's max_age can be kept in step with
    the JWT's own exp claim — a cookie that outlives the token would leave the
    browser sending credentials that the API has already stopped accepting.
    """
    if remember_me:
        return timedelta(days=settings.REMEMBER_ME_EXPIRE_DAYS)
    return timedelta(hours=settings.ACCESS_TOKEN_EXPIRE_HOURS)

def create_access_token(
    user_id: str, role: str, remember_me: bool = False, token_version: int = 0,
    signed_in_at: int | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    expire = now + token_lifetime(remember_me)
    # "rem" and "orig" (when the password was last typed) govern renewal.
    orig = signed_in_at if signed_in_at is not None else int(now.timestamp())
    if signed_in_at is not None:
        expire = min(expire, datetime.fromtimestamp(orig, timezone.utc) + timedelta(days=settings.SESSION_MAX_DAYS))
    payload = {"sub": user_id, "role": role, "exp": expire, "ver": token_version,
               "rem": remember_me, "orig": orig}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)

def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
