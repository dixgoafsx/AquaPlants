#!/usr/bin/env python3
"""AquaBrain simulator with a durable SQLite outbox and verified HTTPS."""
import json
import logging
import os
import random
import sqlite3
import ssl
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

API_URL = os.environ.get("AQUABRAIN_API_URL", "http://localhost:8000/api/iot/measurements")
API_KEY = os.environ.get("AQUABRAIN_API_KEY", "")
SENSOR_IDS = {
    key.strip(): value.strip()
    for item in os.environ.get("AQUABRAIN_SENSOR_IDS", "").split(",")
    if "=" in item
    for key, value in [item.split("=", 1)]
}
QUEUE_FILE = Path(os.environ.get("AQUABRAIN_QUEUE_FILE", "aquabrain-queue.sqlite3"))
INTERVAL = max(1, int(os.environ.get("AQUABRAIN_INTERVAL_SECONDS", "30")))
logger = logging.getLogger("aquabrain")
SSL_CONTEXT = ssl.create_default_context()
VARIABLES = {
    "ph": (6.2, 0.5, "pH"),
    "humedad": (65, 12, "%"),
    "temperatura": (22, 3, "°C"),
    "caudal": (1.5, 0.5, "L/min"),
    "consumo_hidrico": (0.8, 0.3, "L"),
    "nutrientes": (1.8, 0.4, "mS/cm"),
    "fotoperiodo": (14, 2, "h"),
}


def validate_api_url(api_url):
    try:
        parsed_url = urlsplit(api_url)
    except ValueError as error:
        raise SystemExit("AQUABRAIN_API_URL debe ser una URL HTTP(S) valida.") from error
    local_http = parsed_url.scheme == "http" and parsed_url.hostname in {
        "localhost", "127.0.0.1", "::1",
    }
    if not parsed_url.hostname or (parsed_url.scheme != "https" and not local_http):
        raise SystemExit(
            "AQUABRAIN_API_URL debe usar HTTPS; HTTP solo se permite para localhost."
        )


def make_measurements():
    readings = []
    for variable, (center, spread, unit) in VARIABLES.items():
        sensor_id = SENSOR_IDS.get(variable)
        if not sensor_id:
            continue
        readings.append({
            "event_id": str(uuid4()),
            "sensor_id": str(UUID(sensor_id)),
            "variable": variable,
            "value": round(random.gauss(center, spread), 2),
            "unit": unit,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
    return readings


def queue_readings(readings):
    if not readings:
        return
    QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(QUEUE_FILE, timeout=30)) as db:
        with db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                "CREATE TABLE IF NOT EXISTS outbox "
                "(id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT INTO outbox (payload, created_at) VALUES (?, ?)",
                [(json.dumps(reading), datetime.now(timezone.utc).isoformat()) for reading in readings],
            )


def send(reading):
    request = Request(API_URL, data=json.dumps(reading).encode(), headers={
        "Content-Type": "application/json",
        "X-API-Key": API_KEY,
    }, method="POST")
    with urlopen(request, timeout=10, context=SSL_CONTEXT) as response:
        return 200 <= response.status < 300


def flush_queue():
    if not QUEUE_FILE.exists():
        return
    with closing(sqlite3.connect(QUEUE_FILE, timeout=30)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute(
            "CREATE TABLE IF NOT EXISTS outbox "
            "(id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL, created_at TEXT NOT NULL)"
        )
        cursor = db.execute("SELECT id, payload FROM outbox ORDER BY id")
        while rows := cursor.fetchmany(100):
            stop_retrying = False
            for row_id, payload in rows:
                try:
                    if send(json.loads(payload)):
                        db.execute("DELETE FROM outbox WHERE id = ?", (row_id,))
                        db.commit()
                except HTTPError as error:
                    logger.warning("Upload rejected with HTTP status %s; readings retained", error.code)
                    stop_retrying = True
                    break
                except (URLError, TimeoutError, OSError, json.JSONDecodeError):
                    logger.warning("AquaBrain upload unavailable; queued readings retained")
                    stop_retrying = True
                    break
            if stop_retrying:
                break


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    validate_api_url(API_URL)
    if not API_KEY or set(SENSOR_IDS) != set(VARIABLES):
        raise SystemExit("Configura AQUABRAIN_API_KEY y un AQUABRAIN_SENSOR_IDS UUID para cada variable.")
    for sensor_id in SENSOR_IDS.values():
        UUID(sensor_id)
    while True:
        try:
            queue_readings(make_measurements())
            flush_queue()
        except sqlite3.Error:
            logger.exception("SQLite outbox operation failed")
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
