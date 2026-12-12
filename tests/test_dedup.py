"""QoS 1 重复投递的测试。

背景：MQTT 的 QoS 1 只保证「至少送达一次」。设备发完数据后如果没收到
平台的确认（PUBACK），会自己重发同一条。这是协议的正常行为，不是故障。

所以平台必须自己处理「同一条消息收到两次」的情况，否则：
- 数据库里出现重复记录
- 曲线出现重复点、统计偏大

修法：设备每次启动生成一个 boot_id，用 (device_id, boot_id, seq) 做唯一键。
只靠 (device_id, seq) 不行 —— 设备重启后 seq 从 0 开始，新数据会被当成重复丢掉。
"""

import json
from importlib import import_module

import pytest

import store

sub = import_module("03_subscriber")


@pytest.fixture
def db(tmp_path):
    return store.connect(str(tmp_path / "dup.db"))


def make_payload(seq: int, boot_id: str = "boot-a", temp: float = 25.0) -> bytes:
    return json.dumps({
        "device": "esp32-001",
        "boot_id": boot_id,
        "temp": temp,
        "humi": 60.0,
        "seq": seq,
    }).encode()


TOPIC = "iotclass/byf/esp32-001/telemetry"


def test_same_message_twice_is_stored_once(db):
    """同一条消息（同 boot_id + seq）收到两次，只入库一条。"""
    payload = make_payload(seq=5)

    first = sub.handle_message(db, TOPIC, payload)
    second = sub.handle_message(db, TOPIC, payload)

    rows = store.recent(db)
    assert len(rows) == 1, f"重复投递应该只存一条，实际存了 {len(rows)} 条"
    assert first is not None
    assert second is None, "重复消息应返回 None，表示被跳过"


def test_different_seq_is_stored(db):
    """不同 seq 是不同数据，都要存。"""
    sub.handle_message(db, TOPIC, make_payload(seq=1))
    sub.handle_message(db, TOPIC, make_payload(seq=2))

    assert len(store.recent(db)) == 2


def test_device_reboot_starts_new_boot_id(db):
    """设备重启：seq 从 0 重来，但 boot_id 变了，所以新数据不能丢。"""
    sub.handle_message(db, TOPIC, make_payload(seq=0, boot_id="boot-a"))
    sub.handle_message(db, TOPIC, make_payload(seq=1, boot_id="boot-a"))
    # 设备重启
    sub.handle_message(db, TOPIC, make_payload(seq=0, boot_id="boot-b"))
    sub.handle_message(db, TOPIC, make_payload(seq=1, boot_id="boot-b"))

    rows = store.recent(db)
    assert len(rows) == 4, "重启后的新数据不能被当成重复丢掉"


def test_old_payload_without_boot_id_still_works(db):
    """老设备不带 boot_id 时不能崩，按 device_id + seq 去重即可。"""
    payload = json.dumps({"device": "esp32-001", "temp": 25.0, "seq": 7}).encode()

    assert sub.handle_message(db, TOPIC, payload) is not None
    assert sub.handle_message(db, TOPIC, payload) is None
    assert len(store.recent(db)) == 1