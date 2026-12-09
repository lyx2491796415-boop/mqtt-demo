r"""tests/test_store.py —— 存储层的自动化测试

注意 tmp_path 这个参数：pytest 每次调用前给你一个**全新的空临时目录**，
函数结束后自动清掉。所以测试永远不会碰你真实的 telemetry.db。
这就是 fixture 最典型的用法。
"""

import store


def test_save_then_query(tmp_path):
    """写一条，能原样查回来"""
    conn = store.connect(str(tmp_path / "test.db"))

    store.save(
        conn,
        "esp32-001",
        temp=25.3,
        humi=61.2,
        seq=1,
        ts="2026-12-09T12:00:00+00:00",
    )

    rows = store.recent(conn)

    assert len(rows) == 1
    assert rows[0]["device_id"] == "esp32-001"
    assert rows[0]["temp"] == 25.3
    assert rows[0]["humi"] == 61.2
    assert rows[0]["ts"] == "2026-12-09T12:00:00+00:00"


def test_recent_returns_newest_first(tmp_path):
    """先写进去的，应该排在后面"""
    conn = store.connect(str(tmp_path / "test.db"))

    store.save(conn, "esp32-001", temp=20.0, seq=1, ts="2026-12-09T10:00:00+00:00")
    store.save(conn, "esp32-001", temp=21.0, seq=2, ts="2026-12-09T10:00:02+00:00")

    rows = store.recent(conn)

    assert [r["temp"] for r in rows] == [21.0, 20.0]


def test_filter_by_device(tmp_path):
    """按设备过滤，不能把别的设备数据混进来"""
    conn = store.connect(str(tmp_path / "test.db"))

    store.save(conn, "esp32-001", temp=20.0)
    store.save(conn, "esp32-002", temp=30.0)

    rows = store.recent(conn, device_id="esp32-001")

    assert len(rows) == 1
    assert rows[0]["device_id"] == "esp32-001"


def test_empty_table_returns_nothing(tmp_path):
    """空表要返回空列表，不能报错"""
    conn = store.connect(str(tmp_path / "test.db"))

    assert store.recent(conn) == []