from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Alert, AlertNotification, ThresholdRule, UserCrop


async def evaluate_measurement(
    db: AsyncSession, crop_id, sensor_id, variable: str, value: float, measurement_id: str
) -> Alert | None:
    rule = await db.scalar(select(ThresholdRule).where(
        ThresholdRule.crop_id == crop_id,
        ThresholdRule.variable == variable,
        ThresholdRule.active.is_(True),
    ).with_for_update())
    if rule is None or rule.minimum <= value <= rule.maximum:
        return None
    existing = await db.scalar(select(Alert.id).where(
        Alert.sensor_id == sensor_id,
        Alert.variable == variable,
        Alert.status == "pending",
    ))
    if existing:
        return None
    deviation = max(rule.maximum - rule.minimum, 1e-9) * 0.1
    alert = Alert(
        crop_id=crop_id,
        sensor_id=sensor_id,
        measurement_id=measurement_id,
        variable=variable,
        value=value,
        severity="critical" if value < rule.minimum - deviation or value > rule.maximum + deviation else "warning",
        status="pending",
    )
    db.add(alert)
    await db.flush()
    assigned_users = await db.scalars(select(UserCrop.user_id).where(UserCrop.crop_id == crop_id))
    db.add_all(AlertNotification(alert_id=alert.id, user_id=user_id) for user_id in assigned_users)
    return alert
