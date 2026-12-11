"""命令下行：定义协议、白名单和校验。

安全设计（也是面试会问的三点）：

1. **白名单**：只允许 ALLOWED_COMMANDS 里的命令。前端传什么都不能执行任意操作。
2. **防重放**：每条命令带唯一 cmd_id，设备端记录已执行的 id，重复的丢弃。
3. **要回执**：设备执行完必须回 ack，平台才知道到底成没成。

主题：
  命令  iotclass/byf/{设备ID}/cmd
  回执  iotclass/byf/{设备ID}/ack
"""

import uuid
from datetime import datetime, timezone

# 加新命令必须改这里；前端无法自行扩展
ALLOWED_COMMANDS = {
    "reboot": "重启设备",
    "blink": "闪灯",
    "report_now": "立即上报一次",
}

CMD_TOPIC_TEMPLATE = "iotclass/byf/{device_id}/cmd"
ACK_TOPIC_TEMPLATE = "iotclass/byf/{device_id}/ack"


def cmd_topic(device_id: str) -> str:
    return CMD_TOPIC_TEMPLATE.format(device_id=device_id)


def ack_topic(device_id: str) -> str:
    return ACK_TOPIC_TEMPLATE.format(device_id=device_id)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def build_command(device_id: str, command: str, params=None) -> dict:
    """构造一条命令。命令名不在白名单直接抛 ValueError，绝不发出去。"""
    if command not in ALLOWED_COMMANDS:
        raise ValueError(
            f"不允许的命令：{command!r}；可用：{sorted(ALLOWED_COMMANDS)}"
        )

    return {
        "cmd_id": uuid.uuid4().hex[:16],
        "device_id": device_id,
        "command": command,
        "params": params or {},
        "ts": now_iso(),
    }


def parse_ack(payload: bytes) -> dict | None:
    """解析设备回执。格式不对返回 None，绝不抛异常。"""
    import json

    try:
        data = json.loads(payload.decode("utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    if not data.get("cmd_id") or not isinstance(data.get("cmd_id"), str):
        return None
    status = data.get("status")
    if status not in ("ok", "error"):
        return None
    return {
        "cmd_id": data["cmd_id"],
        "device_id": data.get("device_id", ""),
        "status": status,
        "detail": str(data.get("detail", ""))[:200],
        "ts": data.get("ts") or now_iso(),
    }