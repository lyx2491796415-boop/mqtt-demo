"""设备看板的只读 API。"""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, HTTPException

import store


def create_app(db_path=store.DB_PATH):
    app = FastAPI()

    def read_devices(device_id=None):
        try:
            with closing(store.connect_readonly(db_path)) as conn:
                devices = store.device_summaries(conn, device_id)
        except sqlite3.OperationalError as exc:
            raise HTTPException(503, "设备数据库暂不可用") from exc

        now = datetime.now(timezone.utc)
        for device in devices:
            last_seen = datetime.fromisoformat(device["last_seen"])
            device["status"] = "offline" if now - last_seen >= timedelta(seconds=180) else "online"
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

    return app


app = create_app()
