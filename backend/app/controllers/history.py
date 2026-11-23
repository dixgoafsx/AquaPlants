import asyncio
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db, mongo_db
from app.models import ThresholdRule, UserCrop
from app.services.rbac import require_role
from app.services.security import role_name

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("")
async def get_history(
    crop_id: UUID | None = None,
    variable: str | None = Query(default=None, max_length=40),
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(default=500, ge=1, le=2000),
    db: AsyncSession = Depends(get_db),
    user=Depends(require_role("Administrador", "Supervisor")),
):
    if start and start.tzinfo is None or end and end.tzinfo is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Las fechas deben incluir zona horaria")
    if start and end and start > end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "La fecha inicial debe ser anterior a la fecha final")
    query = {}
    if await role_name(db, user) == "Supervisor":
        assigned_crops = select(UserCrop.crop_id).where(UserCrop.user_id == user.id)
        if crop_id:
            if not await db.scalar(select(UserCrop.crop_id).where(
                UserCrop.user_id == user.id, UserCrop.crop_id == crop_id
            )):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Cultivo no encontrado")
            query["id_cultivo"] = str(crop_id)
        else:
            query["id_cultivo"] = {"$in": [str(value) for value in (await db.scalars(assigned_crops)).all()]}
    elif crop_id:
        query["id_cultivo"] = str(crop_id)
    if variable:
        query["tipo_variable"] = variable
    time_filter = {}
    if start:
        time_filter["$gte"] = start
    if end:
        time_filter["$lte"] = end
    if time_filter:
        query["timestamp"] = time_filter
    def find_measurements():
        return list(
            mongo_db.mediciones_historicas.find(query, {"_id": 0})
            .sort("timestamp", -1)
            .limit(limit)
        )

    normal_range = None
    if crop_id and variable:
        rule = await db.scalar(select(ThresholdRule).where(
            ThresholdRule.crop_id == crop_id,
            ThresholdRule.variable == variable,
            ThresholdRule.active.is_(True),
        ))
        if rule:
            normal_range = {"minimum": rule.minimum, "maximum": rule.maximum}
    return {"measurements": await asyncio.to_thread(find_measurements), "normal_range": normal_range}
