"""MQTT 主题的构造与解析。

把「主题长什么样」这件事收在**一个地方**：
- 设备端要发数据 → 调 build_topic()
- 平台端收到数据 → 调 parse_topic()

这样两边不会各写一套、各写错一套。
"""

PREFIX = "iotclass"
TENANT = "byf"
KIND = "telemetry"


def build_topic(device_id: str) -> str:
    """拼出设备上报主题：iotclass/byf/{设备ID}/telemetry"""
    if not device_id or "/" in device_id:
        raise ValueError(f"设备ID不合法：{device_id!r}")
    return f"{PREFIX}/{TENANT}/{device_id}/{KIND}"


def parse_topic(topic: str) -> dict:
    """拆解主题；格式不对直接报错，而不是悄悄返回空值"""
    parts = topic.split("/")
    if len(parts) != 4:
        raise ValueError(f"主题应该是 4 段，实际是 {len(parts)} 段：{topic!r}")
    if parts[0] != PREFIX:
        raise ValueError(f"第 1 段应该是 {PREFIX}，实际是 {parts[0]!r}")
    if parts[1] != TENANT:
        raise ValueError(f"第 2 段应该是 {TENANT}，实际是 {parts[1]!r}")
    if parts[3] != KIND:
        raise ValueError(f"第 4 段应该是 {KIND}，实际是 {parts[3]!r}")
    return {"device_id": parts[2]}