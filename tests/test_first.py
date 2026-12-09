r"""
tests/test_first.py —— 主题格式测试（参数化版）

运行：
    cd D:\deepseekg工作区\mqtt-demo
    D:\Python314\python.exe -m pytest -v

预期：5 passed
"""

import pytest

from topic import build_topic


@pytest.mark.parametrize(
    "device_id",
    ["esp32-001", "esp32-002", "sensor-a1", "sensor-b2"],
)
def test_topic_format(device_id):
    """不管哪台设备，主题都必须是 iotclass/byf/{设备ID}/telemetry"""
    topic = build_topic(device_id)
    parts = topic.split("/")

    assert len(parts) == 4, f"主题应该是 4 段，实际是 {len(parts)} 段"
    assert parts[0] == "iotclass", f"第 1 段应该是 iotclass，实际是 {parts[0]}"
    assert parts[1] == "byf", f"第 2 段应该是 byf，实际是 {parts[1]}"
    assert parts[2] == device_id, f"第 3 段应该是 {device_id}，实际是 {parts[2]}"
    assert parts[3] == "telemetry", f"第 4 段应该是 telemetry，实际是 {parts[3]}"


@pytest.mark.parametrize("bad_id", ["", "esp32/001"])
def test_device_id_must_be_valid(bad_id):
    """设备ID不能为空，也不能夹带斜杠（会多出一段，把主题拆坏）"""
    with pytest.raises(ValueError):
        build_topic(bad_id)