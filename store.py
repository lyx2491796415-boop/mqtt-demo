"""SQLite 存储层：遥测数据的表结构与读写函数。

主要负责三类事情：
1. connect()  —— 打开数据库（没有表就建）
2. save()     —— 写入一条遥测记录
3. recent()   —— 查出最近几条

为什么单独放一个文件：以后设备端、平台端、测试都调这里的函数，
表结构只改一处，不会三处对不上。
"""

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB_PATH = "telemetry.db"
OFFLINE_TIMEOUT_SECONDS = 180

# 一张表：每条遥测一行
CREATE_SQL = """
CREATE TABLE IF NOT EXISTS telemetry (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT    NOT NULL,
    boot_id   TEXT    NOT NULL DEFAULT '',
    ts        TEXT    NOT NULL,
    temp      REAL,
    humi      REAL,
    seq       INTEGER
)
"""

# 「目录」：先按设备排、同一设备内再按时间排。
# 查「某设备最近 24 小时」时，不用把全表翻一遍。
INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_device_ts ON telemetry (device_id, ts)
"""

# 去重：MQTT QoS 1 可能重复投递同一条消息。
# 用 (device_id, boot_id, seq) 做唯一键——不能只用 (device_id, seq)，
# 因为设备重启后 seq 从 0 重来，那会被误判成重复而丢掉新数据。
# 不写 WHERE 条件：SQLite 里 NULL 互不相等，seq 为空的记录天然不冲突。
UNIQUE_SEQ_SQL = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_device_boot_seq
ON telemetry (device_id, boot_id, seq)
"""

CREATE_DEVICES_SQL = """
CREATE TABLE IF NOT EXISTS devices (
    device_id  TEXT PRIMARY KEY,
    first_seen TEXT NOT NULL,
    last_seen  TEXT NOT NULL,
    alerted_at TEXT DEFAULT NULL
)
"""

# 命令记录：平台发出时写入 sent，设备回执后更新为 ok / error
CREATE_COMMANDS_SQL = """
CREATE TABLE IF NOT EXISTS commands (
    cmd_id    TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    command   TEXT NOT NULL,
    status    TEXT NOT NULL,
    detail    TEXT,
    issued_at TEXT NOT NULL,
    acked_at  TEXT
)
"""


CREATE_ALERTS_SQL = """
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    alerted_at TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    offline_seconds INTEGER NOT NULL,
    pushed INTEGER NOT NULL DEFAULT 0
)
"""


def connect(db_path: str = DB_PATH) -> sqlite3.Connection:
    """打开数据库；如果 telemetry 表不存在就建出来。"""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row      # 让查询结果能用 row["temp"] 取值
    conn.execute(CREATE_SQL)
    conn.execute(INDEX_SQL)
    conn.execute(CREATE_DEVICES_SQL)
    conn.execute(CREATE_COMMANDS_SQL)
    conn.execute(CREATE_ALERTS_SQL)

    columns = {row[1] for row in conn.execute("PRAGMA table_info(devices)")}
    if "alerted_at" not in columns:
        conn.execute("ALTER TABLE devices ADD COLUMN alerted_at TEXT DEFAULT NULL")

    # 老库迁移：telemetry 原来没有 boot_id。
    # 不能统一填空串 —— 老数据里同一个 (device, seq) 可能有 8、9 条（设备每次重启
    # seq 都从 0 开始），统一填空串会让唯一索引建不起来，服务直接起不来。
    # 这里按行给一个唯一值（legacy-<id>），既保留全部历史数据，又互不冲突。
    tel_columns = {row[1] for row in conn.execute("PRAGMA table_info(telemetry)")}
    if "boot_id" not in tel_columns:
        conn.execute("ALTER TABLE telemetry ADD COLUMN boot_id TEXT NOT NULL DEFAULT ''")
        conn.execute("UPDATE telemetry SET boot_id = 'legacy-' || id WHERE boot_id = ''")
        conn.commit()

    conn.execute(UNIQUE_SEQ_SQL)
    conn.commit()
    return conn


def save(conn, device_id, temp, humi=None, seq=None, ts=None, boot_id="") -> int | None:
    """写入一条遥测记录。

    返回新记录的 id；如果是重复投递（同 device+boot_id+seq）则返回 None，
    表示这条被跳过了。调用方据此可以区分「入库」和「去重」。
    """
    if ts is None:
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")

    cur = conn.execute(
        """
        INSERT INTO telemetry (device_id, boot_id, ts, temp, humi, seq)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(device_id, boot_id, seq) DO NOTHING
        """,
        (device_id, boot_id or "", ts, temp, humi, seq),
    )

    if cur.rowcount == 0:
        # 重复消息：不更新 last_seen，也不刷新告警状态
        conn.commit()
        return None

    conn.execute(
        """
        INSERT INTO devices (device_id, first_seen, last_seen)
        VALUES (?, ?, ?)
        ON CONFLICT(device_id) DO UPDATE SET
            last_seen = excluded.last_seen,
            alerted_at = NULL
        """,
        (device_id, ts, ts),
    )
    conn.commit()
    return cur.lastrowid


def connect_readonly(db_path=DB_PATH) -> sqlite3.Connection:
    """打开已有数据库，禁止创建文件和写入。"""
    uri = Path(db_path).resolve().as_uri()
    conn = sqlite3.connect(f"{uri}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def device_summaries(conn, device_id=None) -> list[dict]:
    """查询设备和最近一条遥测。"""
    sql = """
        SELECT d.device_id, d.first_seen, d.last_seen,
               t.temp AS last_temp, t.humi AS last_humi
        FROM devices AS d
        LEFT JOIN telemetry AS t ON t.id = (
            SELECT id FROM telemetry WHERE device_id = d.device_id
            ORDER BY ts DESC, id DESC LIMIT 1
        )
    """
    if device_id is not None:
        return [dict(row) for row in conn.execute(sql + " WHERE d.device_id = ?", (device_id,))]
    return [dict(row) for row in conn.execute(sql + " ORDER BY d.device_id")]


def recent(conn, device_id=None, limit=10) -> list[dict]:
    """取最近 limit 条记录，新的在前。"""
    if device_id is None:
        rows = conn.execute(
            "SELECT * FROM telemetry ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM telemetry WHERE device_id = ? ORDER BY id DESC LIMIT ?",
            (device_id, limit),
        ).fetchall()

    return [dict(row) for row in rows]


def telemetry_between(conn, device_id, start, end, limit) -> list[dict] | None:
    """返回时间窗口内最新的记录，设备不存在时返回 None。"""
    if conn.execute("SELECT 1 FROM devices WHERE device_id = ?", (device_id,)).fetchone() is None:
        return None
    rows = conn.execute(
        """
        SELECT ts, temp, humi, seq FROM telemetry
        WHERE device_id = ? AND ts >= ? AND ts <= ?
        ORDER BY ts DESC, id DESC LIMIT ?
        """,
        (device_id, start.isoformat(), end.isoformat(), limit),
    )
    return [dict(row) for row in rows]


def telemetry_buckets(conn, device_id, start, end, bucket_seconds, limit) -> list[dict] | None:
    """按时间桶聚合（求平均），用于长时间范围的曲线。

    为什么需要：6 小时按 2 秒一条是 10800 个点，浏览器画不动，传输也浪费。
    按 60 秒一桶后只有 360 个点，形状不变、体积小 30 倍。

    用 SQLite 的 strftime('%s', ts) 把 ISO8601 文本转成秒数再整除分组；
    返回的 ts 是桶的起始时间（ISO8601 UTC）。
    """
    if conn.execute("SELECT 1 FROM devices WHERE device_id = ?", (device_id,)).fetchone() is None:
        return None

    rows = conn.execute(
        """
        SELECT CAST(strftime('%s', ts) AS INTEGER) / ? * ? AS bucket_ts,
               AVG(temp) AS temp,
               AVG(humi) AS humi,
               COUNT(*)  AS samples
        FROM telemetry
        WHERE device_id = ? AND ts >= ? AND ts <= ?
        GROUP BY bucket_ts
        ORDER BY bucket_ts DESC
        LIMIT ?
        """,
        (
            bucket_seconds,
            bucket_seconds,
            device_id,
            start.isoformat(),
            end.isoformat(),
            limit,
        ),
    ).fetchall()

    result = []
    for row in rows:
        item = dict(row)
        item["ts"] = datetime.fromtimestamp(item["bucket_ts"], tz=timezone.utc).isoformat(
            timespec="seconds"
        )
        item["temp"] = round(item["temp"], 2) if item["temp"] is not None else None
        item["humi"] = round(item["humi"], 2) if item["humi"] is not None else None
        result.append(item)
    return result


def is_offline(last_seen, now, timeout_seconds=None) -> bool:
    if timeout_seconds is None:
        timeout_seconds = OFFLINE_TIMEOUT_SECONDS
    return now - datetime.fromisoformat(last_seen) >= timedelta(seconds=timeout_seconds)


def offline_devices(conn, timeout_seconds=None, now=None) -> list[dict]:
    """返回达到或超过超时时间未上报的设备。"""
    if now is None:
        now = datetime.now(timezone.utc)
    rows = conn.execute(
        "SELECT * FROM devices WHERE alerted_at IS NULL ORDER BY last_seen"
    ).fetchall()
    offline = []
    for row in rows:
        if is_offline(row["last_seen"], now, timeout_seconds):
            offline.append(dict(row))
    return offline


def mark_alerted(conn, device_id, alerted_at=None):
    """记录设备本次离线告警时间。"""
    if alerted_at is None:
        alerted_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.execute(
        "UPDATE devices SET alerted_at = ? WHERE device_id = ?",
        (alerted_at, device_id),
    )
    conn.commit()


def _insert_alert(conn, device_id, alerted_at, last_seen, offline_seconds, pushed) -> int:
    return conn.execute(
        """
        INSERT INTO alerts (device_id, alerted_at, last_seen, offline_seconds, pushed)
        VALUES (?, ?, ?, ?, ?)
        """,
        (device_id, alerted_at, last_seen, offline_seconds, pushed),
    ).lastrowid


def save_alert(conn, device_id, alerted_at, last_seen, offline_seconds, pushed) -> int:
    with conn:
        return _insert_alert(conn, device_id, alerted_at, last_seen, offline_seconds, pushed)


def record_offline_alert(conn, device_id, alerted_at, last_seen, offline_seconds, pushed) -> bool:
    """同一个事务写历史和标记，且只标记巡检时看到的那次心跳。"""
    with conn:
        updated = conn.execute(
            """
            UPDATE devices SET alerted_at = ?
            WHERE device_id = ? AND last_seen = ? AND alerted_at IS NULL
            """,
            (alerted_at, device_id, last_seen),
        ).rowcount
        if not updated:
            return False
        _insert_alert(conn, device_id, alerted_at, last_seen, offline_seconds, pushed)
        return True


def recent_alerts(conn, device_id=None, limit=50, offset=0) -> list[dict]:
    where, args = ("", ()) if device_id is None else (" WHERE device_id = ?", (device_id,))
    rows = conn.execute(
        "SELECT * FROM alerts" + where + " ORDER BY alerted_at DESC, id DESC LIMIT ? OFFSET ?",
        (*args, limit, offset),
    )
    return [dict(row) for row in rows]


def count_alerts(conn, device_id=None, since=None, until=None) -> int:
    """统计告警条数。since/until 是 ISO8601 字符串，用于按时间窗口统计（例如"今日"）。

    放在 SQL 里算，不要拉回前端分页数——告警会一直增长，分页数会越来越慢。
    """
    clauses, args = [], []
    if device_id is not None:
        clauses.append("device_id = ?")
        args.append(device_id)
    if since is not None:
        clauses.append("alerted_at >= ?")
        args.append(since)
    if until is not None:
        clauses.append("alerted_at < ?")
        args.append(until)

    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    return conn.execute("SELECT COUNT(*) FROM alerts" + where, args).fetchone()[0]


# ---------------- 命令记录 ----------------

def save_command(conn, cmd: dict) -> str:
    """平台发出命令时记一笔，状态先写 sent。"""
    conn.execute(
        """
        INSERT INTO commands (cmd_id, device_id, command, status, issued_at)
        VALUES (?, ?, ?, 'sent', ?)
        ON CONFLICT(cmd_id) DO NOTHING
        """,
        (cmd["cmd_id"], cmd["device_id"], cmd["command"], cmd["ts"]),
    )
    conn.commit()
    return cmd["cmd_id"]


def record_ack(conn, ack: dict) -> bool:
    """设备回执到达时更新状态。

    如果命令记录还不存在（例如回执比接口落库还快），直接插入一条，
    避免回执被丢掉、状态永远停在 sent。
    """
    cur = conn.execute(
        """
        UPDATE commands
        SET status = ?, detail = ?, acked_at = ?
        WHERE cmd_id = ?
        """,
        (ack["status"], ack["detail"], ack["ts"], ack["cmd_id"]),
    )
    if cur.rowcount == 0:
        conn.execute(
            """
            INSERT INTO commands (cmd_id, device_id, command, status, detail, issued_at, acked_at)
            VALUES (?, ?, 'unknown', ?, ?, ?, ?)
            ON CONFLICT(cmd_id) DO NOTHING
            """,
            (ack["cmd_id"], ack.get("device_id", ""), ack["status"],
             ack["detail"], ack["ts"], ack["ts"]),
        )
    conn.commit()
    return True


def mark_command_failed(conn, cmd_id: str, reason: str):
    """发送失败时标记，页面就不用傻等回执了。"""
    conn.execute(
        "UPDATE commands SET status = 'failed', detail = ? WHERE cmd_id = ?",
        (reason[:200], cmd_id),
    )
    conn.commit()


def get_command(conn, cmd_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM commands WHERE cmd_id = ?", (cmd_id,)).fetchone()
    return dict(row) if row else None


def recent_commands(conn, device_id=None, limit=20) -> list[dict]:
    if device_id:
        rows = conn.execute(
            "SELECT * FROM commands WHERE device_id = ? ORDER BY issued_at DESC LIMIT ?",
            (device_id, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM commands ORDER BY issued_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in rows]
