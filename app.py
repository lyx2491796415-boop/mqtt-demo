"""设备看板的只读 API。

安全设计：
- 可选 HTTP Basic 认证：配了 DASHBOARD_USER / DASHBOARD_PASSWORD 才启用，
  没配就保持开放（方便本地开发），但启动时会打印警告提醒你对外暴露的风险。
- 简单限流：同一 IP 每分钟最多 RATE_LIMIT 次请求，防止被人刷接口。
  用内存计数，单进程够用；不引入第三方库。
"""

import base64
import binascii
import json
import sqlite3
import time
from collections import defaultdict, deque
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import command
import config
import mqtt_client
import store

STATIC_DIR = Path(__file__).resolve().parent / "static"
RATE_LIMIT = 120          # 每个 IP 每分钟允许的请求数
RATE_WINDOW = 60          # 时间窗口（秒）


class CommandRequest(BaseModel):
    command: str
    params: dict | None = None


def publish_command(cmd: dict) -> bool:
    """把命令发到 MQTT。短连接：连上、发、断开，不长期占用连接。"""
    client, settings = mqtt_client.build_client("platform")
    client.connect(settings["host"], settings["port"], keepalive=30)
    client.loop_start()
    try:
        info = client.publish(command.cmd_topic(cmd["device_id"]), json.dumps(cmd), qos=1)
        info.wait_for_publish(timeout=5)
        return bool(info.is_published())
    finally:
        client.loop_stop()
        client.disconnect()


def _mark_failed(db_path, cmd_id: str, reason: str):
    """发送失败时把记录标成 failed，避免页面一直等一个永远不会来的回执。"""
    try:
        with closing(store.connect(db_path)) as conn:
            store.mark_command_failed(conn, cmd_id, reason)
    except sqlite3.Error:
        pass


def _check_credentials(header_value: str, user: str, password: str) -> bool:
    """校验 Basic 认证头。用 hmac.compare_digest 避免时序攻击。"""
    import hmac

    if not header_value or not header_value.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header_value[6:]).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return False
    got_user, _, got_password = decoded.partition(":")
    return hmac.compare_digest(got_user, user) and hmac.compare_digest(got_password, password)


def create_app(db_path=store.DB_PATH, publisher=None):
    app = FastAPI()
    publish = publisher or publish_command

    user = config.get("DASHBOARD_USER")
    password = config.get("DASHBOARD_PASSWORD")
    auth_enabled = bool(user and password)
    if not auth_enabled:
        print("[警告] 未配置 DASHBOARD_USER / DASHBOARD_PASSWORD，看板对公网完全开放")

    # 限流状态：IP -> 最近请求时间队列
    hits: dict[str, deque] = defaultdict(deque)
    hits_lock = None

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # 只有静态资源豁免：它们必须能加载，否则连登录框都出不来。
        # 首页同样要求认证 —— 这样浏览器在“打开网站”时就弹一次登录框，
        # 认证信息会被缓存并自动带到后续的 fetch 请求，
        # 不会出现“页面先加载、JS 调接口时才弹框、框又被取消”的闪烁问题。
        path = request.url.path
        if path.startswith("/static/"):
            return await call_next(request)

        ip = request.client.host if request.client else "unknown"

        # 限流只对接口生效（静态文件走浏览器缓存，不该占额度）
        if path.startswith("/api/"):
            now = time.monotonic()
            queue = hits[ip]
            while queue and now - queue[0] > RATE_WINDOW:
                queue.popleft()
            if len(queue) >= RATE_LIMIT:
                return JSONResponse(
                    {"detail": "请求过于频繁，请稍后再试"},
                    status_code=429,
                    headers={"Retry-After": str(RATE_WINDOW)},
                )
            queue.append(now)

        # 认证
        if auth_enabled and not _check_credentials(
            request.headers.get("authorization", ""), user, password
        ):
            return JSONResponse(
                {"detail": "需要登录"},
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="IoT Dashboard"'},
            )

        return await call_next(request)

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
    def telemetry(
        device_id: str,
        minutes: int = Query(60, ge=1, le=10080),
        limit: int = Query(500, ge=1),
        bucket: int = Query(0, ge=0, le=3600),
    ):
        limit = min(limit, 2000)
        now = datetime.now(timezone.utc)
        start = now - timedelta(minutes=minutes)

        # 长区间自动按分钟聚合：6 小时原始数据 10800 点，浏览器画不动，
        # 聚合成 360 个点后形状不变、传输量小两个数量级。
        effective_bucket = bucket or (60 if minutes > 60 else 0)

        try:
            with closing(store.connect_readonly(db_path)) as conn:
                if effective_bucket:
                    items = store.telemetry_buckets(
                        conn, device_id, start, now, effective_bucket, limit + 1
                    )
                else:
                    items = store.telemetry_between(conn, device_id, start, now, limit + 1)
        except sqlite3.OperationalError as exc:
            raise HTTPException(503, "设备数据库暂不可用") from exc

        if items is None:
            raise HTTPException(404, "设备不存在")

        truncated = len(items) > limit
        return {
            "device_id": device_id,
            "minutes": minutes,
            "bucket": effective_bucket,
            "items": items[:limit][::-1],
            "truncated": truncated,
        }

    @app.post("/api/devices/{device_id}/command")
    def send_command(device_id: str, body: CommandRequest):
        """下发一条命令。只允许白名单里的命令，发出去先记一笔 sent。"""
        try:
            with closing(store.connect_readonly(db_path)) as conn:
                if not store.device_summaries(conn, device_id):
                    raise HTTPException(404, "设备不存在")
        except sqlite3.OperationalError as exc:
            raise HTTPException(503, "设备数据库暂不可用") from exc

        try:
            cmd = command.build_command(device_id, body.command, body.params)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

        # 必须先落库再发出去：设备可能在毫秒内就回执，
        # 如果先发后存，回执会「找不到对应命令」而被丢掉，状态永远停在 sent。
        try:
            with closing(store.connect(db_path)) as conn:
                store.save_command(conn, cmd)
        except sqlite3.Error as exc:
            raise HTTPException(503, "命令记录失败，未发送") from exc

        try:
            sent = publish(cmd)
        except Exception as exc:                      # 网络/认证失败都不能 500 崩掉
            _mark_failed(db_path, cmd["cmd_id"], str(exc))
            raise HTTPException(503, f"命令发送失败：{exc}") from exc

        if not sent:
            _mark_failed(db_path, cmd["cmd_id"], "MQTT 未确认")
            raise HTTPException(503, "命令发送失败：MQTT 未确认")

        return {"cmd_id": cmd["cmd_id"], "device_id": device_id,
                "command": cmd["command"], "status": "sent"}

    @app.get("/api/commands/{cmd_id}")
    def command_status(cmd_id: str):
        """查一条命令的状态：sent（已发出）/ ok（设备确认）/ error（设备报错）。"""
        try:
            with closing(store.connect_readonly(db_path)) as conn:
                row = store.get_command(conn, cmd_id)
        except sqlite3.OperationalError as exc:
            raise HTTPException(503, "设备数据库暂不可用") from exc

        if row is None:
            raise HTTPException(404, "命令不存在")
        return row

    @app.get("/api/alerts")
    def alerts(
        device_id: str | None = None,
        limit: int = Query(20, ge=1, le=200),
        offset: int = Query(0, ge=0),
        since: str | None = Query(None, description="ISO8601，统计与列表的下界（含）"),
        until: str | None = Query(None, description="ISO8601，上界（不含）"),
    ):
        """告警历史，按判定时间倒序。since/until 用于「今日告警数」这类时间窗口统计。"""
        try:
            with closing(store.connect_readonly(db_path)) as conn:
                items = store.recent_alerts(conn, device_id, limit, offset)
                total = store.count_alerts(conn, device_id, since, until)
        except sqlite3.OperationalError as exc:
            raise HTTPException(503, "设备数据库暂不可用") from exc

        return {"items": items, "total": total, "limit": limit, "offset": offset}

    return app


app = create_app()