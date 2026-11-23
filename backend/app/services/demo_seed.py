from datetime import date, timedelta
from decimal import Decimal

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Crop,
    CustomerAllocation,
    CustomerOrder,
    Installation,
    Role,
    User,
    UserCrop,
)
from app.services.security import hash_password


async def _ensure_demo_user(
    db: AsyncSession,
    email: str,
    password: str,
    role_name: str,
    role_id: int,
    name: str,
) -> User:
    try:
        normalized_email = str(TypeAdapter(EmailStr).validate_python(email.strip())).lower()
    except ValidationError as error:
        raise RuntimeError(f"DEMO_SEED requiere un correo válido para {role_name}") from error
    if len(password) < 12:
        raise RuntimeError(f"DEMO_SEED requiere una contraseña de 12 caracteres para {role_name}")
    existing = await db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        existing_role = await db.scalar(select(Role.name).where(Role.id == existing.role_id))
        if not existing.active or existing_role != role_name:
            raise RuntimeError(f"La cuenta demo existente {normalized_email} debe estar activa y tener rol {role_name}")
        return existing
    user = User(
        name=name,
        email=normalized_email,
        password_hash=hash_password(password),
        role_id=role_id,
    )
    db.add(user)
    await db.flush()
    return user


async def seed_demo_data(
    db: AsyncSession,
    role_ids: dict[str, int],
    supervisor_email: str,
    supervisor_password: str,
    client_email: str,
    client_password: str,
) -> None:
    supervisor = await _ensure_demo_user(
        db, supervisor_email, supervisor_password, "Supervisor", role_ids["Supervisor"], "Supervisor demo"
    )
    customer = await _ensure_demo_user(
        db, client_email, client_password, "Cliente", role_ids["Cliente"], "Empresa compradora demo"
    )
    installation = await db.scalar(
        select(Installation).where(Installation.name == "Invernadero demostración")
    )
    if installation is None:
        installation = Installation(
            name="Invernadero demostración",
            location="Zona de producción de ejemplo",
        )
        db.add(installation)
        await db.flush()
    elif not installation.active:
        raise RuntimeError("La instalación demo existente está inactiva")

    crop = await db.scalar(
        select(Crop).where(
            Crop.installation_id == installation.id,
            Crop.name == "Lechuga romana demo",
        )
    )
    if crop is None:
        crop = Crop(
            installation_id=installation.id,
            name="Lechuga romana demo",
            species="Lactuca sativa",
            production_phase="growing",
            available_quantity=Decimal("25.000"),
            quantity_unit="kg",
            health_status="good",
            estimated_availability=date.today() + timedelta(days=14),
        )
        db.add(crop)
        await db.flush()
    elif not crop.active:
        raise RuntimeError("El cultivo demo existente está inactivo")

    supervisor_assignment = await db.get(UserCrop, (supervisor.id, crop.id))
    if supervisor_assignment is None:
        db.add(UserCrop(user_id=supervisor.id, crop_id=crop.id))

    order = await db.scalar(
        select(CustomerOrder)
        .where(
            CustomerOrder.customer_id == customer.id,
            CustomerOrder.product_name == crop.name,
            CustomerOrder.status != "cancelled",
        )
        .order_by(CustomerOrder.created_at.desc())
    )
    if order is None:
        order = CustomerOrder(
            customer_id=customer.id,
            product_name=crop.name,
            quantity=Decimal("8.000"),
            quantity_unit="kg",
            delivery_address="Bodega demo",
            notes="Pedido de demostración",
            status="processing",
        )
        db.add(order)
        await db.flush()

    allocation = await db.scalar(
        select(CustomerAllocation).where(
            CustomerAllocation.customer_id == customer.id,
            CustomerAllocation.crop_id == crop.id,
            CustomerAllocation.status != "cancelled",
        )
    )
    if allocation is None:
        if crop.available_quantity < order.quantity:
            raise RuntimeError("Existencia insuficiente para crear la asignación del cliente demo")
        crop.available_quantity -= order.quantity
        db.add(CustomerAllocation(
            customer_id=customer.id,
            crop_id=crop.id,
            order_id=order.id,
            quantity=order.quantity,
            status="preparing",
            estimated_delivery=date.today() + timedelta(days=16),
        ))
