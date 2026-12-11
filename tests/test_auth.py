"""认证与限流的测试。

注意：这些测试不依赖真实的 .env，全部用环境变量注入，测完自动清理。
"""

import base64
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

import store
from app import RATE_LIMIT, create_app


def basic(user, password):
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "test.db"
    with closing(store.connect(path)) as conn:
        store.save(conn, "dev-1", 25, 60)
    return path


def test_open_when_not_configured(db, monkeypatch):
    monkeypatch.delenv("DASHBOARD_USER", raising=False)
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)

    with TestClient(create_app(db)) as client:
        assert client.get("/api/devices").status_code == 200


def test_requires_auth_when_configured(db, monkeypatch):
    monkeypatch.setenv("DASHBOARD_USER", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")

    with TestClient(create_app(db)) as client:
        response = client.get("/api/devices")
        assert response.status_code == 401
        assert "Basic" in response.headers["www-authenticate"]


def test_wrong_password_rejected(db, monkeypatch):
    monkeypatch.setenv("DASHBOARD_USER", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")

    with TestClient(create_app(db)) as client:
        assert client.get("/api/devices", headers=basic("admin", "wrong")).status_code == 401
        assert client.get("/api/devices", headers=basic("root", "secret")).status_code == 401


def test_correct_credentials_pass(db, monkeypatch):
    monkeypatch.setenv("DASHBOARD_USER", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")

    with TestClient(create_app(db)) as client:
        response = client.get("/api/devices", headers=basic("admin", "secret"))
        assert response.status_code == 200
        assert response.json()["total"] == 1


def test_index_requires_auth_but_static_does_not(db, monkeypatch):
    """首页要认证（否则浏览器会先加载页面、JS 调接口时才弹框，框会被取消）；
    静态资源豁免（否则登录框都出不来）。"""
    monkeypatch.setenv("DASHBOARD_USER", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "secret")

    with TestClient(create_app(db)) as client:
        assert client.get("/").status_code == 401
        assert client.get("/static/dashboard.js").status_code == 200
        assert client.get("/", headers=basic("admin", "secret")).status_code == 200


def test_rate_limit_returns_429(db, monkeypatch):
    monkeypatch.delenv("DASHBOARD_USER", raising=False)
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)

    with TestClient(create_app(db)) as client:
        for _ in range(RATE_LIMIT):
            assert client.get("/api/health").status_code == 200

        blocked = client.get("/api/health")
        assert blocked.status_code == 429
        assert blocked.headers["retry-after"] == "60"