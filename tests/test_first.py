r"""
tests/test_first.py —— 你的第一个自动化测试

这个文件不连任何网络、不发 MQTT，只做一件事：
用代码检查「主题命名规范」有没有被写错。

运行：
    cd D:\deepseekg工作区\mqtt-demo
    D:\Python314\python.exe -m pytest -v

看到 1 passed 就是成功。
"""


def test_topic_format():
    """MQTT 主题必须是 4 段：iotclass/byf/设备ID/telemetry"""
    topic = "iotclass/byf/esp32-001/telemetry"

    parts = topic.split("/")

    assert len(parts) == 4, f"主题应该是 4 段，实际是 {len(parts)} 段"
    assert parts[0] == "iotclass", f"第 1 段应该是 iotclass，实际是 {parts[0]}"
    assert parts[1] == "byf", f"第 2 段应该是 byf，实际是 {parts[1]}"
    assert parts[3] == "telemetry", f"第 4 段应该是 telemetry，实际是 {parts[3]}"