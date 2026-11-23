import asyncio
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/aquaplants")
os.environ.setdefault("MONGO_URI", "mongodb://localhost:27017")
os.environ.setdefault("JWT_SECRET", "test-secret-with-at-least-thirty-two-characters")

from app.schemas.api import AllocationCreate, CropCreate, OrderCreate, OrderStatusUpdate, UserCreate
from app.services.rbac import require_role


class RoleAccessTests(unittest.TestCase):
    def test_role_guard_allows_only_explicit_roles(self):
        dependency = require_role("Administrador", "Supervisor")

        async def invoke(role: str):
            db = cast(AsyncSession, SimpleNamespace(scalar=AsyncMock(return_value=role)))
            user = SimpleNamespace(role_id=1)
            return await dependency(user=user, db=db)

        self.assertIsNotNone(asyncio.run(invoke("Supervisor")))
        with self.assertRaises(HTTPException) as raised:
            asyncio.run(invoke("Cliente"))
        self.assertEqual(raised.exception.status_code, 403)

    def test_role_guard_rejects_unknown_role_configuration(self):
        with self.assertRaises(ValueError):
            require_role("Encargado")

    def test_user_schema_accepts_only_current_roles(self):
        for role in ("Administrador", "Supervisor", "Cliente"):
            user = UserCreate(name="Usuario demo", email="demo@example.com", password="long-demo-password", role=role)
            self.assertEqual(user.role, role)
        with self.assertRaises(ValidationError):
            UserCreate(name="Usuario demo", email="demo@example.com", password="long-demo-password", role="Encargado")

    def test_order_schema_validates_quantity_and_status(self):
        order = OrderCreate(
            product_name="Nutrientes",
            quantity=2,
            delivery_address="Bodega demo",
        )
        self.assertEqual(order.quantity, 2)
        fractional_order = OrderCreate(
            product_name="Lechuga",
            quantity="1.250",
            quantity_unit="kg",
            delivery_address="Bodega demo",
        )
        self.assertEqual(str(fractional_order.quantity), "1.250")
        with self.assertRaises(ValidationError):
            OrderCreate(
                product_name="Nutrientes",
                quantity=0,
                delivery_address="Bodega demo",
            )
        with self.assertRaises(ValidationError):
            OrderStatusUpdate(status="unknown")

    def test_crop_and_customer_allocation_schemas_accept_product_details(self):
        crop = CropCreate(
            installation_id="00000000-0000-0000-0000-000000000001",
            name="Lechuga demo",
            production_phase="ready_for_harvest",
            available_quantity="12.500",
            quantity_unit="kg",
            health_status="good",
            estimated_availability="2026-07-01",
        )
        self.assertEqual(crop.production_phase, "ready_for_harvest")
        self.assertEqual(str(crop.available_quantity), "12.500")

        allocation = AllocationCreate(
            customer_id="00000000-0000-0000-0000-000000000002",
            crop_id="00000000-0000-0000-0000-000000000001",
            quantity="3.250",
        )
        self.assertEqual(str(allocation.quantity), "3.250")
        with self.assertRaises(ValidationError):
            AllocationCreate(
                customer_id="00000000-0000-0000-0000-000000000002",
                crop_id="00000000-0000-0000-0000-000000000001",
                quantity=0,
            )


if __name__ == "__main__":
    unittest.main()
