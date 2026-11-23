import asyncio
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db, mongo_db
from app.models import Alert, Crop, Device, Sensor, ThresholdRule, UserCrop
from app.services.heartbeat import offline_devices
from app.services.rbac import require_role
from app.services.security import role_name

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])
MONITORED_VARIABLES = (
    "caudal", "consumo_hidrico", "nutrientes", "fotoperiodo",
    "ph", "temperatura", "humedad",
)


def _latest_measurements(crop_ids: list[str]) -> dict[tuple[str, str], dict]:
    pipeline = [
        {"$match": {"id_cultivo": {"$in": crop_ids}}},
        {"$sort": {"timestamp": -1}},
        {"$group": {
            "_id": {"crop_id": "$id_cultivo", "variable": "$tipo_variable"},
            "measurement": {"$first": "$$ROOT"},
        }},
    ]
    documents = mongo_db.mediciones_historicas.aggregate(pipeline)
    return {
        (document["_id"]["crop_id"], document["_id"]["variable"]): document["measurement"]
        for document in documents
    }


def _averages_24h(crop_ids: list[str], since: datetime) -> list[dict]:
    pipeline = [
        {"$match": {"id_cultivo": {"$in": crop_ids}, "timestamp": {"$gte": since}}},
        {"$group": {
            "_id": "$tipo_variable",
            "average": {"$avg": "$valor"},
            "unit": {"$first": "$unidad"},
        }},
        {"$sort": {"_id": 1}},
    ]
    return list(mongo_db.mediciones_historicas.aggregate(pipeline))


@router.get("")
async def dashboard(db: AsyncSession = Depends(get_db), user=Depends(require_role("Administrador", "Supervisor"))):
    crop_scope = None
    if await role_name(db, user) != "Administrador":
        crop_scope = select(UserCrop.crop_id).where(UserCrop.user_id == user.id)
    alert_query = select(func.count()).select_from(Alert).where(Alert.status == "pending")
    crop_query = select(Crop).where(Crop.active.is_(True)).order_by(Crop.name)
    if crop_scope is not None:
        alert_query = alert_query.where(Alert.crop_id.in_(crop_scope))
        crop_query = crop_query.where(Crop.id.in_(crop_scope))
    active_alerts = await db.scalar(alert_query) or 0
    crop_rows = list((await db.scalars(crop_query)).all())
    crop_ids = [str(crop.id) for crop in crop_rows]
    crop_uuid_ids = [crop.id for crop in crop_rows]

    offline = await offline_devices(db)
    if crop_scope is not None:
        offline = [
            device for device in offline
            if await db.scalar(select(Crop.id).where(
                Crop.installation_id == device.installation_id,
                Crop.id.in_(crop_scope),
            ))
        ]
    sensor_devices = await db.execute(
        select(Sensor.crop_id, Device.last_seen_at)
        .join(Device, Device.id == Sensor.device_id)
        .where(
            Sensor.crop_id.in_(crop_uuid_ids),
            Sensor.active.is_(True),
            Device.active.is_(True),
        )
    ) if crop_uuid_ids else None
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.heartbeat_timeout_seconds)
    online_crop_ids = {
        str(row.crop_id)
        for row in sensor_devices
        if row.last_seen_at is not None and row.last_seen_at >= cutoff
    } if sensor_devices is not None else set()

    rules = await db.scalars(select(ThresholdRule).where(
        ThresholdRule.crop_id.in_(crop_uuid_ids),
        ThresholdRule.active.is_(True),
    )) if crop_uuid_ids else []
    rules_by_crop_variable = {
        (str(rule.crop_id), rule.variable): rule for rule in rules
    }
    latest_by_key = await asyncio.to_thread(_latest_measurements, crop_ids) if crop_ids else {}
    latest = []
    for crop in crop_rows:
        crop_id = str(crop.id)
        current = []
        for variable in MONITORED_VARIABLES:
            item = latest_by_key.get((crop_id, variable))
            if item is None:
                continue
            rule = rules_by_crop_variable.get((crop_id, variable))
            item["status"] = (
                "alert" if rule and not rule.minimum <= item["valor"] <= rule.maximum else "normal"
            )
            if rule:
                item["normal_range"] = {"minimum": rule.minimum, "maximum": rule.maximum}
            current.append(item)
        latest.append({
            "id": crop_id,
            "name": crop.name,
            "species": crop.species,
            "production_phase": crop.production_phase,
            "available_quantity": crop.available_quantity,
            "quantity_unit": crop.quantity_unit,
            "health_status": crop.health_status,
            "estimated_availability": crop.estimated_availability,
            "measurement": max(current, key=lambda item: item["timestamp"]) if current else None,
            "latest_measurements": current,
            "device_online": crop_id in online_crop_ids,
            "device_status": "🟢 En línea" if crop_id in online_crop_ids else "🔴 Sin conexión",
            "status": "Sin datos" if not current else "Última medición",
        })

    averages = await asyncio.to_thread(
        _averages_24h,
        crop_ids,
        datetime.now(timezone.utc) - timedelta(hours=24),
    ) if crop_ids else []
    return {
        "active_alerts": active_alerts,
        "offline_devices": len(offline),
        "offline_device_names": [device.name for device in offline],
        "crops": latest,
        "averages_24h": [
            {"variable": item["_id"], "average": round(item["average"], 2), "unit": item["unit"]}
            for item in averages
        ],
    }


def _compare_latest(crop_ids: list[str], variable: str) -> dict[str, dict]:
    pipeline = [
        {"$match": {"id_cultivo": {"$in": crop_ids}, "tipo_variable": variable}},
        {"$sort": {"timestamp": -1}},
        {"$group": {"_id": "$id_cultivo", "measurement": {"$first": "$$ROOT"}}},
    ]
    return {
        document["_id"]: document["measurement"]
        for document in mongo_db.mediciones_historicas.aggregate(pipeline)
    }


@router.get("/compare")
async def compare_crops(
    variable: str = Query(min_length=1, max_length=40),
    db: AsyncSession = Depends(get_db),
    user=Depends(require_role("Administrador", "Supervisor")),
):
    crops_query = select(Crop).where(Crop.active.is_(True))
    if await role_name(db, user) != "Administrador":
        crops_query = crops_query.where(Crop.id.in_(
            select(UserCrop.crop_id).where(UserCrop.user_id == user.id)
        ))
    crops = list((await db.scalars(crops_query.order_by(Crop.name))).all())
    measurements = await asyncio.to_thread(
        _compare_latest,
        [str(crop.id) for crop in crops],
        variable,
    ) if crops else {}
    return [
        {
            "crop_id": str(crop.id),
            "crop_name": crop.name,
            "measurement": measurements.get(str(crop.id)),
        }
        for crop in crops
    ]
