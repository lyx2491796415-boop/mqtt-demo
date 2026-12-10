from contextlib import closing
from datetime import datetime, timezone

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
