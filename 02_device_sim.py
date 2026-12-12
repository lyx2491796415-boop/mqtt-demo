"""
02_device_sim.py —— 模拟一台真实的物联网设备

持续上报温湿度，直到你按 Ctrl+C 停止。

连接信息从 .env 读（见 .env.example）：
- 没配 MQTT_HOST 时，退回公共服务器 broker.emqx.io
- 配了 MQTT_DEVICE_USER / MQTT_DEVICE_PASSWORD 就用账号连接

用法：
    python 02_device_sim.py
"""

import json
import random
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from threading import Event, Lock

import paho.mqtt.client as mqtt

import command
import mqtt_client
from outbox import Outbox
import topic as topic_mod

DEVICE_ID = "esp32-001"
TOPIC = topic_mod.build_topic(DEVICE_ID)
# 主题和白名单都从 command.py 来，避免两边各写一份、以后改协议对不上
CMD_TOPIC = command.cmd_topic(DEVICE_ID)
ACK_TOPIC = command.ack_topic(DEVICE_ID)
COMMANDS = set(command.ALLOWED_COMMANDS)

INTERVAL = 2          # 上报周期（秒）


def _stamp() -> str:
    """带秒的本地时间戳，方便对照日志定位断网窗口。"""
    return time.strftime("%H:%M:%S")


def main():
    client, settings = mqtt_client.build_client("device", client_id=DEVICE_ID + "-sim")
    seq = 0
    seq_lock = Lock()
    executed = set()
    execution_order = deque()
    outbox = Outbox()
    connected = Event()
    # 每次启动生成一个新的 boot_id：平台据此区分「重复投递」和「设备重启后 seq 归零」
    boot_id = uuid.uuid4().hex[:8]

    def queue_telemetry():
        nonlocal seq
        with seq_lock:
            payload = {
                "device": DEVICE_ID,
                "boot_id": boot_id,
                "temp": round(25 + random.random() * 3, 1),
                "humi": round(60 + random.random() * 5, 1),
                "seq": seq,
                "ts": int(time.time()),
            }
            outbox.add(seq, json.dumps(payload))
            seq += 1
        print(f"[{_stamp()}] 已缓存 boot={payload['boot_id']} seq={payload['seq']}  "
              f"temp={payload['temp']}°C  humi={payload['humi']}%")
        if not connected.is_set():
            print(f"[积压] 当前待发 {outbox.count()} 条")

    def on_message(c, userdata, message):
        nonlocal seq, boot_id
        if message.topic != CMD_TOPIC:
            return
        try:
            data = json.loads(message.payload)
        except (ValueError, RecursionError):
            print("[跳过] 命令不是有效的 JSON")
            return
        if not isinstance(data, dict):
            print("[跳过] 命令必须是 JSON 对象")
            return
        command = data.get("command")
        if not isinstance(command, str) or command not in COMMANDS:
            print("[跳过] 不支持的命令")
            return
        cmd_id = data.get("cmd_id")
        if not isinstance(cmd_id, str) or not cmd_id.strip() or data.get("device_id") != DEVICE_ID:
            print("[跳过] 命令 ID 无效或目标设备不匹配")
            return
        if cmd_id in executed:
            print("[跳过] 重复命令，忽略")
            return

        if command == "reboot":
            with seq_lock:
                print("设备重启中…")
                seq = 0
                # 序号重新从零开始，旧队列仍保留原来的 boot_id。
                boot_id = uuid.uuid4().hex[:8]
            detail = "已重启"
        elif command == "blink":
            print("LED 闪一下")
            detail = "已闪灯"
        else:
            queue_telemetry()
            detail = "已补发一条"

        if len(execution_order) == 100:
            executed.remove(execution_order.popleft())
        execution_order.append(cmd_id)
        executed.add(cmd_id)
        ack = {
            "cmd_id": cmd_id,
            "device_id": DEVICE_ID,
            "status": "ok",
            "detail": detail,
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        c.publish(ACK_TOPIC, json.dumps(ack, ensure_ascii=False), qos=1)

    def on_connect(c, userdata, flags, reason_code, properties):
        if reason_code == 0:
            c.subscribe(CMD_TOPIC, qos=1)
            connected.set()
            print(f"[{_stamp()}] [设备 {DEVICE_ID}] 已连接 {mqtt_client.describe(settings)}")
            print(f"[主题] {TOPIC}")
            print(f"每 {INTERVAL} 秒上报一次，按 Ctrl+C 停止\n")
        else:
            print(f"[{_stamp()}] [失败] 连接被拒，reason_code={reason_code}")

    def on_disconnect(c, userdata, flags, reason_code, properties):
        connected.clear()
        print(f"[{_stamp()}] [断开] reason_code={reason_code}，"
              f"当前待发 {outbox.count()} 条，已保存到本地")

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    next_sample = time.monotonic()
    pending = None
    pending_since = 0.0
    sent = 0
    replaying = False
    ACK_TIMEOUT = 15.0        # 等 PUBACK 的上限，超时就放手重发
    try:
        client.connect_async(settings["host"], settings["port"], keepalive=60)
        client.loop_start()
        while True:
            now = time.monotonic()
            if now >= next_sample:
                queue_telemetry()
                next_sample = now + INTERVAL

            if pending is not None:
                row_id, receipt = pending
                if receipt.is_published():
                    outbox.remove(row_id)
                    pending = None
                    sent += 1
                elif now - pending_since > ACK_TIMEOUT:
                    # PUBACK 一直不来（例如断在半路）。不能无限等，否则整个循环卡死。
                    # 记录留在 outbox 里，下一轮重发；服务端会按 (device, boot, seq) 去重。
                    print(f"[重试] 等待确认超时 {ACK_TIMEOUT:.0f} 秒，稍后重发")
                    pending = None
            if pending is None and connected.is_set() and client.is_connected():
                rows = outbox.peek(1)
                if rows:
                    row = rows[0]
                    receipt = client.publish(TOPIC, row["payload"], qos=1)
                    if receipt.rc == mqtt.MQTT_ERR_SUCCESS:
                        # 等 broker 的 PUBACK 再删，避免进程在发送完成前退出。
                        pending = (row["id"], receipt)
                        pending_since = now
                    if receipt.rc != mqtt.MQTT_ERR_SUCCESS:
                        print(f"[积压] 当前待发 {outbox.count()} 条")
                elif replaying:
                    print(f"[补发完成] 共补发 {sent} 条")
                    replaying = False
                    sent = 0
            if not connected.is_set():
                replaying = True
                sent = 0
            time.sleep(0.02)
    except KeyboardInterrupt:
        print("\n[停止] 设备下线")
    finally:
        client.loop_stop()
        client.disconnect()
        outbox.close()


if __name__ == "__main__":
    main()
