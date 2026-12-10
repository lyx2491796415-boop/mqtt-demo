"""设备看板的只读 API。"""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import store

STATIC_DIR = Path(__file__).resolve().parent / "static"

def create_app(db_path=store.DB_PATH):
    app = FastAPI()
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(STATIC_DIR / "index.html")

    def read_devices(device_id=None):
        try:
            with closing(store.connect_readonly(db_path)) as conn:
                devices = store.device_summaries(conn, device_id)
        except sqlite3.OperationalError as exc:
            raise HTTPException(503, "设备数据库暂不可用") from exc

        now = datetime.now(timezone.utc)
        for device in devices:
            device["status"] = "offline" if store.is_offline(device["last_seen"], now) else "online"
        return devices

    @app.get("/api/health")
    def health():
        return {"status": "ok", "server_time": datetime.now(timezone.utc).isoformat()}

    @app.get("/api/devices")
    def devices():
        items = read_devices()
        return {"items": items, "total": len(items)}

    @app.get("/api/devices/{device_id}")
    def device(device_id: str):
        items = read_devices(device_id)
        if not items:
            raise HTTPException(404, "设备不存在")
        return items[0]

    @app.get("/api/devices/{device_id}/telemetry")
    def telemetry(device_id: str, minutes: int = Query(60, ge=1, le=10080), limit: int = Query(500, ge=1)):
        limit = min(limit, 2000)
        now = datetime.now(timezone.utc)
        try:
            with closing(store.connect_readonly(db_path)) as conn:
                items = store.telemetry_between(conn, device_id, now - timedelta(minutes=minutes), now, limit + 1)
        except sqlite3.OperationalError as exc:
            raise HTTPException(503, "设备数据库暂不可用") from exc

        if items is None:
            raise HTTPException(404, "设备不存在")
        return {
            "device_id": device_id,
            "minutes": minutes,
            "items": items[:limit][::-1],
            "truncated": len(items) > limit,
        }

    return app


app = create_app()
