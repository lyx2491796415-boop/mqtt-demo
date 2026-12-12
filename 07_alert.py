r"""07_alert.py —— 阶段 2-C：巡检离线设备，控制台告警 + 推送到手机

用法：
    python 07_alert.py           # 每 30 秒巡检一次
    python 07_alert.py --once    # 只巡检一次（手动验收用）

配置：把 Token 和 chat_id 写进 .env（已被 .gitignore 忽略）
"""

import argparse
import sqlite3
import time
from datetime import datetime, timezone

import notify
import store

CHECK_INTERVAL = 30


def format_alert(device, now, last_seen) -> str:
    """拼一条告警文案。控制台和手机用的是同一句，不会对不上。"""
    elapsed = int((now - last_seen).total_seconds())
    return (
        f"[告警] {now.astimezone().strftime('%H:%M:%S')} 设备 "
        f"{device['device_id']} 已离线 {elapsed} 秒（最后上报 "
        f"{last_seen.astimezone().strftime('%H:%M:%S')}）"
    )


def check_once(conn, timeout_seconds=None, now=None, notifier=None):
    """检查一次并告警，返回本次告警的设备 ID 列表。

    notifier：一个接收文本、返回 bool 的函数。传 None 就只打印。
    推送失败不影响告警记录，也不会让巡检循环挂掉。
    """
    if now is None:
        now = datetime.now(timezone.utc)

    alerts = []
    for device in store.offline_devices(conn, timeout_seconds, now):
        last_seen = datetime.fromisoformat(device["last_seen"])
        line = format_alert(device, now, last_seen)

        print(line)
        pushed = notifier is not None and notifier(line) is True
        if notifier is not None and not pushed:
            print("[推送失败] 控制台已记录，本条不再重试")

        try:
            store.record_offline_alert(
                conn, device["device_id"], now.astimezone(timezone.utc).isoformat(timespec="seconds"),
                device["last_seen"], int((now - last_seen).total_seconds()), int(pushed),
            )
        except sqlite3.Error as exc:
            print(f"[告警入库失败] 设备 {device['device_id']}：{exc}，下轮巡检再试")
        alerts.append(device["device_id"])

    return alerts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="只巡检一次")
    args = parser.parse_args()

    notifier = notify.make_notifier()
    if notifier is None:
        print("[提示] 没配置 Telegram，本次只打印到控制台")

    conn = store.connect()
    try:
        while True:
            check_once(conn, notifier=notifier)
            if args.once:
                break
            time.sleep(CHECK_INTERVAL)
    except KeyboardInterrupt:
        print("\n[停止] 巡检已停止")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
