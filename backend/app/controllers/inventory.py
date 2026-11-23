from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from uuid import UUID

from app.database import get_db
from app.models import Crop, Device, Installation, Sensor, ThresholdRule, Role, User, UserCrop, UserSession
from app.repositories.timeseries import write_audit
from app.schemas.api import (
    CropCreate, CropUpdate, DeviceCreate, SensorCreate, ThresholdCreate, ThresholdUpdate,
    InstallationCreate, UserActiveUpdate, UserCreate, UserCropAssignment, UserRoleUpdate, UserUpdate,
)
from app.services.rbac import require_permission, require_role
from app.services.security import role_name
from app.services.security import new_api_key, hash_secret

router = APIRouter(prefix="/api/inventory", tags=["inventory"])


def _crop_response(crop: Crop) -> dict:
    return {
        "id": str(crop.id),
        "name": crop.name,
        "species": crop.species,
        "installation_id": str(crop.installation_id),
        "production_phase": crop.production_phase,
        "available_quantity": crop.available_quantity,
        "quantity_unit": crop.quantity_unit,
        "health_status": crop.health_status,
        "estimated_availability": crop.estimated_availability,
        "active": crop.active,
    }


@router.get("/installations")
async def list_installations(db: AsyncSession = Depends(get_db), _=Depends(require_permission("manage_installations"))):
    rows = await db.scalars(select(Installation).where(Installation.active.is_(True)).order_by(Installation.name))
    return [{"id": str(row.id), "name": row.name, "location": row.location} for row in rows]


@router.post("/installations", status_code=201)
async def create_installation(data: InstallationCreate, db: AsyncSession = Depends(get_db), user=Depends(require_permission("manage_installations"))):
    installation = Installation(**data.model_dump())
    db.add(installation)
    await db.flush()
    await write_audit(
        str(user.id), "create", "installation", str(installation.id),
        after={"name": installation.name, "location": installation.location},
    )
    await db.commit()
    return {"id": str(installation.id), "name": installation.name}


@router.delete("/installations/{installation_id}", status_code=204)
async def deactivate_installation(
    installation_id: UUID,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_permission("manage_installations")),
):
    installation = await db.get(Installation, installation_id)
    if not installation or not installation.active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Instalación no encontrada")
    crops = await db.scalars(select(Crop).where(
        Crop.installation_id == installation.id,
        Crop.active.is_(True),
    ))
    for crop in crops:
        crop.active = False
        await write_audit(
            str(user.id), "deactivate", "crop", str(crop.id),
            before={"active": True}, after={"active": False, "reason": "installation_deactivated"},
        )
    devices = await db.scalars(select(Device).where(
        Device.installation_id == installation.id,
        Device.active.is_(True),
    ))
    for device in devices:
        before = {"active": device.active, "status": device.status}
        device.active = False
        device.status = "inactive"
        await write_audit(
            str(user.id), "deactivate", "device", str(device.id),
            before=before, after={"active": False, "status": "inactive", "reason": "installation_deactivated"},
        )
    installation.active = False
    await write_audit(
        str(user.id), "deactivate", "installation", str(installation.id),
        before={"active": True}, after={"active": False},
    )
    await db.commit()


@router.get("/crops")
async def list_crops(db: AsyncSession = Depends(get_db), user=Depends(require_role("Administrador", "Supervisor"))):
    query = select(Crop).where(Crop.active.is_(True)).order_by(Crop.name)
    if await role_name(db, user) == "Supervisor":
        query = query.where(Crop.id.in_(select(UserCrop.crop_id).where(UserCrop.user_id == user.id)))
    rows = await db.scalars(query)
    return [_crop_response(row) for row in rows]


@router.post("/crops", status_code=201)
async def create_crop(data: CropCreate, db: AsyncSession = Depends(get_db), user=Depends(require_permission("manage_crops"))):
    installation = await db.get(Installation, data.installation_id)
    if not installation or not installation.active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Instalación no encontrada")
    role = await role_name(db, user)
    if role == "Supervisor":
        assigned_installations = select(Crop.installation_id).join(UserCrop).where(
            UserCrop.user_id == user.id,
        )
        if not await db.scalar(select(Installation.id).where(
            Installation.id == data.installation_id,
            Installation.id.in_(assigned_installations),
        )):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Instalación no encontrada")
    crop = Crop(**data.model_dump())
    db.add(crop)
    await db.flush()
    if role == "Supervisor":
        db.add(UserCrop(user_id=user.id, crop_id=crop.id))
    await write_audit(
        str(user.id), "create", "crop", str(crop.id),
        after=_crop_response(crop),
    )
    await db.commit()
    return _crop_response(crop)


@router.delete("/crops/{crop_id}", status_code=204)
async def deactivate_crop(crop_id: UUID, db: AsyncSession = Depends(get_db), user=Depends(require_permission("manage_crops"))):
    crop = await db.get(Crop, crop_id)
    if not crop or not crop.active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cultivo no encontrado")
    role = await role_name(db, user)
    if role == "Supervisor" and not await db.scalar(select(UserCrop.crop_id).where(
        UserCrop.user_id == user.id,
        UserCrop.crop_id == crop.id,
    )):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cultivo no encontrado")
    crop.active = False
    await write_audit(
        str(user.id), "deactivate", "crop", str(crop.id),
        before={"active": True}, after={"active": False},
    )
    await db.commit()


@router.put("/crops/{crop_id}")
async def update_crop(
    crop_id: UUID,
    data: CropUpdate,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_permission("manage_crops")),
):
    crop = await db.get(Crop, crop_id)
    if crop is None or not crop.active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cultivo no encontrado")
    role = await role_name(db, user)
    if role == "Supervisor" and not await db.scalar(select(UserCrop.crop_id).where(
        UserCrop.user_id == user.id,
        UserCrop.crop_id == crop.id,
    )):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cultivo no encontrado")
    before = _crop_response(crop)
    for field, value in data.model_dump().items():
        setattr(crop, field, value)
    await write_audit(
        str(user.id), "update", "crop", str(crop.id),
        before=before, after=_crop_response(crop),
    )
    await db.commit()
    return _crop_response(crop)


@router.get("/devices")
async def list_devices(db: AsyncSession = Depends(get_db), _=Depends(require_permission("manage_devices"))):
    rows = await db.scalars(select(Device).order_by(Device.name))
    return [{
        "id": str(row.id), "name": row.name, "installation_id": str(row.installation_id),
        "active": row.active, "status": row.status, "last_seen_at": row.last_seen_at,
    } for row in rows]


@router.post("/devices", status_code=201)
async def create_device(data: DeviceCreate, db: AsyncSession = Depends(get_db), user=Depends(require_permission("manage_devices"))):
    installation = await db.get(Installation, data.installation_id)
    if not installation or not installation.active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Instalación no encontrada")
    api_key = new_api_key()
    device = Device(**data.model_dump(), api_key_hash=hash_secret(api_key))
    db.add(device)
    await db.flush()
    await write_audit(
        str(user.id), "create", "device", str(device.id),
        after={"name": device.name, "installation_id": str(device.installation_id), "active": device.active},
    )
    await db.commit()
    return {"id": str(device.id), "name": device.name, "api_key": api_key}


@router.delete("/devices/{device_id}", status_code=204)
async def deactivate_device(device_id: UUID, db: AsyncSession = Depends(get_db), user=Depends(require_permission("manage_devices"))):
    device = await db.get(Device, device_id)
    if not device or not device.active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dispositivo no encontrado")
    before = {"name": device.name, "active": device.active, "status": device.status}
    device.active = False
    device.status = "inactive"
    await write_audit(
        str(user.id), "deactivate", "device", str(device.id),
        before=before, after={"name": device.name, "active": device.active, "status": device.status},
    )
    await db.commit()


@router.post("/sensors", status_code=201)
async def create_sensor(data: SensorCreate, db: AsyncSession = Depends(get_db), user=Depends(require_permission("manage_devices"))):
    device = await db.get(Device, data.device_id)
    crop = await db.get(Crop, data.crop_id)
    installation = await db.get(Installation, crop.installation_id) if crop else None
    if (not device or not device.active or not crop or not crop.active
            or not installation or not installation.active
            or device.installation_id != crop.installation_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Sensor, dispositivo y cultivo deben pertenecer a la misma instalación")
    sensor = Sensor(**data.model_dump())
    db.add(sensor)
    await db.flush()
    await write_audit(
        str(user.id), "create", "sensor", str(sensor.id),
        after={"device_id": str(sensor.device_id), "crop_id": str(sensor.crop_id),
               "variable": sensor.variable, "unit": sensor.unit},
    )
    await db.commit()
    return {"id": str(sensor.id)}


@router.get("/users")
async def list_users(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission("manage_users")),
):
    rows = await db.execute(
        select(User, Role.name)
        .join(Role, Role.id == User.role_id)
        .order_by(User.created_at.desc())
    )
    return [
        {
            "id": str(user.id),
            "name": user.name,
            "email": user.email,
            "role": role_name,
            "active": user.active,
        }
        for user, role_name in rows
    ]


@router.post("/users", status_code=201)
async def create_user(data: UserCreate, db: AsyncSession = Depends(get_db), user=Depends(require_permission("manage_users"))):
    role = await db.scalar(select(Role).where(Role.name == data.role))
    if role is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Rol no válido")
    if await db.scalar(select(User.id).where(User.email == data.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "El correo ya está registrado")
    from app.services.security import hash_password
    created = User(
        name=data.name.strip(),
        email=data.email.lower(),
        password_hash=hash_password(data.password),
        role_id=role.id,
    )
    db.add(created)
    await db.flush()
    await write_audit(
        str(user.id), "create", "user", str(created.id),
        after={"name": created.name, "email": created.email, "role": role.name},
    )
    await db.commit()
    return {"id": str(created.id), "name": created.name, "email": created.email, "role": role.name}


@router.put("/users/{user_id}")
async def update_user(
    user_id: UUID,
    data: UserUpdate,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_permission("manage_users")),
):
    target = await db.get(User, user_id)
    role = await db.scalar(select(Role).where(Role.name == data.role))
    if target is None or role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario o rol no encontrado")
    email = data.email.lower()
    if await db.scalar(select(User.id).where(User.email == email, User.id != target.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "El correo ya está registrado")
    previous_role = await db.scalar(select(Role.name).where(Role.id == target.role_id))
    if previous_role == "Administrador" and data.role != "Administrador":
        active_admins = await db.scalar(
            select(func.count(User.id))
            .join(Role, Role.id == User.role_id)
            .where(User.active.is_(True), Role.name == "Administrador")
        )
        if (active_admins or 0) <= 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "Debe quedar al menos un administrador activo")
    before = {"name": target.name, "email": target.email, "role": previous_role}
    target.name = data.name.strip()
    target.email = email
    target.role_id = role.id
    if data.password:
        from app.services.security import hash_password
        target.password_hash = hash_password(data.password)
    if data.password or previous_role != role.name:
        sessions = await db.scalars(select(UserSession).where(
            UserSession.user_id == target.id,
            UserSession.revoked_at.is_(None),
        ))
        for session in sessions:
            session.revoked_at = func.now()
    await write_audit(
        str(user.id), "update", "user", str(target.id),
        before=before,
        after={"name": target.name, "email": target.email, "role": role.name},
    )
    await db.commit()
    return {"id": str(target.id), "name": target.name, "email": target.email, "role": role.name, "active": target.active}


@router.patch("/users/{user_id}/role")
async def change_user_role(
    user_id: UUID,
    data: UserRoleUpdate,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_permission("manage_users")),
):
    target = await db.get(User, user_id)
    role = await db.scalar(select(Role).where(Role.name == data.role))
    if target is None or not target.active or role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario o rol no encontrado")
    previous_role = await db.scalar(select(Role.name).where(Role.id == target.role_id))
    if previous_role == "Administrador" and data.role != "Administrador":
        active_admins = await db.scalar(
            select(func.count(User.id))
            .join(Role, Role.id == User.role_id)
            .where(User.active.is_(True), Role.name == "Administrador")
        )
        if (active_admins or 0) <= 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "Debe quedar al menos un administrador activo")
    target.role_id = role.id
    await write_audit(
        str(user.id), "change_role", "user", str(target.id),
        before={"role": previous_role}, after={"role": role.name},
    )
    if previous_role != role.name:
        sessions = await db.scalars(select(UserSession).where(
            UserSession.user_id == target.id,
            UserSession.revoked_at.is_(None),
        ))
        for session in sessions:
            session.revoked_at = func.now()
    await db.commit()
    return {"id": str(target.id), "role": role.name}


@router.delete("/users/{user_id}", status_code=204)
async def deactivate_user(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_permission("manage_users")),
):
    target = await db.get(User, user_id)
    if target is None or not target.active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado")
    if target.id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No puedes desactivar tu propia cuenta")
    target_role = await db.scalar(select(Role.name).where(Role.id == target.role_id))
    if target_role == "Administrador":
        active_admins = await db.scalar(
            select(func.count(User.id))
            .join(Role, Role.id == User.role_id)
            .where(User.active.is_(True), Role.name == "Administrador")
        )
        if (active_admins or 0) <= 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "Debe quedar al menos un administrador activo")
    target.active = False
    await write_audit(
        str(user.id), "deactivate", "user", str(target.id),
        before={"active": True}, after={"active": False},
    )
    sessions = await db.scalars(select(UserSession).where(
        UserSession.user_id == target.id,
        UserSession.revoked_at.is_(None),
    ))
    for session in sessions:
        session.revoked_at = func.now()
    await db.commit()


@router.patch("/users/{user_id}/active")
async def set_user_active(
    user_id: UUID,
    data: UserActiveUpdate,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_permission("manage_users")),
):
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado")
    if target.id == user.id and not data.active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No puedes desactivar tu propia cuenta")
    if target.active == data.active:
        return {"id": str(target.id), "active": target.active}
    target_role = await db.scalar(select(Role.name).where(Role.id == target.role_id))
    if target_role == "Administrador" and not data.active:
        active_admins = await db.scalar(
            select(func.count(User.id))
            .join(Role, Role.id == User.role_id)
            .where(User.active.is_(True), Role.name == "Administrador")
        )
        if (active_admins or 0) <= 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "Debe quedar al menos un administrador activo")
    target.active = data.active
    if not data.active:
        sessions = await db.scalars(select(UserSession).where(
            UserSession.user_id == target.id,
            UserSession.revoked_at.is_(None),
        ))
        for session in sessions:
            session.revoked_at = func.now()
    await write_audit(
        str(user.id), "activate" if data.active else "deactivate", "user", str(target.id),
        before={"active": not data.active}, after={"active": data.active},
    )
    await db.commit()
    return {"id": str(target.id), "active": target.active}


@router.post("/user-crops", status_code=201)
async def assign_user_to_crop(data: UserCropAssignment, db: AsyncSession = Depends(get_db), user=Depends(require_permission("manage_users"))):
    target_user = await db.get(User, data.user_id)
    target_crop = await db.get(Crop, data.crop_id)
    if not target_user or not target_user.active or not target_crop or not target_crop.active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario o cultivo no encontrado")
    exists = await db.get(UserCrop, (data.user_id, data.crop_id))
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, "La asignación ya existe")
    db.add(UserCrop(user_id=data.user_id, crop_id=data.crop_id))
    await write_audit(str(user.id), "assign", "user_crop", f"{data.user_id}:{data.crop_id}")
    await db.commit()
    return {"assigned": True}


@router.post("/thresholds", status_code=201)
async def create_threshold(data: ThresholdCreate, db: AsyncSession = Depends(get_db), user=Depends(require_permission("manage_thresholds"))):
    if not await db.get(Crop, data.crop_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cultivo no encontrado")
    exists = await db.scalar(select(ThresholdRule.id).where(
        ThresholdRule.crop_id == data.crop_id,
        ThresholdRule.variable == data.variable,
        ThresholdRule.active.is_(True),
    ))
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe una regla para esa variable y cultivo")
    rule = ThresholdRule(**data.model_dump())
    db.add(rule)
    await db.flush()
    await write_audit(
        str(user.id), "create", "threshold", str(rule.id),
        after={"crop_id": str(rule.crop_id), "variable": rule.variable,
               "minimum": rule.minimum, "maximum": rule.maximum, "active": rule.active},
    )
    await db.commit()
    return {"id": str(rule.id)}


@router.put("/thresholds/{threshold_id}")
async def update_threshold(
    threshold_id: UUID,
    data: ThresholdUpdate,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_permission("manage_thresholds")),
):
    rule = await db.get(ThresholdRule, threshold_id)
    if rule is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Regla de umbral no encontrada")
    if data.active and await db.scalar(select(ThresholdRule.id).where(
        ThresholdRule.crop_id == rule.crop_id,
        ThresholdRule.variable == rule.variable,
        ThresholdRule.active.is_(True),
        ThresholdRule.id != rule.id,
    )):
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe una regla activa para esa variable y cultivo")
    before = {"minimum": rule.minimum, "maximum": rule.maximum, "active": rule.active}
    rule.minimum = data.minimum
    rule.maximum = data.maximum
    rule.active = data.active
    await write_audit(
        str(user.id), "update", "threshold", str(rule.id),
        before=before, after={"minimum": rule.minimum, "maximum": rule.maximum, "active": rule.active},
    )
    await db.commit()
    return {"id": str(rule.id), "minimum": rule.minimum, "maximum": rule.maximum, "active": rule.active}
