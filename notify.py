r"""notify.py —— 把一句话推送到手机（Telegram）

读 .env 里的配置，发一个 HTTPS 请求给 Telegram，Telegram 负责推到你手机。

三个设计要点：
1. 配置从 .env 读，不写死在代码里（Token 不能进 git）
2. 支持代理：国内直连 Telegram 常常被掐断，走代理才稳
3. 任何失败都不抛异常，只返回 False —— 推送失败不能把巡检进程带崩
"""

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ENV_PATH = Path(__file__).with_name(".env")
API_URL = "https://api.telegram.org/bot{token}/sendMessage"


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


def is_configured(cfg=None) -> bool:
    """Token 和 chat_id 都填了才算配置好。"""
    cfg = cfg if cfg is not None else load_env()
    return bool(cfg.get("TELEGRAM_BOT_TOKEN")) and bool(cfg.get("TELEGRAM_CHAT_ID"))


def send(text, token=None, chat_id=None, proxy=None, cfg=None, timeout=10, opener=None) -> bool:
    """发一条消息。成功 True，失败 False（不抛异常）。

    token/chat_id/proxy 传 None = 从 .env 读；传空字符串 = 明确表示没有。
    这个区分很重要：否则测试想测「没配置」时，会悄悄读到真实配置、真的发出消息。

    cfg / opener 是给测试用的注入点，让测试完全不联网。
    """
    cfg = load_env() if cfg is None else cfg
    token = cfg.get("TELEGRAM_BOT_TOKEN", "") if token is None else token
    chat_id = cfg.get("TELEGRAM_CHAT_ID", "") if chat_id is None else chat_id
    proxy = cfg.get("TELEGRAM_PROXY", "") if proxy is None else proxy

    if not token or not chat_id:
        print("[推送跳过] 没有配置 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID")
        return False

    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(
        API_URL.format(token=token),
        data=data,
        method="POST",
    )

    try:
        if opener is None:
            handlers = []
            if proxy:
                handlers.append(urllib.request.ProxyHandler({"https": proxy, "http": proxy}))
            opener = urllib.request.build_opener(*handlers)
        with opener.open(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        print(f"[推送失败] Telegram 返回 {exc.code}: {exc.read()[:120]!r}")
        return False
    except Exception as exc:              # 网络断开、超时、解析失败都兜住
        print(f"[推送失败] {type(exc).__name__}: {exc}")
        return False

    if not body.get("ok"):
        print(f"[推送失败] Telegram 拒绝了这条消息: {body}")
        return False
    return True


def make_notifier():
    """返回一个只接收文本的推送函数；没配置就返回 None。

    这样调用方不用关心代理、token 这些细节。
    """
    cfg = load_env()
    if not is_configured(cfg):
        return None
    proxy = cfg.get("TELEGRAM_PROXY", "")

    def notifier(text):
        return send(text, cfg=cfg, proxy=proxy)

    return notifier
