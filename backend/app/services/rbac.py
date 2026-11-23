from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Permission, RolePermission, User
from app.services.security import authenticate_token, role_name

bearer = HTTPBearer(auto_error=False)
ROLE_NAMES = frozenset({"Administrador", "Supervisor", "Cliente"})


async def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Autenticación requerida")
    user = await authenticate_token(db, credentials.credentials)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token inválido o expirado")
    return user


def require_role(*allowed_roles: str):
    if not allowed_roles or not set(allowed_roles).issubset(ROLE_NAMES):
        raise ValueError("Se requiere al menos un rol válido")

    async def dependency(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)) -> User:
        name = await role_name(db, user)
        if name not in allowed_roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Permisos insuficientes")
        return user
    return dependency


def require_permission(permission: str):
    async def dependency(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)) -> User:
        granted = await db.scalar(
            select(RolePermission.permission_id)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .where(
                RolePermission.role_id == user.role_id,
                Permission.name == permission,
            )
        )
        if granted is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Permisos insuficientes")
        return user
    return dependency
