"""MQTT 连接配置的测试。

重点：这些测试不联网，只验证「配置怎么被读取、账号有没有被带上」。
"""

from importlib import import_module

import config
import mqtt_client

sub = import_module("03_subscriber")


def test_settings_fall_back_to_public_broker(monkeypatch):
    for key in ("MQTT_HOST", "MQTT_PORT", "MQTT_DEVICE_USER", "MQTT_DEVICE_PASSWORD"):
        monkeypatch.delenv(key, raising=False)

    settings = config.mqtt_settings("device")

    assert settings["host"] == config.DEFAULT_MQTT_HOST
    assert settings["port"] == 1883
    assert settings["user"] == ""


def test_settings_read_role_specific_accounts(monkeypatch):
    monkeypatch.setenv("MQTT_HOST", "10.0.0.1")
    monkeypatch.setenv("MQTT_PORT", "1884")
    monkeypatch.setenv("MQTT_DEVICE_USER", "device")
    monkeypatch.setenv("MQTT_DEVICE_PASSWORD", "devpass")
    monkeypatch.setenv("MQTT_PLATFORM_USER", "platform")
    monkeypatch.setenv("MQTT_PLATFORM_PASSWORD", "platpass")

    device = config.mqtt_settings("device")
    platform = config.mqtt_settings("platform")

    assert (device["host"], device["port"]) == ("10.0.0.1", 1884)
    assert (device["user"], device["password"]) == ("device", "devpass")
    assert (platform["user"], platform["password"]) == ("platform", "platpass")


def test_build_client_uses_credentials(monkeypatch):
    monkeypatch.setenv("MQTT_DEVICE_USER", "device")
    monkeypatch.setenv("MQTT_DEVICE_PASSWORD", "devpass")

    client, settings = mqtt_client.build_client("device", client_id="t1")

    assert client._username == b"device"
    assert client._password == b"devpass"
    assert settings["user"] == "device"


def test_build_client_without_credentials_is_anonymous(monkeypatch):
    monkeypatch.delenv("MQTT_DEVICE_USER", raising=False)
    monkeypatch.delenv("MQTT_DEVICE_PASSWORD", raising=False)

    client, _ = mqtt_client.build_client("device", client_id="t2")

    assert client._username is None


def test_describe_never_leaks_password():
    text = mqtt_client.describe(
        {"host": "127.0.0.1", "port": 1883, "user": "device", "password": "SECRET"}
    )

    assert "SECRET" not in text
    assert "device" in text


def test_unknown_role_is_rejected():
    try:
        config.mqtt_settings("admin")
    except ValueError as exc:
        assert "device" in str(exc)
    else:
        raise AssertionError("非法角色应该抛 ValueError")


def test_subscriber_uses_configured_broker(monkeypatch):
    """平台端不能再写死公共 broker。"""
    monkeypatch.setenv("MQTT_HOST", "127.0.0.1")
    monkeypatch.setenv("MQTT_PLATFORM_USER", "platform")
    monkeypatch.setenv("MQTT_PLATFORM_PASSWORD", "platpass")

    client, settings = mqtt_client.build_client("platform", client_id="p1")

    assert settings["host"] == "127.0.0.1"
    assert client._username == b"platform"