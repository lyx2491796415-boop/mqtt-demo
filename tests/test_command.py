"""命令下行协议与接口的测试。

关键：这些测试不连 MQTT。用假的 publisher 注入，既能测「发出去的内容对不对」，
又不会真的往 broker 发垃圾命令。
"""

from contextlib import closing
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import command
import store
from app import create_app


# ---------------- 协议层 ----------------

def test_build_command_has_unique_id_and_fields():
    a = command.build_command("esp32-001", "reboot")
    b = command.build_command("esp32-001", "reboot")

    assert a["cmd_id"] != b["cmd_id"]
    assert a["device_id"] == "esp32-001"
    assert a["command"] == "reboot"
    assert set(a) == {"cmd_id", "device_id", "command", "params", "ts"}


def test_build_command_rejects_unknown_command():
    try:
        command.build_command("esp32-001", "rm -rf /")
    except ValueError as exc:
        assert "reboot" in str(exc)
    else:
        raise AssertionError("白名单外的命令必须被拒绝")


def test_topics_are_stable():
    assert command.cmd_topic("dev1") == "iotclass/byf/dev1/cmd"
    assert command.ack_topic("dev1") == "iotclass/byf/dev1/ack"


@pytest.mark.parametrize("payload", [b"not-json", b"[]", b'{"cmd_id":"x","status":"weird"}'])
def test_parse_ack_rejects_bad_payloads(payload):
    assert command.parse_ack(payload) is None


def test_parse_ack_accepts_valid_ack():
    ack = command.parse_ack(
        b'{"cmd_id":"abc","device_id":"d1","status":"ok","detail":"done","ts":"2026-12-11T08:00:00+00:00"}'
    )

    assert ack["cmd_id"] == "abc"
    assert ack["status"] == "ok"
    assert ack["detail"] == "done"


# ---------------- 接口层 ----------------

@pytest.fixture
def db(tmp_path):
    path = tmp_path / "cmd.db"
    with closing(store.connect(path)) as conn:
        store.save(conn, "dev-1", 25, 60)
    return path


def test_send_command_publishes_and_records(db):
    sent = []

    def fake_publish(cmd):
        sent.append(cmd)
        return True

    with TestClient(create_app(db, publisher=fake_publish)) as client:
        response = client.post("/api/devices/dev-1/command", json={"command": "reboot"})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "sent"
    assert body["cmd_id"] == sent[0]["cmd_id"]
    assert sent[0]["command"] == "reboot"

    with closing(store.connect_readonly(db)) as conn:
        row = store.get_command(conn, body["cmd_id"])
    assert row["status"] == "sent"
    assert row["device_id"] == "dev-1"


def test_send_command_rejects_unknown_device(db):
    with TestClient(create_app(db, publisher=lambda cmd: True)) as client:
        response = client.post("/api/devices/nope/command", json={"command": "reboot"})

    assert response.status_code == 404


def test_send_command_rejects_unknown_command(db):
    with TestClient(create_app(db, publisher=lambda cmd: True)) as client:
        response = client.post("/api/devices/dev-1/command", json={"command": "format_disk"})

    assert response.status_code == 400
    assert "reboot" in response.json()["detail"]


def test_send_command_reports_publish_failure(db):
    def failing(cmd):
        raise RuntimeError("mqtt down")

    with TestClient(create_app(db, publisher=failing)) as client:
        response = client.post("/api/devices/dev-1/command", json={"command": "blink"})

    assert response.status_code == 503
    with closing(store.connect_readonly(db)) as conn:
        assert store.recent_commands(conn) == []      # 没发出去就不该留记录


def test_command_status_reflects_ack(db):
    with closing(store.connect(db)) as conn:
        cmd = command.build_command("dev-1", "reboot")
        store.save_command(conn, cmd)

    with TestClient(create_app(db, publisher=lambda c: True)) as client:
        before = client.get(f"/api/commands/{cmd['cmd_id']}").json()
        assert before["status"] == "sent"

        with closing(store.connect(db)) as conn:
            store.record_ack(conn, {
                "cmd_id": cmd["cmd_id"], "device_id": "dev-1",
                "status": "ok", "detail": "已重启",
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            })

        after = client.get(f"/api/commands/{cmd['cmd_id']}").json()
        assert after["status"] == "ok"
        assert after["detail"] == "已重启"


def test_command_status_404_for_unknown_id(db):
    with TestClient(create_app(db, publisher=lambda c: True)) as client:
        assert client.get("/api/commands/unknown").status_code == 404