from contextlib import closing
from datetime import datetime, timedelta, timezone
from importlib import import_module

import pytest
from fastapi.testclient import TestClient

import store
from app import create_app


@pytest.fixture
def client(tmp_path):
    path = tmp_path / "test.db"
    with closing(store.connect(path)) as conn:
        store.save(conn, "online", 24, 58)
        store.save(conn, "online", 25, 60)
        store.save(conn, "offline", 20, ts="2020-01-01T00:00:00+00:00")
        store.mark_alerted(conn, "offline")
    with TestClient(create_app(path)) as client:
        yield client


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    timestamp = datetime.fromisoformat(response.json()["server_time"])
    assert timestamp.tzinfo == timezone.utc


def test_devices_include_alerted_offline_devices(client):
    response = client.get("/api/devices")
    assert response.status_code == 200
    assert response.json()["total"] == 2
    items = {item["device_id"]: item for item in response.json()["items"]}
    assert items["offline"]["status"] == "offline"
    assert items["online"]["status"] == "online"
    assert items["online"]["last_temp"] == 25
    assert items["online"]["last_humi"] == 60


def test_device_details(client):
    response = client.get("/api/devices/offline")
    assert response.status_code == 200
    assert response.json()["device_id"] == "offline"
    assert response.json()["status"] == "offline"


def test_unknown_device(client):
    assert client.get("/api/devices/unknown").status_code == 404


def test_missing_database_is_not_created(tmp_path):
    path = tmp_path / "missing.db"
    with TestClient(create_app(path)) as client:
        assert client.get("/api/devices").status_code == 503
    assert not path.exists()


def test_telemetry_query_and_empty_window(client):
    response = client.get("/api/devices/online/telemetry?minutes=60")
    assert response.status_code == 200
    body = response.json()
    assert body["device_id"] == "online"
    assert body["minutes"] == 60
    assert [item["temp"] for item in body["items"]] == [24, 25]
    assert body["truncated"] is False

    response = client.get("/api/devices/offline/telemetry")
    assert response.status_code == 200
    assert response.json()["items"] == []


def test_telemetry_is_truncated(client):
    # 60 分钟以内走原始数据，不带聚合，方便验证截断行为
    response = client.get("/api/devices/online/telemetry?minutes=60&limit=1")
    assert response.status_code == 200
    assert [item["temp"] for item in response.json()["items"]] == [25]
    assert response.json()["truncated"] is True
    assert response.json()["bucket"] == 0


def test_long_range_is_bucketed_by_minute(tmp_path):
    """超过 60 分钟自动按分钟聚合：点数是「几分钟」而不是「几条记录」。"""
    path = tmp_path / "bucket.db"
    base = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=3)

    def iso(minutes=0, seconds=0):
        return (base + timedelta(minutes=minutes, seconds=seconds)).isoformat(timespec="seconds")

    with closing(store.connect(path)) as conn, conn:
        store.save(conn, "dev", 20, ts=iso(0, 0))
        store.save(conn, "dev", 22, ts=iso(0, 30))
        store.save(conn, "dev", 30, ts=iso(1, 10))

    with TestClient(create_app(path)) as client:
        response = client.get("/api/devices/dev/telemetry?minutes=360&limit=3000")

    body = response.json()
    assert body["bucket"] == 60
    assert len(body["items"]) == 2          # 两个分钟桶
    assert body["items"][0]["temp"] == 21    # 第一个桶：(20+22)/2
    assert body["items"][1]["temp"] == 30    # 第二个桶
    assert body["truncated"] is False
    assert all("seq" not in item for item in body["items"])   # 聚合后没有单条 seq


def test_telemetry_limit_is_capped(tmp_path):
    path = tmp_path / "many.db"
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with closing(store.connect(path)) as conn, conn:
        store.save(conn, "device", 20, seq=0, ts=ts)
        conn.executemany(
            "INSERT INTO telemetry (device_id, ts, seq) VALUES (?, ?, ?)",
            (("device", ts, seq) for seq in range(1, 2001)),
        )
    with TestClient(create_app(path)) as client:
        response = client.get("/api/devices/device/telemetry?limit=9999")
    assert response.status_code == 200
    body = response.json()
    assert body["truncated"] is True
    assert [item["seq"] for item in body["items"]] == list(range(1, 2001))


@pytest.mark.parametrize("query", ["minutes=0", "minutes=10081", "minutes=nope"])
def test_telemetry_rejects_invalid_minutes(client, query):
    assert client.get(f"/api/devices/online/telemetry?{query}").status_code == 422


def test_telemetry_unknown_device(client):
    assert client.get("/api/devices/unknown/telemetry").status_code == 404


def test_timeout_constant_controls_api_and_alert(tmp_path, monkeypatch):
    alert = import_module("07_alert")
    path = tmp_path / "threshold.db"
    with closing(store.connect(path)) as conn, TestClient(create_app(path)) as client:
        now = datetime.now(timezone.utc)
        store.save(conn, "threshold", 20, ts=(now - timedelta(seconds=10)).isoformat())
        assert client.get("/api/devices/threshold").json()["status"] == "online"
        assert alert.check_once(conn, now=now) == []
        monkeypatch.setattr(store, "OFFLINE_TIMEOUT_SECONDS", 5)
        assert client.get("/api/devices/threshold").json()["status"] == "offline"
        assert alert.check_once(conn, now=now) == ["threshold"]


def test_dashboard_and_static_assets():
    from fastapi.testclient import TestClient
    from app import app

    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "物联网设备监控" in page.text
        assert '<div id="app">' in page.text
        assert client.get("/static/dashboard.js").status_code == 200
        assert client.get("/static/vendor/vue.global.prod.js").status_code == 200
        assert client.get("/static/vendor/echarts.min.js").status_code == 200
