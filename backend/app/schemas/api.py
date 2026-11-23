from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class CropCreate(BaseModel):
    installation_id: UUID
    name: str = Field(min_length=1, max_length=120)
    species: str | None = Field(default=None, max_length=120)
    production_phase: Literal[
        "germination", "growing", "ready_for_harvest", "packed", "in_transit", "delivered"
    ] = "germination"
    available_quantity: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=3)
    quantity_unit: Literal["kg", "unidades"] = "kg"
    health_status: Literal["good", "warning", "critical"] = "good"
    estimated_availability: date | None = None


class CropUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    species: str | None = Field(default=None, max_length=120)
    production_phase: Literal[
        "germination", "growing", "ready_for_harvest", "packed", "in_transit", "delivered"
    ]
    available_quantity: Decimal = Field(ge=0, max_digits=12, decimal_places=3)
    quantity_unit: Literal["kg", "unidades"]
    health_status: Literal["good", "warning", "critical"]
    estimated_availability: date | None = None


class InstallationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    location: str | None = Field(default=None, max_length=255)


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)
    role: str = Field(pattern="^(Administrador|Supervisor|Cliente)$")


class UserUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    role: str = Field(pattern="^(Administrador|Supervisor|Cliente)$")
    password: str | None = Field(default=None, min_length=12, max_length=256)


class UserCropAssignment(BaseModel):
    user_id: UUID
    crop_id: UUID


class UserRoleUpdate(BaseModel):
    role: str = Field(pattern="^(Administrador|Supervisor|Cliente)$")


class UserActiveUpdate(BaseModel):
    active: bool


OrderStatus = Literal["pending", "processing", "shipped", "delivered", "cancelled"]
AllocationStatus = Literal["reserved", "preparing", "shipped", "delivered", "cancelled"]


class OrderCreate(BaseModel):
    product_name: str = Field(min_length=1, max_length=120)
    quantity: Decimal = Field(gt=0, le=10000, max_digits=12, decimal_places=3)
    quantity_unit: Literal["kg", "unidades"] = "kg"
    delivery_address: str = Field(min_length=1, max_length=255)
    notes: str | None = Field(default=None, max_length=1000)
    customer_id: UUID | None = None


class OrderUpdate(BaseModel):
    product_name: str = Field(min_length=1, max_length=120)
    quantity: Decimal = Field(gt=0, le=10000, max_digits=12, decimal_places=3)
    quantity_unit: Literal["kg", "unidades"] = "kg"
    delivery_address: str = Field(min_length=1, max_length=255)
    notes: str | None = Field(default=None, max_length=1000)


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


class AllocationCreate(BaseModel):
    customer_id: UUID
    crop_id: UUID
    order_id: UUID | None = None
    quantity: Decimal = Field(gt=0, le=10000, max_digits=12, decimal_places=3)
    estimated_delivery: date | None = None


class AllocationUpdate(BaseModel):
    quantity: Decimal = Field(gt=0, le=10000, max_digits=12, decimal_places=3)
    estimated_delivery: date | None = None


class AllocationStatusUpdate(BaseModel):
    status: AllocationStatus


class DeviceCreate(BaseModel):
    installation_id: UUID
    name: str = Field(min_length=1, max_length=120)


class SensorCreate(BaseModel):
    device_id: UUID
    crop_id: UUID
    variable: str = Field(min_length=1, max_length=40)
    unit: str = Field(min_length=1, max_length=24)


class ThresholdCreate(BaseModel):
    crop_id: UUID
    variable: str = Field(min_length=1, max_length=40)
    minimum: float = Field(allow_inf_nan=False)
    maximum: float = Field(allow_inf_nan=False)
    active: bool = True

    @model_validator(mode="after")
    def validate_range(self):
        if self.minimum >= self.maximum:
            raise ValueError("minimum debe ser menor que maximum")
        return self


class ThresholdUpdate(BaseModel):
    minimum: float = Field(allow_inf_nan=False)
    maximum: float = Field(allow_inf_nan=False)
    active: bool

    @model_validator(mode="after")
    def validate_range(self):
        if self.minimum >= self.maximum:
            raise ValueError("minimum debe ser menor que maximum")
        return self


class MeasurementCreate(BaseModel):
    event_id: UUID = Field(default_factory=uuid4)
    sensor_id: UUID
    variable: str = Field(min_length=1, max_length=40)
    value: float = Field(allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=24)
    timestamp: datetime | None = None


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)
