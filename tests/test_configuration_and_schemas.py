import asyncio
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import jwt
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/aquaplants")
os.environ.setdefault("MONGO_URI", "mongodb://localhost:27017")
os.environ.setdefault("JWT_SECRET", "test-secret-with-at-least-thirty-two-characters")

from app.config import Settings, settings
from app.schemas.api import MeasurementCreate, ThresholdCreate
from app.services.security import revoke_access_token


class ConfigurationAndSchemaTests(unittest.TestCase):
    def test_normalizes_managed_postgres_url_and_parses_allowed_origins(self):
        with patch.dict(os.environ, {
            "DATABASE_URL": "postgres://user:password@db.example/aqua?sslmode=require",
            "MONGO_URI": "mongodb://mongo.example/aqua",
            "JWT_SECRET": "test-secret-with-at-least-thirty-two-characters",
            "ALLOWED_ORIGINS": "https://aqua.example, https://admin.example",
        }):
            settings = Settings(_env_file=None)  # type: ignore[call-arg]
        self.assertEqual(
            settings.database_url,
            "postgresql+asyncpg://user:password@db.example/aqua?ssl=require",
        )
        self.assertEqual(
            settings.cors_origins,
            ["https://aqua.example", "https://admin.example"],
        )

    def test_threshold_requires_ordered_finite_bounds(self):
        with self.assertRaises(ValidationError):
            ThresholdCreate(
                crop_id=uuid4(), variable="ph", minimum=7, maximum=7
            )
        with self.assertRaises(ValidationError):
            ThresholdCreate(
                crop_id=uuid4(), variable="ph", minimum=float("nan"), maximum=8
            )

    def test_measurement_rejects_non_finite_values(self):
        with self.assertRaises(ValidationError):
            MeasurementCreate(
                sensor_id=uuid4(),
                variable="ph",
                value=float("inf"),
                unit="pH",
            )


class TokenRevocationTests(unittest.TestCase):
    def test_logout_revokes_session_for_valid_token(self):
        session = SimpleNamespace(revoked_at=None)
        commit_mock = AsyncMock()
        db = cast(
            AsyncSession,
            SimpleNamespace(
                scalar=AsyncMock(return_value=session),
                commit=commit_mock,
            ),
        )
        token = jwt.encode(
            {
                "jti": "logout-test-session",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            },
            settings.jwt_secret,
            algorithm="HS256",
        )

        asyncio.run(revoke_access_token(db, token))

        self.assertIsNotNone(session.revoked_at)
        commit_mock.assert_awaited_once()

    def test_logout_ignores_invalid_token(self):
        scalar_mock = AsyncMock()
        commit_mock = AsyncMock()
        db = cast(
            AsyncSession,
            SimpleNamespace(
                scalar=scalar_mock,
                commit=commit_mock,
            ),
        )

        asyncio.run(revoke_access_token(db, "not-a-jwt"))

        scalar_mock.assert_not_awaited()
        commit_mock.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
