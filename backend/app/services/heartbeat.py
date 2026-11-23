from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Device


async def offline_devices(db: AsyncSession, timeout_seconds: int | None = None) -> list[Device]:
    timeout = timeout_seconds or settings.heartbeat_timeout_seconds
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=timeout)
    result = await db.scalars(select(Device).where(
        Device.active.is_(True),
        (Device.last_seen_at.is_(None)) | (Device.last_seen_at < cutoff),
    ))
    return list(result.all())
