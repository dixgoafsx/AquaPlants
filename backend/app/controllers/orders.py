from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import CustomerOrder, Role, User
from app.repositories.timeseries import write_audit
from app.schemas.api import OrderCreate, OrderStatusUpdate, OrderUpdate
from app.services.rbac import require_permission, require_role
from app.services.security import role_name

router = APIRouter(prefix="/api/orders", tags=["orders"])


def _order_response(order: CustomerOrder, customer_email: str | None = None) -> dict:
    return {
        "id": str(order.id),
        "customer_id": str(order.customer_id),
        "customer_email": customer_email,
        "product_name": order.product_name,
        "quantity": order.quantity,
        "quantity_unit": order.quantity_unit,
        "delivery_address": order.delivery_address,
        "notes": order.notes,
        "status": order.status,
        "created_at": order.created_at,
        "updated_at": order.updated_at,
    }


async def _get_order(db: AsyncSession, order_id: UUID, user: User) -> tuple[CustomerOrder, str]:
    order = await db.get(CustomerOrder, order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pedido no encontrado")
    actor_role = await role_name(db, user)
    if actor_role is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Permisos insuficientes")
    if actor_role != "Administrador" and order.customer_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pedido no encontrado")
    return order, actor_role


@router.get("")
async def list_orders(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role("Administrador", "Cliente")),
):
    query = select(CustomerOrder, User.email).join(User, User.id == CustomerOrder.customer_id)
    if await role_name(db, user) == "Cliente":
        query = query.where(CustomerOrder.customer_id == user.id)
    rows = await db.execute(query.order_by(CustomerOrder.created_at.desc()))
    return [_order_response(order, email) for order, email in rows]


@router.get("/{order_id}")
async def get_order(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role("Administrador", "Cliente")),
):
    order, actor_role = await _get_order(db, order_id, user)
    customer_email = None
    if actor_role == "Administrador":
        customer_email = await db.scalar(select(User.email).where(User.id == order.customer_id))
    return _order_response(order, customer_email)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_order(
    data: OrderCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role("Administrador", "Cliente")),
):
    actor_role = await role_name(db, user)
    if actor_role == "Cliente" and data.customer_id is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No puedes asignar pedidos a otra cuenta")
    customer_id = data.customer_id if actor_role == "Administrador" and data.customer_id else user.id
    customer = await db.get(User, customer_id)
    if customer is None or not customer.active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente no encontrado")
    if actor_role == "Administrador" and data.customer_id is not None:
        customer_role = await db.scalar(select(Role.name).where(Role.id == customer.role_id))
        if customer_role != "Cliente":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "El pedido debe pertenecer a un Cliente activo")

    order = CustomerOrder(
        customer_id=customer_id,
        product_name=data.product_name,
        quantity=data.quantity,
        quantity_unit=data.quantity_unit,
        delivery_address=data.delivery_address,
        notes=data.notes,
    )
    db.add(order)
    await db.flush()
    await write_audit(
        str(user.id), "create", "customer_order", str(order.id),
        after={"customer_id": str(customer_id), "product_name": order.product_name, "status": order.status},
    )
    await db.commit()
    return _order_response(order, customer.email if actor_role == "Administrador" else None)


@router.put("/{order_id}")
async def update_order(
    order_id: UUID,
    data: OrderUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role("Administrador", "Cliente")),
):
    order, actor_role = await _get_order(db, order_id, user)
    if actor_role == "Cliente" and order.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "Solo puedes editar pedidos pendientes")
    before = {
        "product_name": order.product_name,
        "quantity": order.quantity,
        "delivery_address": order.delivery_address,
        "notes": order.notes,
    }
    for field, value in data.model_dump().items():
        setattr(order, field, value)
    order.updated_at = datetime.now(timezone.utc)
    await write_audit(
        str(user.id), "update", "customer_order", str(order.id),
        before=before, after=data.model_dump(),
    )
    await db.commit()
    customer_email = None
    if actor_role == "Administrador":
        customer_email = await db.scalar(select(User.email).where(User.id == order.customer_id))
    return _order_response(order, customer_email)


@router.patch("/{order_id}/status")
async def update_order_status(
    order_id: UUID,
    data: OrderStatusUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("manage_orders")),
):
    order = await db.get(CustomerOrder, order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pedido no encontrado")
    previous_status = order.status
    order.status = data.status
    await write_audit(
        str(user.id), "update_status", "customer_order", str(order.id),
        before={"status": previous_status}, after={"status": order.status},
    )
    await db.commit()
    return {"id": str(order.id), "status": order.status}


@router.delete("/{order_id}")
async def cancel_order(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role("Administrador", "Cliente")),
):
    order, actor_role = await _get_order(db, order_id, user)
    if actor_role == "Cliente" and order.status not in {"pending", "processing"}:
        raise HTTPException(status.HTTP_409_CONFLICT, "Solo puedes cancelar pedidos antes del despacho")
    previous_status = order.status
    order.status = "cancelled"
    await write_audit(
        str(user.id), "cancel", "customer_order", str(order.id),
        before={"status": previous_status}, after={"status": order.status},
    )
    await db.commit()
    return {"id": str(order.id), "status": order.status}
