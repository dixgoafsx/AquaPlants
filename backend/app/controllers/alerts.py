from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Alert, UserCrop
from app.repositories.timeseries import write_audit
from app.services.security import role_name
from app.services.rbac import require_permission, require_role

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("")
async def list_alerts(db: AsyncSession = Depends(get_db), user=Depends(require_role("Administrador", "Supervisor"))):
    query = select(Alert).where(Alert.status == "pending")
    if await role_name(db, user) == "Supervisor":
        query = query.where(Alert.crop_id.in_(select(UserCrop.crop_id).where(UserCrop.user_id == user.id)))
    severity_order = case({"critical": 0, "warning": 1, "info": 2}, value=Alert.severity, else_=3)
    rows = await db.scalars(query.order_by(severity_order, Alert.created_at.desc()))
    return [
        {"id": str(a.id), "crop_id": str(a.crop_id), "sensor_id": str(a.sensor_id),
         "variable": a.variable, "value": a.value, "severity": a.severity, "created_at": a.created_at}
        for a in rows
    ]


@router.post("/{alert_id}/acknowledge")
async def acknowledge(
    alert_id: UUID,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_permission("manage_alerts")),
):
    alert = await db.scalar(select(Alert).where(Alert.id == alert_id).with_for_update())
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alerta no encontrada")
    if await role_name(db, user) == "Supervisor" and not await db.scalar(select(UserCrop.crop_id).where(
        UserCrop.user_id == user.id, UserCrop.crop_id == alert.crop_id
    )):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alerta no encontrada")
    if alert.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "La alerta ya fue atendida")
    previous_status = alert.status
    alert.status = "acknowledged"
    alert.acknowledged_at = datetime.now(timezone.utc)
    alert.acknowledged_by = user.id
    await write_audit(
        str(user.id),
        "acknowledge",
        "alert",
        str(alert.id),
        before={"status": previous_status},
        after={"status": alert.status},
    )
    await db.commit()
    return {"id": str(alert.id), "status": alert.status}
