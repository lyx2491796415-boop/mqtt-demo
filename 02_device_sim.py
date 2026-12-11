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

import mqtt_client
import topic as topic_mod

DEVICE_ID = "esp32-001"
TOPIC = topic_mod.build_topic(DEVICE_ID)

INTERVAL = 2          # 上报周期（秒）


def main():
    client, settings = mqtt_client.build_client("device", client_id=DEVICE_ID + "-sim")

    def on_connect(c, userdata, flags, reason_code, properties):
        if reason_code == 0:
            print(f"[设备 {DEVICE_ID}] 已连接 {mqtt_client.describe(settings)}")
            print(f"[主题] {TOPIC}")
            print(f"每 {INTERVAL} 秒上报一次，按 Ctrl+C 停止\n")
        else:
            print(f"[失败] 连接被拒，reason_code={reason_code}")

    client.on_connect = on_connect
    client.connect(settings["host"], settings["port"], keepalive=60)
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