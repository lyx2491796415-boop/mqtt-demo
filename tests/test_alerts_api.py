"""告警历史接口的测试。

和 test_alerts.py 分工：那边测存储层与巡检写入，这里只测 HTTP 接口。
"""

from contextlib import closing
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import store
from app import create_app


def make_alert(conn, device_id, seconds_ago, offline_seconds=190, pushed=1):
    now = datetime.now(timezone.utc).timestamp() - seconds_ago
    alerted_at = datetime.fromtimestamp(now, tz=timezone.utc).isoformat(timespec="seconds")
    store.save_alert(
        conn,
        device_id=device_id,
        alerted_at=alerted_at,
        last_seen=alerted_at,
        offline_seconds=offline_seconds,
        pushed=pushed,
    )


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "alerts_api.db"
    with closing(store.connect(path)) as conn:
        make_alert(conn, "dev-1", 300)
        make_alert(conn, "dev-2", 200, offline_seconds=60, pushed=0)
        make_alert(conn, "dev-1", 100, offline_seconds=185)
    return path


@pytest.fixture
def client(db):
    with TestClient(create_app(db)) as c:
        yield c


def test_list_returns_newest_first(client):
    body = client.get("/api/alerts").json()

    assert body["total"] == 3
    assert [a["device_id"] for a in body["items"]] == ["dev-1", "dev-2", "dev-1"]


def test_filter_by_device(client):
    body = client.get("/api/alerts?device_id=dev-1").json()

    assert body["total"] == 2
    assert {a["device_id"] for a in body["items"]} == {"dev-1"}


def test_pagination(client):
    first = client.get("/api/alerts?limit=2&offset=0").json()
    second = client.get("/api/alerts?limit=2&offset=2").json()

    assert len(first["items"]) == 2
    assert len(second["items"]) == 1
    assert first["total"] == second["total"] == 3
    # 两页不能有重复
    ids = {a["id"] for a in first["items"]} | {a["id"] for a in second["items"]}
    assert len(ids) == 3


def test_fields_present(client):
    item = client.get("/api/alerts?limit=1").json()["items"][0]

    assert set(item) >= {"id", "device_id", "alerted_at", "last_seen", "offline_seconds", "pushed"}


def test_pushed_flag_is_int(client):
    items = client.get("/api/alerts").json()["items"]
    assert all(isinstance(a["pushed"], int) for a in items)
    assert {a["pushed"] for a in items} == {0, 1}


def test_invalid_limit_rejected(client):
    assert client.get("/api/alerts?limit=0").status_code == 422
    assert client.get("/api/alerts?limit=999").status_code == 422


def test_empty_result(client, tmp_path):
    empty = tmp_path / "empty.db"
    with closing(store.connect(empty)):
        pass
    with TestClient(create_app(empty)) as c:
        body = c.get("/api/alerts").json()

    assert body["items"] == []
    assert body["total"] == 0
def test_count_with_since_until(client):
    """今日告警数由 SQL 统计，不靠前端翻页。"""
    from datetime import datetime, timedelta, timezone

    start = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    end = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    body = client.get(f"/api/alerts?limit=1&since={start}&until={end}").json()

    # 三条告警都是最近几分钟写入的，应该全部落在窗口内
    assert body["total"] == 3
    assert len(body["items"]) == 1
