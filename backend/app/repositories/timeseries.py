import asyncio
from datetime import datetime, timezone
import json

from pymongo.errors import OperationFailure
from pymongo.errors import DuplicateKeyError

from app.database import mongo_db
from app.config import settings
from app.middlewares.request_context import request_ip

measurements = mongo_db["mediciones_historicas"]
audit_logs = mongo_db["bitacora_auditoria"]

MEASUREMENT_VALIDATOR = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": [
            "id_dispositivo", "id_sensor", "id_cultivo", "tipo_variable",
            "valor", "unidad", "timestamp", "event_id",
        ],
        "properties": {
            "id_dispositivo": {"bsonType": "string"},
            "id_sensor": {"bsonType": "string"},
            "id_cultivo": {"bsonType": "string"},
            "tipo_variable": {"bsonType": "string"},
            "valor": {"bsonType": ["double", "int", "long", "decimal"]},
            "unidad": {"bsonType": "string"},
            "timestamp": {"bsonType": "date"},
            "event_id": {"bsonType": "string"},
        },
    }
}

AUDIT_VALIDATOR = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": ["accion", "entidad", "id_entidad", "usuario_id", "ip", "timestamp"],
        "properties": {
            "usuario_id": {"bsonType": ["string", "null"]},
            "ip": {"bsonType": ["string", "null"]},
            "accion": {"bsonType": "string"},
            "entidad": {"bsonType": "string"},
            "id_entidad": {"bsonType": "string"},
            "detalle_antes": {"bsonType": ["object", "null"]},
            "detalle_despues": {"bsonType": ["object", "null"]},
            "timestamp": {"bsonType": "date"},
        },
    }
}


def ensure_mongo_indexes() -> None:
    validators = {
        "mediciones_historicas": MEASUREMENT_VALIDATOR,
        "bitacora_auditoria": AUDIT_VALIDATOR,
    }
    existing = set(mongo_db.list_collection_names())
    for collection, validator in validators.items():
        if collection in existing:
            mongo_db.command("collMod", collection, validator=validator, validationLevel="strict")
        else:
            try:
                mongo_db.create_collection(collection, validator=validator)
            except OperationFailure as error:
                if error.code != 48:
                    raise
                mongo_db.command("collMod", collection, validator=validator, validationLevel="strict")
    measurements.create_index([("timestamp", -1)])
    measurements.create_index([("event_id", 1)], unique=True)
    if settings.measurement_retention_days > 0:
        measurements.create_index(
            [("timestamp", 1)],
            name="measurement_retention",
            expireAfterSeconds=settings.measurement_retention_days * 86400,
        )
    measurements.create_index([("id_cultivo", 1), ("tipo_variable", 1), ("timestamp", -1)])
    measurements.create_index([("id_dispositivo", 1), ("timestamp", -1)])
    audit_logs.create_index([("timestamp", -1)])


async def store_measurement(payload: dict) -> tuple[str, bool]:
    document = {**payload, "timestamp": payload.get("timestamp") or datetime.now(timezone.utc)}

    def insert_or_get() -> tuple[str, bool]:
        try:
            result = measurements.insert_one(document)
            return str(result.inserted_id), True
        except DuplicateKeyError:
            existing = measurements.find_one({"event_id": document["event_id"]})
            fields = (
                "id_dispositivo", "id_sensor", "id_cultivo",
                "tipo_variable", "valor", "unidad",
            )
            if existing and all(existing.get(field) == document.get(field) for field in fields):
                return str(existing["_id"]), False
            raise ValueError("event_id ya fue usado para una medición diferente") from None

    return await asyncio.to_thread(insert_or_get)


async def write_audit(
    actor_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    document = {
        "usuario_id": actor_id,
        "ip": request_ip.get(),
        "accion": action,
        "entidad": entity_type,
        "id_entidad": entity_id,
        "detalle_antes": json.loads(json.dumps(before, default=str)) if before is not None else None,
        "detalle_despues": json.loads(json.dumps(after, default=str)) if after is not None else None,
        "timestamp": datetime.now(timezone.utc),
    }
    await asyncio.to_thread(audit_logs.insert_one, document)
