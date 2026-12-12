"""老库迁移的测试。

真实场景来自线上：库里已有 4 万多条数据，其中同一个 (device_id, seq)
最多出现 9 次——因为设备每次重启 seq 都从 0 开始。

如果迁移时统一把 boot_id 填成空串，唯一索引会撞车、建不起来，
connect() 抛异常，采集端和看板会一起起不来。
"""

import sqlite3

import store

# 模拟「升级前」的老库：没有 boot_id 列，且 seq 有重复
LEGACY_SCHEMA = """
CREATE TABLE telemetry (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT    NOT NULL,
    ts        TEXT    NOT NULL,
    temp      REAL,
    humi      REAL,
    seq       INTEGER
)
"""


def make_legacy_db(path):
    conn = sqlite3.connect(path)
    conn.execute(LEGACY_SCHEMA)
    rows = [
        ("esp32-001", "2026-12-11T08:00:00+00:00", 25.0, 60.0, 0),
        ("esp32-001", "2026-12-11T08:00:02+00:00", 25.5, 60.5, 1),
        # 设备重启，seq 重新从 0 开始 —— 这是真实的重复来源
        ("esp32-001", "2026-12-11T09:00:00+00:00", 26.0, 61.0, 0),
        ("esp32-001", "2026-12-11T09:00:02+00:00", 26.5, 61.5, 1),
        ("esp32-001", "2026-12-11T10:00:00+00:00", 27.0, 62.0, 0),
    ]
    conn.executemany(
        "INSERT INTO telemetry (device_id, ts, temp, humi, seq) VALUES (?,?,?,?,?)", rows
    )
    conn.commit()
    conn.close()


def test_migration_on_db_with_duplicate_seq(tmp_path):
    """带重复 seq 的老库必须能平滑升级，一条都不能丢。"""
    path = str(tmp_path / "legacy.db")
    make_legacy_db(path)

    conn = store.connect(path)          # 迁移就发生在这一步

    assert conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0] == 5
    boots = [r[0] for r in conn.execute("SELECT boot_id FROM telemetry")]
    assert all(b.startswith("legacy-") for b in boots)
    assert len(set(boots)) == 5, "每条老数据要有独立的 boot_id，否则唯一索引建不起来"


def test_unique_index_exists_after_migration(tmp_path):
    path = str(tmp_path / "legacy.db")
    make_legacy_db(path)
    conn = store.connect(path)

    names = {row[1] for row in conn.execute("PRAGMA index_list('telemetry')")}
    assert "uq_device_boot_seq" in names


def test_new_data_can_be_written_after_migration(tmp_path):
    """迁移后正常写入不受影响。"""
    path = str(tmp_path / "legacy.db")
    make_legacy_db(path)
    conn = store.connect(path)

    row_id = store.save(conn, "esp32-001", temp=30.0, seq=0, boot_id="newboot")

    assert row_id is not None
    assert conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0] == 6


def test_migration_is_idempotent(tmp_path):
    """重复调用 connect() 不能反复改数据。"""
    path = str(tmp_path / "legacy.db")
    make_legacy_db(path)

    store.connect(path).close()
    conn = store.connect(path)

    assert conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0] == 5
    boots = [r[0] for r in conn.execute("SELECT boot_id FROM telemetry")]
    assert all(b.startswith("legacy-") for b in boots)