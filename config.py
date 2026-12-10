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
