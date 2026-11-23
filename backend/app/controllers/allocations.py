from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Crop, CustomerAllocation, CustomerOrder, Role, User
from app.repositories.timeseries import write_audit
from app.schemas.api import AllocationCreate, AllocationStatusUpdate, AllocationUpdate
from app.services.rbac import require_permission, require_role
from app.services.security import role_name

router = APIRouter(prefix="/api/allocations", tags=["allocations"])
RESTOCKABLE_STATUSES = {"reserved", "preparing"}
ALLOWED_STATUS_TRANSITIONS = {
    "reserved": {"reserved", "preparing", "shipped", "cancelled"},
    "preparing": {"reserved", "preparing", "shipped", "cancelled"},
    "shipped": {"shipped", "delivered"},
    "delivered": {"delivered"},
    "cancelled": {"cancelled", "reserved"},
}


def _allocation_response(
    allocation: CustomerAllocation,
    crop: Crop,
    customer: User,
) -> dict:
    return {
        "id": str(allocation.id),
        "customer_id": str(customer.id),
        "customer_name": customer.name,
        "customer_email": customer.email,
        "crop_id": str(crop.id),
        "product_name": crop.name,
        "species": crop.species,
        "production_phase": crop.production_phase,
        "health_status": crop.health_status,
        "available_quantity": crop.available_quantity,
        "quantity": allocation.quantity,
        "quantity_unit": crop.quantity_unit,
        "status": allocation.status,
        "estimated_availability": crop.estimated_availability,
        "estimated_delivery": allocation.estimated_delivery,
        "order_id": str(allocation.order_id) if allocation.order_id else None,
    }


async def _allocation_for_user(
    db: AsyncSession,
    allocation_id: UUID,
    user: User,
) -> tuple[CustomerAllocation, Crop, User]:
    query = (
        select(CustomerAllocation, Crop, User)
        .join(Crop, Crop.id == CustomerAllocation.crop_id)
        .join(User, User.id == CustomerAllocation.customer_id)
        .where(CustomerAllocation.id == allocation_id)
    )
    if await role_name(db, user) == "Cliente":
        query = query.where(CustomerAllocation.customer_id == user.id)
    result = (await db.execute(query)).first()
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lote asignado no encontrado")
    return result


@router.get("")
async def list_allocations(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role("Administrador", "Cliente")),
):
    query = (
        select(CustomerAllocation, Crop, User)
        .join(Crop, Crop.id == CustomerAllocation.crop_id)
        .join(User, User.id == CustomerAllocation.customer_id)
    )
    if await role_name(db, user) == "Cliente":
        query = query.where(CustomerAllocation.customer_id == user.id)
    results = await db.execute(query.order_by(CustomerAllocation.created_at.desc()))
    return [_allocation_response(allocation, crop, customer) for allocation, crop, customer in results]


@router.get("/{allocation_id}")
async def get_allocation(
    allocation_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role("Administrador", "Cliente")),
):
    allocation, crop, customer = await _allocation_for_user(db, allocation_id, user)
    return _allocation_response(allocation, crop, customer)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_allocation(
    data: AllocationCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("manage_allocations")),
):
    customer = await db.get(User, data.customer_id)
    crop = await db.scalar(
        select(Crop).where(Crop.id == data.crop_id, Crop.active.is_(True)).with_for_update()
    )
    if customer is None or not customer.active or crop is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente o cultivo no encontrado")
    customer_role = await db.scalar(select(Role.name).where(Role.id == customer.role_id))
    if customer_role != "Cliente":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La asignación debe pertenecer a un Cliente activo")
    if data.order_id is not None:
        order = await db.get(CustomerOrder, data.order_id)
        if order is None or order.customer_id != customer.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Pedido del cliente no encontrado")
    if crop.available_quantity < data.quantity:
        raise HTTPException(status.HTTP_409_CONFLICT, "La cantidad solicitada supera la existencia disponible")
    crop.available_quantity -= data.quantity
    allocation = CustomerAllocation(
        customer_id=customer.id,
        crop_id=crop.id,
        order_id=data.order_id,
        quantity=data.quantity,
        estimated_delivery=data.estimated_delivery,
    )
    db.add(allocation)
    await db.flush()
    await write_audit(
        str(user.id), "create", "customer_allocation", str(allocation.id),
        after={
            "customer_id": str(customer.id),
            "crop_id": str(crop.id),
            "quantity": str(allocation.quantity),
            "status": allocation.status,
        },
    )
    await db.commit()
    return _allocation_response(allocation, crop, customer)


@router.put("/{allocation_id}")
async def update_allocation(
    allocation_id: UUID,
    data: AllocationUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("manage_allocations")),
):
    allocation = await db.get(CustomerAllocation, allocation_id)
    if allocation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lote asignado no encontrado")
    if allocation.status not in RESTOCKABLE_STATUSES:
        raise HTTPException(status.HTTP_409_CONFLICT, "No se puede editar un lote que ya salió a despacho")
    crop = await db.scalar(select(Crop).where(Crop.id == allocation.crop_id).with_for_update())
    if crop is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cultivo no encontrado")
    difference = data.quantity - allocation.quantity
    if difference > 0 and crop.available_quantity < difference:
        raise HTTPException(status.HTTP_409_CONFLICT, "La cantidad solicitada supera la existencia disponible")
    crop.available_quantity -= difference
    before = {"quantity": str(allocation.quantity), "estimated_delivery": allocation.estimated_delivery}
    allocation.quantity = data.quantity
    allocation.estimated_delivery = data.estimated_delivery
    await write_audit(
        str(user.id), "update", "customer_allocation", str(allocation.id),
        before=before,
        after={"quantity": str(allocation.quantity), "estimated_delivery": allocation.estimated_delivery},
    )
    await db.commit()
    customer = await db.get(User, allocation.customer_id)
    if customer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente no encontrado")
    return _allocation_response(allocation, crop, customer)


@router.patch("/{allocation_id}/status")
async def update_allocation_status(
    allocation_id: UUID,
    data: AllocationStatusUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("manage_allocations")),
):
    allocation = await db.get(CustomerAllocation, allocation_id)
    if allocation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lote asignado no encontrado")
    previous_status = allocation.status
    if data.status not in ALLOWED_STATUS_TRANSITIONS[previous_status]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Transición de estado no permitida")
    crop = await db.scalar(select(Crop).where(Crop.id == allocation.crop_id).with_for_update())
    if crop is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cultivo no encontrado")
    if previous_status == "cancelled" and data.status == "reserved":
        if crop.available_quantity < allocation.quantity:
            raise HTTPException(status.HTTP_409_CONFLICT, "No hay existencia suficiente para reactivar la asignación")
        crop.available_quantity -= allocation.quantity
    elif previous_status in RESTOCKABLE_STATUSES and data.status == "cancelled":
        crop.available_quantity += allocation.quantity
    allocation.status = data.status
    await write_audit(
        str(user.id), "update_status", "customer_allocation", str(allocation.id),
        before={"status": previous_status}, after={"status": allocation.status},
    )
    await db.commit()
    return {"id": str(allocation.id), "status": allocation.status}


@router.delete("/{allocation_id}")
async def delete_allocation(
    allocation_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("manage_allocations")),
):
    allocation = await db.get(CustomerAllocation, allocation_id)
    if allocation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lote asignado no encontrado")
    if allocation.status not in RESTOCKABLE_STATUSES:
        raise HTTPException(status.HTTP_409_CONFLICT, "Solo se pueden eliminar asignaciones antes del despacho")
    crop = await db.scalar(select(Crop).where(Crop.id == allocation.crop_id).with_for_update())
    if crop is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cultivo no encontrado")
    crop.available_quantity += allocation.quantity
    await write_audit(
        str(user.id), "delete", "customer_allocation", str(allocation.id),
        before={"crop_id": str(crop.id), "quantity": str(allocation.quantity), "status": allocation.status},
    )
    await db.delete(allocation)
    await db.commit()
    return {"id": str(allocation_id), "deleted": True}
