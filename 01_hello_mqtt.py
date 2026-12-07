"""
01_hello_mqtt.py —— 最小可运行的 MQTT 全链路演示

一次运行就能看到完整链路：
    发布(设备)  ->  公共服务器(broker.emqx.io)  ->  订阅(平台)

不用买硬件，不用买服务器。这就是所有物联网项目最底下那根管子。
"""

import json
import random
import time
import uuid

import paho.mqtt.client as mqtt

BROKER = "broker.emqx.io"          # 公共免费测试服务器，全球任何人都能连
PORT = 1883
TOPIC = "iotclass/byf/dev01/telemetry"
CLIENT_ID = "demo-" + uuid.uuid4().hex[:8]   # 随机 ID，避免和别人撞车被踢下线

received = []


def on_connect(client, userdata, flags, reason_code, properties):
    """连上服务器时自动调用"""
    if reason_code == 0:
        print(f"[连接] 已连上 {BROKER}:{PORT}")
        client.subscribe(TOPIC, qos=1)
        print(f"[订阅] {TOPIC}")
    else:
        print(f"[失败] 连接被拒，原因码 {reason_code}")


def on_message(client, userdata, msg):
    """收到消息时自动调用"""
    data = json.loads(msg.payload.decode("utf-8"))
    received.append(data)
    print(f"[收到] temp={data['temp']}°C  humi={data['humi']}%  seq={data['seq']}")


def main():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CLIENT_ID)
    client.on_connect = on_connect
    client.on_message = on_message

    print(f"[启动] 客户端 ID = {CLIENT_ID}")
    client.connect(BROKER, PORT, keepalive=60)
    client.loop_start()          # 后台线程负责收发
    time.sleep(1.5)              # 等连接和订阅完成

    print("\n[发布] 开始发送 5 条模拟传感器数据...\n")
    for i in range(5):
        payload = {
            "temp": round(25 + random.random() * 3, 1),
            "humi": round(60 + random.random() * 5, 1),
            "seq": i,
        }
        client.publish(TOPIC, json.dumps(payload), qos=1)
        print(f"  -> 已发出 seq={i}")
        time.sleep(2)

    time.sleep(1)
    client.loop_stop()
    client.disconnect()

    print(f"\n{'=' * 46}")
    print(f"完成：发出 5 条，收到 {len(received)} 条")
    if len(received) == 5:
        print("链路完全打通 —— 这就是物联网的骨架")
    else:
        print("有丢包，大概率是公共服务器限流，重跑一次即可")
    print("=" * 46)


if __name__ == "__main__":
    main()