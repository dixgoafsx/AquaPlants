import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import or_, select, text, update

from app.config import settings
from app.controllers import allocations, alerts, auth, dashboard, history, inventory, iot, orders
from app.database import SessionLocal, engine, mongo_client
from app.logging_config import configure_logging
from app.middlewares.request_context import RequestContextMiddleware
from app.middlewares.security import RateLimitMiddleware, SecurityHeadersMiddleware
from app.models import Device, Permission, Role, RolePermission, User
from app.repositories.timeseries import ensure_mongo_indexes
from app.services.demo_seed import seed_demo_data
from app.services.security import hash_password

logger = logging.getLogger(__name__)
PERMISSIONS = {
    "Administrador": (
        "read", "manage_users", "manage_installations", "manage_devices",
        "manage_crops", "manage_thresholds", "manage_alerts", "manage_orders", "manage_allocations",
    ),
    "Supervisor": ("read", "manage_crops", "manage_alerts"),
    "Cliente": ("read", "manage_own_orders"),
}


def _apply_alembic(sync_connection) -> None:
    config = Config("alembic.ini")
    config.attributes["connection"] = sync_connection
    sync_connection.execute(text("SELECT pg_advisory_lock(9138421701)"))
    try:
        command.upgrade(config, "head")
    finally:
        sync_connection.execute(text("SELECT pg_advisory_unlock(9138421701)"))


async def initialize_database() -> None:
    if settings.production:
        production_secrets = (
            settings.jwt_secret,
            settings.database_url,
            settings.mongo_uri,
            settings.admin_password,
        )
        if any("replace-" in value.lower() for value in production_secrets):
            raise RuntimeError("Reemplaza todos los valores replace-* antes de iniciar en producción")
    if settings.production and (not settings.smtp_host or not settings.smtp_from):
        raise RuntimeError("En producción configura SMTP_HOST y SMTP_FROM para recuperación de contraseñas")
    if settings.production and (not settings.admin_email or not settings.admin_password):
        raise RuntimeError("En producción configura ADMIN_EMAIL y ADMIN_PASSWORD para crear el administrador inicial")
    if settings.production and not settings.cors_origins:
        raise RuntimeError("En producción configura al menos un origen en ALLOWED_ORIGINS")
    if settings.production and any(
        origin == "*" or not origin.startswith("https://")
        for origin in settings.cors_origins
    ):
        raise RuntimeError("En producción ALLOWED_ORIGINS solo puede contener orígenes HTTPS concretos")
    if settings.admin_email and len(settings.admin_password) < 12:
        raise RuntimeError("ADMIN_PASSWORD debe tener al menos 12 caracteres")
    if settings.production and settings.demo_seed_enabled:
        raise RuntimeError("DEMO_SEED_ENABLED no se puede activar en producción")
    if settings.demo_seed_enabled and not all((
        settings.demo_supervisor_email,
        settings.demo_supervisor_password,
        settings.demo_client_email,
        settings.demo_client_password,
    )):
        raise RuntimeError("DEMO_SEED_ENABLED requiere las credenciales locales de Supervisor y Cliente")

    for attempt in range(1, 6):
        try:
            async with engine.begin() as connection:
                await connection.run_sync(_apply_alembic)
            break
        except Exception:
            logger.error("PostgreSQL startup connection or migration failed (attempt %s/5)", attempt)
            if attempt == 5:
                raise RuntimeError("PostgreSQL startup failed; check DATABASE_URL and migration logs") from None
            await asyncio.sleep(min(attempt * 2, 10))

    async with SessionLocal() as db:
        await db.execute(text("SELECT pg_advisory_xact_lock(9138421702)"))
        role_ids: dict[str, int] = {}
        for name, permission_names in PERMISSIONS.items():
            role = await db.scalar(select(Role).where(Role.name == name))
            if role is None:
                role = Role(name=name)
                db.add(role)
                await db.flush()
            role_ids[name] = role.id
            for permission_name in permission_names:
                permission = await db.scalar(select(Permission).where(Permission.name == permission_name))
                if permission is None:
                    permission = Permission(name=permission_name)
                    db.add(permission)
                    await db.flush()
                association = await db.get(RolePermission, (role.id, permission.id))
                if association is None:
                    db.add(RolePermission(role_id=role.id, permission_id=permission.id))

        if settings.admin_email and settings.admin_password:
            email = settings.admin_email.lower()
            existing = await db.scalar(select(User).where(User.email == email))
            if existing is None:
                db.add(User(
                    name="Administrador",
                    email=email,
                    password_hash=hash_password(settings.admin_password),
                    role_id=role_ids["Administrador"],
                ))
                logger.info("Initial administrator account created")
        if settings.demo_seed_enabled:
            await seed_demo_data(
                db,
                role_ids,
                settings.demo_supervisor_email,
                settings.demo_supervisor_password,
                settings.demo_client_email,
                settings.demo_client_password,
            )
        await db.commit()

    for attempt in range(1, 6):
        try:
            await asyncio.to_thread(mongo_client.admin.command, "ping")
            await asyncio.to_thread(ensure_mongo_indexes)
            break
        except Exception:
            logger.error("MongoDB startup connection or index initialization failed (attempt %s/5)", attempt)
            if attempt == 5:
                raise RuntimeError("MongoDB startup failed; check MONGO_URI and MongoDB logs") from None
            await asyncio.sleep(min(attempt * 2, 10))


async def heartbeat_worker(stop: asyncio.Event) -> None:
    interval = min(30, max(5, settings.heartbeat_timeout_seconds // 2))
    while not stop.is_set():
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.heartbeat_timeout_seconds)
        try:
            async with SessionLocal() as db:
                await db.execute(update(Device).where(
                    Device.active.is_(True),
                    Device.status != "offline",
                    or_(
                        Device.last_seen_at.is_(None),
                        Device.last_seen_at < cutoff,
                    ),
                ).values(status="offline"))
                await db.commit()
        except Exception:
            logger.error("Heartbeat worker database operation failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except TimeoutError:
            pass


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    await initialize_database()
    stop = asyncio.Event()
    heartbeat = asyncio.create_task(heartbeat_worker(stop), name="device-heartbeat")
    logger.info("AquaPlants API started", extra={"environment": settings.environment})
    try:
        yield
    finally:
        stop.set()
        await heartbeat
        mongo_client.close()
        await engine.dispose()
        logger.info("AquaPlants API stopped")


app = FastAPI(title="AquaPlants / AquaBrain API", version="1.0.0", lifespan=lifespan)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestContextMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key"],
)

for router in (
    auth.router, inventory.router, orders.router, allocations.router,
    history.router, alerts.router, iot.router, dashboard.router,
):
    app.include_router(router)

# Spanish aliases retained for integrations using the domain terminology.
app.add_api_route("/api/mediciones", history.get_history, methods=["GET"], include_in_schema=False)
app.add_api_route("/api/alertas", alerts.list_alerts, methods=["GET"], include_in_schema=False)
app.add_api_route(
    "/api/alertas/{alert_id}/atendida",
    alerts.acknowledge,
    methods=["POST"],
    include_in_schema=False,
)
app.add_api_route("/api/inventario/cultivos", inventory.list_crops, methods=["GET"], include_in_schema=False)
app.add_api_route("/api/inventario/cultivos", inventory.create_crop, methods=["POST"], include_in_schema=False)
app.add_api_route("/api/inventario/instalaciones", inventory.list_installations, methods=["GET"], include_in_schema=False)
app.add_api_route("/api/inventario/instalaciones", inventory.create_installation, methods=["POST"], include_in_schema=False)
app.add_api_route("/api/inventario/dispositivos", inventory.list_devices, methods=["GET"], include_in_schema=False)
app.add_api_route("/api/inventario/dispositivos", inventory.create_device, methods=["POST"], include_in_schema=False)
app.add_api_route("/api/iot/ingesta", iot.ingest_measurement, methods=["POST"], include_in_schema=False)


@app.get("/health", tags=["health"])
async def health():
    try:
        async with SessionLocal() as db:
            await db.execute(text("SELECT 1"))
        await asyncio.to_thread(mongo_client.admin.command, "ping")
    except Exception:
        logger.error("Health check dependency probe failed")
        return JSONResponse({"status": "unhealthy"}, status_code=503)
    return {"status": "ok", "dependencies": {"postgresql": "ok", "mongodb": "ok"}}


@app.get("/api/health", include_in_schema=False)
async def api_health():
    return await health()


source_root = Path(__file__).resolve().parents[2]
frontend_directory = source_root / "frontend"
if not frontend_directory.is_dir():
    frontend_directory = Path(__file__).resolve().parents[1] / "frontend"
if frontend_directory.is_dir():
    app.mount("/", StaticFiles(directory=frontend_directory, html=True), name="frontend")
