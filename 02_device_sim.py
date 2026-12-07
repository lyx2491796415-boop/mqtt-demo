"""
02_device_sim.py —— 模拟一台真实的物联网设备

持续上报温湿度，直到你按 Ctrl+C 停止。
这就是项目 2「Python 设备模拟器」的最小版本：
以后要做 50 台并发、断线重连、QoS 对比，都是在这个骨架上加。

用法：
    python 02_device_sim.py
"""

import json
import random
import time
import uuid

import paho.mqtt.client as mqtt

BROKER = "broker.emqx.io"
PORT = 1883
DEVICE_ID = "esp32-001"
TOPIC = f"iotclass/byf/{DEVICE_ID}/telemetry"
CLIENT_ID = DEVICE_ID + "-" + uuid.uuid4().hex[:6]

INTERVAL = 2          # 上报周期（秒）


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        print(f"[设备 {DEVICE_ID}] 上线成功，每 {INTERVAL} 秒上报一次")
        print(f"[主题] {TOPIC}")
        print("按 Ctrl+C 停止\n")
    else:
        print(f"[失败] {reason_code}")


def main():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CLIENT_ID)
    client.on_connect = on_connect
    client.connect(BROKER, PORT, keepalive=60)
    client.loop_start()
    time.sleep(1)

    seq = 0
    try:
        while True:
            payload = {
                "device": DEVICE_ID,
                "temp": round(25 + random.random() * 3, 1),
                "humi": round(60 + random.random() * 5, 1),
                "seq": seq,
                "ts": int(time.time()),
            }
            client.publish(TOPIC, json.dumps(payload), qos=1)
            print(f"[{time.strftime('%H:%M:%S')}] 上报 seq={seq}  "
                  f"temp={payload['temp']}°C  humi={payload['humi']}%")
            seq += 1
            time.sleep(INTERVAL)
    except KeyboardInterrupt:
        print("\n[停止] 设备下线")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()