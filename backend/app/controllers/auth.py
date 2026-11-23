import hashlib
import asyncio
import logging
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import PasswordRecovery, Role, User, UserSession
from app.schemas.api import ForgotPasswordRequest, LoginRequest, ResetPasswordRequest
from app.services.rbac import bearer, current_user
from app.services.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    hash_password,
    revoke_access_token,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])
logger = logging.getLogger(__name__)


@router.get("/me")
async def me(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    role = await db.scalar(select(Role.name).where(Role.id == user.role_id))
    return {"id": str(user.id), "email": user.email, "role": role}


@router.post("/logout", status_code=204)
async def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    _user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Autenticación requerida")
    await revoke_access_token(db, credentials.credentials)


def _send_recovery_email(email: str, recovery_url: str) -> None:
    message = EmailMessage()
    message["Subject"] = "Recuperación de AquaPlants"
    message["From"] = settings.smtp_from
    message["To"] = email
    message.set_content(f"Abre este enlace para recuperar la contraseña. Expira en 30 minutos:\n{recovery_url}")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)


@router.post("/login")
async def login(data: LoginRequest, db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(User.email == data.email.lower()).with_for_update())
    now = datetime.now(timezone.utc)
    if user is None:
        verify_password(data.password, DUMMY_PASSWORD_HASH)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Credenciales inválidas")
    if user.locked_until and user.locked_until > now:
        raise HTTPException(status.HTTP_423_LOCKED, "Cuenta bloqueada temporalmente")
    if not verify_password(data.password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= 5:
            user.locked_until = now + timedelta(minutes=15)
            user.failed_login_attempts = 0
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Credenciales inválidas")
    if not user.active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Usuario inactivo")
    user.failed_login_attempts = 0
    user.locked_until = None
    token = await create_access_token(db, user)
    await db.commit()
    role = await db.scalar(select(Role.name).where(Role.id == user.role_id))
    return {"access_token": token, "token_type": "bearer", "role": role}


@router.post("/forgot-password", status_code=202)
async def forgot_password(data: ForgotPasswordRequest, db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(User.email == data.email.lower(), User.active.is_(True)))
    if user:
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        db.add(PasswordRecovery(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
        ))
        await db.commit()
        if settings.smtp_host and settings.smtp_from:
            origin = settings.cors_origins[0].rstrip("/")
            recovery_url = f"{origin}/prototipo_AquaPlants.html#reset={token}"
            await asyncio.to_thread(_send_recovery_email, user.email, recovery_url)
        else:
            logger.warning("Password recovery email is not configured")
    return {"message": "Si la cuenta existe, recibirás instrucciones de recuperación."}


@router.post("/reset-password")
async def reset_password(data: ResetPasswordRequest, db: AsyncSession = Depends(get_db)):
    token_hash = hashlib.sha256(data.token.encode()).hexdigest()
    recovery = await db.scalar(select(PasswordRecovery).where(
        PasswordRecovery.token_hash == token_hash,
        PasswordRecovery.used_at.is_(None),
        PasswordRecovery.expires_at > datetime.now(timezone.utc),
    ))
    if recovery is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Token inválido o expirado")
    user = await db.get(User, recovery.user_id)
    if user is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Token inválido o expirado")
    user.password_hash = hash_password(data.new_password)
    recovery.used_at = datetime.now(timezone.utc)
    other_recoveries = await db.scalars(select(PasswordRecovery).where(
        PasswordRecovery.user_id == user.id,
        PasswordRecovery.used_at.is_(None),
    ))
    for other_recovery in other_recoveries:
        other_recovery.used_at = datetime.now(timezone.utc)
    sessions = await db.scalars(select(UserSession).where(
        UserSession.user_id == user.id,
        UserSession.revoked_at.is_(None),
    ))
    for session in sessions:
        session.revoked_at = datetime.now(timezone.utc)
    await db.commit()
    return {"message": "Contraseña actualizada"}
