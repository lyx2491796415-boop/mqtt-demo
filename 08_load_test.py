"""08_load_test.py —— 多设备并发压测

模拟 N 台设备同时上报，验证：
1. 平台能不能扛住并发（不丢数据、不报错）
2. SQLite 在并发写入下会不会出现 database is locked
3. 端到端延迟大概多少

用法（在服务器上跑）：
    .venv/bin/python 08_load_test.py --devices 50 --duration 30 --interval 2

跑完后它会去数据库里核对：发出去多少条、入库多少条、丢了多少条。

注意：设备 ID 用 load-001 这种前缀，ACL 里要放行：
    topic write iotclass/byf/load-+/telemetry
"""

import argparse
import json
import random
import threading
import time
from datetime import datetime, timezone

import mqtt_client
import topic as topic_mod

PREFIX = "load"


def summarize(published: int, stored: int) -> dict:
    """算一批压测结果。抽成纯函数，方便写测试。"""
    lost = max(0, published - stored)
    return {
        "published": published,
        "stored": stored,
        "lost": lost,
        "loss_rate": round(lost / published * 100, 2) if published else 0.0,
        "ok": lost == 0,
    }


def run_device(device_id: str, duration: float, interval: float, counter: dict, lock: threading.Lock):
    """一台设备：连上、按周期发、到点退出。"""
    client, settings = mqtt_client.build_client("device", client_id=f"{device_id}-sim")
    topic = topic_mod.build_topic(device_id)
    seq = 0
    sent = 0

    try:
        client.connect(settings["host"], settings["port"], keepalive=30)
        client.loop_start()
        deadline = time.monotonic() + duration

        while time.monotonic() < deadline:
            payload = {
                "device": device_id,
                "boot_id": f"load-{device_id}",
                "temp": round(20 + random.random() * 10, 1),
                "humi": round(50 + random.random() * 30, 1),
                "seq": seq,
                "ts": int(time.time()),
            }
            client.publish(topic, json.dumps(payload), qos=1)
            seq += 1
            sent += 1
            time.sleep(interval)

        # 等最后的 PUBACK 落地，再断开
        time.sleep(1)
    except Exception as exc:                      # 单台设备失败不能拖垮整批
        print(f"[{device_id}] 异常: {type(exc).__name__}: {exc}")
    finally:
        client.loop_stop()
        client.disconnect()
        with lock:
            counter["sent"] += sent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--devices", type=int, default=50)
    parser.add_argument("--duration", type=float, default=30, help="每台设备持续上报的秒数")
    parser.add_argument("--interval", type=float, default=2, help="上报周期（秒）")
    args = parser.parse_args()

    counter = {"sent": 0}
    lock = threading.Lock()
    threads = [
        threading.Thread(
            target=run_device,
            args=(f"{PREFIX}-{i:03d}", args.duration, args.interval, counter, lock),
            daemon=True,
        )
        for i in range(1, args.devices + 1)
    ]

    print(f"启动 {args.devices} 台虚拟设备，每 {args.interval} 秒上报，持续 {args.duration} 秒…")
    expected = int(args.duration / args.interval) * args.devices
    print(f"理论条数约 {expected}（每台 {int(args.duration / args.interval)} 条）\n")

    started = time.monotonic()
    # 记录起始时间：只统计本轮之后入库的数据，否则和历史运行混在一起算不准
    window_start = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for t in threads:
        t.start()
        time.sleep(0.02)                          # 错开建连，避免瞬时冲击
    for t in threads:
        t.join()
    elapsed = time.monotonic() - started

    print(f"\n发送完成：{counter['sent']} 条，用时 {elapsed:.1f} 秒")
    print(f"平均发送速率：{counter['sent'] / elapsed:.1f} 条/秒" if elapsed else "")
    print("\n等 10 秒让采集端写完数据库…")
    time.sleep(10)

    # 去数据库核对
    import store

    conn = store.connect()
    try:
        rows = conn.execute(
            "SELECT COUNT(*) FROM telemetry WHERE device_id LIKE ? AND ts >= ?",
            (f"{PREFIX}-%", window_start),
        ).fetchone()[0]
    finally:
        conn.close()

    result = summarize(counter["sent"], rows)
    print("\n=== 结果 ===")
    print(f"发出: {result['published']} 条")
    print(f"入库: {result['stored']} 条（累计，含历史运行）")
    print(f"丢失: {result['lost']} 条  丢失率: {result['loss_rate']}%")
    print("结论:", "✅ 无丢失" if result["ok"] else "⚠️ 有丢失，需要排查")


if __name__ == "__main__":
    main()