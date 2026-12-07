"""
03_subscriber.py —— 模拟「平台端」接收设备数据

单独开一个窗口跑它，再开另一个窗口跑 02_device_sim.py，
你就能看到：一个窗口在发，另一个窗口在收。

这就是「设备」和「平台」分离的真正样子。
按 Ctrl+C 停止。

用法：
    python 03_subscriber.py
"""

import json
import time

import paho.mqtt.client as mqtt

BROKER = "broker.emqx.io"
PORT = 1883
TOPIC = "iotclass/byf/+/telemetry"     # 加号是通配符：订阅所有设备的遥测
CLIENT_ID = "platform-sub"

count = 0


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        print(f"[平台] 已连接 {BROKER}:{PORT}")
        client.subscribe(TOPIC, qos=1)
        print(f"[订阅] {TOPIC}")
        print("等待设备上报... (Ctrl+C 停止)\n")
    else:
        print(f"[失败] {reason_code}")


def on_message(client, userdata, msg):
    global count
    count += 1
    try:
        d = json.loads(msg.payload.decode("utf-8"))
    except Exception:
        print(f"[收到] 非 JSON 消息: {msg.payload[:60]}")
        return

    device = d.get("device", "?")
    print(f"[{count:03d}] {time.strftime('%H:%M:%S')}  来自 {device:<10} "
          f"temp={d.get('temp')}°C  humi={d.get('humi')}%  seq={d.get('seq')}")
    print(f"        原始主题: {msg.topic}")


def main():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CLIENT_ID)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(BROKER, PORT, keepalive=60)

    try:
        client.loop_forever()      # 阻塞在这里，一直收
    except KeyboardInterrupt:
        print(f"\n[停止] 共收到 {count} 条消息")
    finally:
        client.disconnect()


if __name__ == "__main__":
    main()