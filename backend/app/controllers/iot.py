from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Crop, Device, Sensor
from app.repositories.timeseries import store_measurement
from app.schemas.api import MeasurementCreate
from app.services.security import hash_secret
from app.services.thresholds import evaluate_measurement

router = APIRouter(prefix="/api/iot", tags=["iot"])


@router.post("/measurements", status_code=202)
async def ingest_measurement(
    data: MeasurementCreate,
    x_api_key: str = Header(min_length=20, max_length=200),
    db: AsyncSession = Depends(get_db),
):
    device = await db.scalar(select(Device).where(Device.api_key_hash == hash_secret(x_api_key)))
    if device is None or not device.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "API Key inválida")
    sensor = await db.get(Sensor, data.sensor_id)
    if (
        sensor is None
        or not sensor.active
        or sensor.device_id != device.id
        or sensor.variable != data.variable
        or sensor.unit != data.unit
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Sensor no asociado al dispositivo o variable incorrecta")
    crop = await db.get(Crop, sensor.crop_id)
    if crop is None or not crop.active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cultivo inactivo")
    timestamp = data.timestamp or datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "timestamp debe incluir zona horaria")
    document = {
        "event_id": str(data.event_id),
        "id_dispositivo": str(device.id),
        "id_sensor": str(sensor.id),
        "id_cultivo": str(crop.id),
        "tipo_variable": data.variable,
        "valor": data.value,
        "unidad": data.unit,
        "timestamp": timestamp,
    }
    try:
        measurement_id, inserted = await store_measurement(document)
    except ValueError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    device.last_seen_at = datetime.now(timezone.utc)
    device.status = "online"
    if inserted:
        await evaluate_measurement(db, crop.id, sensor.id, data.variable, data.value, measurement_id)
    await db.commit()
    return {"measurement_id": measurement_id, "accepted": True, "duplicate": not inserted}
