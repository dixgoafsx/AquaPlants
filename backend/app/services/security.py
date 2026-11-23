import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Role, User, UserSession

password_hash = PasswordHash.recommended()
DUMMY_PASSWORD_HASH = password_hash.hash(secrets.token_urlsafe(32))


def hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def new_api_key() -> str:
    return secrets.token_urlsafe(32)


def hash_password(value: str) -> str:
    return password_hash.hash(value)


def verify_password(value: str, hashed: str) -> bool:
    return password_hash.verify(value, hashed)


async def create_access_token(db: AsyncSession, user: User) -> str:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=settings.jwt_expire_minutes)
    jti = secrets.token_urlsafe(24)
    db.add(UserSession(user_id=user.id, token_jti=jti, expires_at=expires))
    await db.flush()
    return jwt.encode(
        {"sub": str(user.id), "jti": jti, "iat": now, "exp": expires},
        settings.jwt_secret,
        algorithm="HS256",
    )


async def authenticate_token(db: AsyncSession, token: str) -> User | None:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        user_id = UUID(payload["sub"])
        jti = payload["jti"]
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
    session = await db.scalar(select(UserSession).where(
        UserSession.token_jti == jti,
        UserSession.revoked_at.is_(None),
        UserSession.expires_at > datetime.now(timezone.utc),
    ))
    if session is None:
        return None
    user = await db.get(User, user_id)
    return user if user and user.active else None


async def revoke_access_token(db: AsyncSession, token: str) -> None:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        jti = payload["jti"]
    except (jwt.PyJWTError, KeyError):
        return
    session = await db.scalar(select(UserSession).where(
        UserSession.token_jti == jti,
        UserSession.revoked_at.is_(None),
    ))
    if session:
        session.revoked_at = datetime.now(timezone.utc)
        await db.commit()


async def role_name(db: AsyncSession, user: User) -> str | None:
    return await db.scalar(select(Role.name).where(Role.id == user.role_id))
