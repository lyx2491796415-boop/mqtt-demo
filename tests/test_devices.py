from datetime import datetime, timedelta, timezone

import store


def test_save_creates_and_updates_device(tmp_path):
    conn = store.connect(str(tmp_path / "test.db"))
    first = "2026-12-09T12:00:00+00:00"
    second = "2026-12-09T12:00:05+00:00"

    store.save(conn, "esp32-001", temp=20.0, ts=first)
    store.save(conn, "esp32-001", temp=21.0, ts=second)

    row = conn.execute("SELECT * FROM devices").fetchone()
    assert dict(row) == {
        "device_id": "esp32-001",
        "first_seen": first,
        "last_seen": second,
        "alerted_at": None,
    }


def test_offline_devices_returns_only_timed_out_devices(tmp_path):
    conn = store.connect(str(tmp_path / "test.db"))
    now = datetime(2026, 12, 9, 12, 3, tzinfo=timezone.utc)
    store.save(conn, "old-device", temp=20.0, ts="2026-12-09T12:00:00+00:00")
    store.save(conn, "new-device", temp=21.0, ts="2026-12-09T12:02:00+00:00")

    rows = store.offline_devices(conn, timeout_seconds=180, now=now)

    assert [row["device_id"] for row in rows] == ["old-device"]


def test_exact_timeout_is_offline(tmp_path):
    conn = store.connect(str(tmp_path / "test.db"))
    now = datetime(2026, 12, 9, 12, 3, tzinfo=timezone.utc)
    ts = (now - timedelta(seconds=180)).isoformat(timespec="seconds")
    store.save(conn, "edge-device", temp=20.0, ts=ts)

    rows = store.offline_devices(conn, timeout_seconds=180, now=now)

    assert [row["device_id"] for row in rows] == ["edge-device"]


def test_old_devices_table_gets_alerted_at_column(tmp_path):
    db_path = tmp_path / "old.db"
    conn = store.sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE devices (device_id TEXT PRIMARY KEY, first_seen TEXT, last_seen TEXT)")
    conn.execute("INSERT INTO devices VALUES (?, ?, ?)", ("old-device", "a", "b"))
    conn.commit()
    conn.close()

    conn = store.connect(str(db_path))
    columns = {row[1] for row in conn.execute("PRAGMA table_info(devices)")}
    assert "alerted_at" in columns
    assert conn.execute("SELECT device_id FROM devices").fetchone()[0] == "old-device"
