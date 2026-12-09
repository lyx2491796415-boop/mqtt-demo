"""阶段 2-B：定时巡检离线设备并在控制台告警。"""

import argparse
import time
from datetime import datetime, timezone

import store


def check_once(conn, timeout_seconds=180, now=None):
    """检查一次并告警，返回本次告警的设备列表。"""
    if now is None:
        now = datetime.now(timezone.utc)
    alerts = []
    for device in store.offline_devices(conn, timeout_seconds, now):
        last_seen = datetime.fromisoformat(device["last_seen"])
        elapsed = int((now - last_seen).total_seconds())
        print(
            f"[告警] {now.astimezone().strftime('%H:%M:%S')} 设备 "
            f"{device['device_id']} 已离线 {elapsed} 秒（最后上报 "
            f"{last_seen.astimezone().strftime('%H:%M:%S')}）"
        )
        store.mark_alerted(conn, device["device_id"], now.isoformat(timespec="seconds"))
        alerts.append(device["device_id"])
    return alerts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="只巡检一次")
    args = parser.parse_args()
    conn = store.connect()
    try:
        while True:
            check_once(conn)
            if args.once:
                break
            time.sleep(30)
    except KeyboardInterrupt:
        print("\n[停止] 巡检已停止")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
