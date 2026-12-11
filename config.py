"""配置读取：只从环境变量或 .env 文件取，密钥永远不写死在代码里。

.env 已被 .gitignore 忽略，所以这里读的东西不会进版本库。
"""

import os
from pathlib import Path

ENV_PATH = Path(__file__).with_name(".env")


def load_env(path=None) -> dict:
    """把 .env 读成字典。空行、注释、没有等号的行都跳过。"""
    cfg = {}
    p = Path(path) if path else ENV_PATH
    if not p.exists():
        return cfg
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        cfg[key.strip()] = value.strip()
    return cfg


def get(key: str, default: str = "", path=None) -> str:
    """取一个配置项：环境变量优先，其次 .env，最后默认值。"""
    value = os.environ.get(key)
    if value is not None:
        return value
    return load_env(path).get(key, default)


# 没配置 MQTT_HOST 时退回公共测试服务器，保证老配置照样能跑
DEFAULT_MQTT_HOST = "broker.emqx.io"


def mqtt_settings(role: str) -> dict:
    """按角色取 MQTT 连接参数。

    role = "device"   设备端（只发自己主题、收自己命令）
    role = "platform" 平台端（读所有设备、发命令）

    两个角色用不同账号，是「最小权限」的落地：
    设备密码泄露也拿不到别的设备数据。
    """
    if role not in ("device", "platform"):
        raise ValueError(f"role 只能是 device 或 platform，收到 {role!r}")

    prefix = "MQTT_DEVICE" if role == "device" else "MQTT_PLATFORM"

    return {
        "host": get("MQTT_HOST", DEFAULT_MQTT_HOST),
        "port": int(get("MQTT_PORT", "1883")),
        "user": get(f"{prefix}_USER", ""),
        "password": get(f"{prefix}_PASSWORD", ""),
    }
