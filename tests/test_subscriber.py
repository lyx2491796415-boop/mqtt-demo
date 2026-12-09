r"""tests/test_subscriber.py —— 平台端「收到即入库」的测试

测的是 handle_message()：给它一个主题 + 一段 payload，看它有没有正确落库。
不需要连 MQTT 服务器，所以测试又快又稳。
"""

import json
import sqlite3

import pytest

import store
from importlib import import_module

sub = import_module("03_subscriber")


@pytest.fixture
def db(tmp_path):
    """每个测试一个干净的库"""
    return store.connect(str(tmp_path / "test.db"))


def test_valid_message_is_saved(db):
    payload = json.dumps({"device": "esp32-001", "temp": 25.3, "humi": 61.2, "seq": 7}).encode()

    row_id = sub.handle_message(db, "iotclass/byf/esp32-001/telemetry", payload)

    assert row_id is not None
    rows = store.recent(db)
    assert len(rows) == 1
    assert rows[0]["device_id"] == "esp32-001"
    assert rows[0]["temp"] == 25.3
    assert rows[0]["seq"] == 7


def test_bad_json_is_skipped(db):
    row_id = sub.handle_message(db, "iotclass/byf/esp32-001/telemetry", b"not-json")

    assert row_id is None
    assert store.recent(db) == []


def test_bad_topic_is_skipped(db):
    payload = json.dumps({"device": "esp32-001", "temp": 25.3}).encode()

    row_id = sub.handle_message(db, "wrong/topic", payload)

    assert row_id is None
    assert store.recent(db) == []


def test_device_falls_back_to_topic(db):
    """payload 里没有 device 字段时，用主题里的设备 ID"""
    payload = json.dumps({"temp": 20.0}).encode()

    sub.handle_message(db, "iotclass/byf/sensor-a1/telemetry", payload)

    rows = store.recent(db)
    assert rows[0]["device_id"] == "sensor-a1"


@pytest.mark.parametrize("payload", [b"null", '"字符串"'.encode(), b"[]"])
def test_non_object_json_is_skipped(db, payload):
    assert sub.handle_message(db, "iotclass/byf/esp32-001/telemetry", payload) is None
    assert store.recent(db) == []


def test_payload_device_must_match_topic(db):
    payload = json.dumps({"device": "esp32-002", "temp": 25.3}).encode()

    assert sub.handle_message(db, "iotclass/byf/esp32-001/telemetry", payload) is None
    assert store.recent(db) == []


def test_save_error_is_not_reported_as_success(db, monkeypatch, capsys):
    def fail_save(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(sub.store, "save", fail_save)
    payload = json.dumps({"temp": 25.3}).encode()

    assert sub.handle_message(db, "iotclass/byf/esp32-001/telemetry", payload) is None
    output = capsys.readouterr().out
    assert "[失败] 入库异常:" in output
    assert "[入库]" not in output
