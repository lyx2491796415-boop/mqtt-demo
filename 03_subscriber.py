"""
03_subscriber.py —— 平台端：接收设备数据并写入数据库

单独开一个窗口跑它，再开另一个窗口跑 02_device_sim.py，
你会看到：一个窗口在发，另一个窗口在收，而且**每条都存进了数据库**。

跑完后关掉两个窗口，再跑 04_store_demo.py，能看到数据还在。

按 Ctrl+C 停止。

用法：
    python 03_subscriber.py
"""

import json
import sqlite3
import time

import command
import mqtt_client
import store
import topic

TOPIC = "iotclass/byf/+/telemetry"     # 加号是通配符：订阅所有设备的遥测
TOPIC_ACK = "iotclass/byf/+/ack"       # 设备对下行命令的回执
CLIENT_ID = "platform-sub"

_connected_desc = ""      # 连接成功后打印用，不含密码

received_count = 0
saved_count = 0
skipped_count = 0
conn = None          # 数据库连接，在 main() 里创建


def handle_message(conn, topic_str: str, payload: bytes):
    """把一条消息落库。成功返回记录 id，不合规返回 None。

    为什么单独抽成函数：这样测试可以直接调用它，
    不用真的连 MQTT 服务器——测起来快、也不受网络影响。
    """
    try:
        data = json.loads(payload.decode("utf-8"))
    except Exception:
        print(f"[跳过] 不是合法 JSON: {payload[:60]!r}")
        return None

    if not isinstance(data, dict):
        print(f"[跳过] JSON 顶层必须是对象，实际是 {type(data).__name__}")
        return None

    try:
        info = topic.parse_topic(topic_str)
    except ValueError as exc:
        print(f"[跳过] 主题不合规: {exc}")
        return None

    # payload 是不可信输入，主题是 MQTT 连接层带出来的设备身份。
    device = info["device_id"]
    if "device" in data and data["device"] != device:
        print(f"[跳过] 设备身份不一致: 主题={topic_str}  "
              f"payload device={data['device']!r}  主题设备={device!r}")
        return None

    # boot_id 标识「这台设备的这一次启动」。设备重启后 seq 会从 0 重来，
    # 靠 boot_id 才能区分「重复投递」和「重启后的新数据」。
    boot_id = data.get("boot_id")
    if not isinstance(boot_id, str):
        boot_id = ""

    try:
        row_id = store.save(
            conn,
            device,
            temp=data.get("temp"),
            humi=data.get("humi"),
            seq=data.get("seq"),
            boot_id=boot_id,
        )
    except sqlite3.Error as exc:
        print(f"[失败] 入库异常: {exc}  原始主题={topic_str}")
        return None

    if row_id is None:
        print(f"[去重] seq={data.get('seq')} 已存过（boot={boot_id or '-'}），跳过")
        return None

    print(f"[入库] id={row_id}  device={device}  "
          f"temp={data.get('temp')}°C  humi={data.get('humi')}%  seq={data.get('seq')}")
    return row_id


def handle_ack(conn, payload: bytes):
    """处理设备回执：找到对应命令并更新状态。"""
    ack = command.parse_ack(payload)
    if ack is None:
        print(f"[跳过] 回执格式不对: {payload[:60]!r}")
        return None
    ok = store.record_ack(conn, ack)
    if ok:
        print(f"[回执] {ack['cmd_id']}  {ack['status']}  {ack['detail']}")
    else:
        print(f"[跳过] 未知命令的回执: {ack['cmd_id']}")
    return ack


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        print(f"[{_stamp()}] [平台] 已连接 {_connected_desc}")
        client.subscribe(TOPIC, qos=1)
        client.subscribe(TOPIC_ACK, qos=1)
        print(f"[订阅] {TOPIC}")
        print(f"[订阅] {TOPIC_ACK}")
        print("等待设备上报... (Ctrl+C 停止)\n")
    else:
        print(f"[{_stamp()}] [失败] 连接被拒，reason_code={reason_code}")


def on_disconnect(client, userdata, flags, reason_code, properties):
    # 断线日志：断网测试时用来证明「真的断过、断了多久」
    print(f"[{_stamp()}] [断开] reason_code={reason_code}，等待自动重连")


def _stamp() -> str:
    return time.strftime("%H:%M:%S")


def on_message(client, userdata, msg):
    global received_count, saved_count, skipped_count
    if msg.topic.endswith("/ack"):
        handle_ack(conn, msg.payload)
        return

    received_count += 1
    if handle_message(conn, msg.topic, msg.payload) is None:
        skipped_count += 1
    else:
        saved_count += 1


def main():
    global conn, _connected_desc
    conn = store.connect()

    client, settings = mqtt_client.build_client("platform", client_id=CLIENT_ID)
    _connected_desc = mqtt_client.describe(settings)

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.connect(settings["host"], settings["port"], keepalive=60)

    try:
        client.loop_forever()      # 阻塞在这里，一直收
    except KeyboardInterrupt:
        print(f"\n[停止] 共收到 {received_count} 条消息，"
              f"入库 {saved_count} 条，跳过 {skipped_count} 条")
    finally:
        client.disconnect()
        conn.close()


if __name__ == "__main__":
    main()
