"""建立 MQTT 连接的公用入口。

设备端和平台端都从这里建客户端，好处是：
- 服务器地址、账号密码只在一处读取
- 换 broker 只需要改 .env，不用动代码
- 没配账号时自动匿名连接（兼容早期的公共服务器用法）
"""

import uuid

import paho.mqtt.client as mqtt

import config


def build_client(role: str, client_id: str | None = None) -> tuple[mqtt.Client, dict]:
    """按角色建一个 MQTT 客户端，并返回实际使用的连接参数。"""
    settings = config.mqtt_settings(role)
    cid = client_id or f"{role}-{uuid.uuid4().hex[:6]}"

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cid)
    if settings["user"]:
        client.username_pw_set(settings["user"], settings["password"])

    return client, settings


def describe(settings: dict) -> str:
    """给日志用的一句话，绝不包含密码。"""
    auth = f"账号 {settings['user']}" if settings["user"] else "匿名"
    return f"{settings['host']}:{settings['port']}（{auth}）"
