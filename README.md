# 不用硬件的物联网设备监控平台

[![tests](https://github.com/lyx2491796415-boop/mqtt-demo/actions/workflows/tests.yml/badge.svg)](https://github.com/lyx2491796415-boop/mqtt-demo/actions/workflows/tests.yml)

一个纯软件实现的物联网项目：虚拟设备通过 MQTT 上报温湿度，Python 服务接收并落库，
判断设备在线状态，异常时推送到手机，并提供 Web 看板与远程控制。

**为什么做这个**：没有开发板也能练完「设备 → 网络 → 平台 → 数据库 → 告警 → 控制」整条链路，
把 MQTT、SQLite、自动化测试、systemd 部署这些真东西跑一遍。

---

## 项目状态

| 能力 | 状态 |
|---|---|
| 设备上报（MQTT QoS 1） | ✅ |
| 数据落库（SQLite + 复合索引） | ✅ |
| 离线判定（3 分钟无心跳） | ✅ |
| 手机告警（Telegram） | ✅ |
| Web 看板（Vue 3 + ECharts） | ✅ |
| 远程控制（命令下行 + 回执） | ✅ |
| 自建 MQTT（账号 + ACL） | ✅ |
| 云服务器部署（systemd ×5） | ✅ |
| 自动化测试 | **93 个，全绿** |

- 架构图：[docs/architecture.md](docs/architecture.md)（Mermaid，GitHub 直接渲染）
- 90 秒演示脚本：[docs/demo.md](docs/demo.md)

### 截图

**看板**：设备卡片 + 15 分钟曲线。绿色胶囊表示在线，曲线在设备离线的时间段会真实断开。

![看板全页](docs/images/01-dashboard.png)

**远程控制**：点「闪一下灯」，命令经 MQTT 下发，设备执行后回执，页面显示「设备已确认」。

![远程控制回执](docs/images/02-command.png)

**设备离线**：卡片整块变浅红、左侧红条、红色「离线」胶囊；曲线在断线处断开，不伪造连续数据。

![设备离线](docs/images/03-offline.png)

**手机告警**：设备超过 3 分钟没有心跳，服务端主动推送到 Telegram。

![手机告警](docs/images/04-alert.png)

> 截图目录：`docs/images/`

---

## 实测数据（不是估算）

本机 10 万行数据的压测结果（`06_bench.py`）：

| 指标 | 数值 |
|---|---|
| 写入 10 万行（批量事务） | 0.16 秒 |
| 逐条 commit 写入 | **241 条/秒**（需求 0.5 条/秒，余量 480 倍） |
| 查「某设备 24 小时」（有索引） | **0.91 毫秒**（无索引 13.72 毫秒，差 15 倍） |
| ts 存 TEXT vs INTEGER 查询 | 0.95 vs 0.97 毫秒，无差别 |

**结论**：这个量级不需要分表、不需要批量队列、不需要换时序数据库。

## 可靠性验证（线上真实跑过）

| 场景 | 修复前 | 修复后 |
|---|---|---|
| QoS 1 重复投递 | 同一条消息入库两次 | 幂等键 `(device_id, boot_id, seq)`，一条入库一条 `[去重]` |
| broker 停 63 秒 | **丢 31 条**（seq 18~48） | **0 丢失**，本地队列攒 32 条重连后补发 |
| 老库加唯一索引 | 588 组重复 seq，索引建不起来 | 按行分配 `legacy-<id>`，4 万条数据一条不丢 |

---

## 快速开始

需要 Python 3.10+ 和 `paho-mqtt`、`pytest`：

```powershell
pip install paho-mqtt pytest
```

**跑完整链路**（开两个终端）：

```powershell
# 终端 1：平台端，接收并写库
python 03_subscriber.py

# 终端 2：模拟设备，每 2 秒上报一次
python 02_device_sim.py
```

终端 1 会连续打印：

```
[入库] id=1  device=esp32-001  temp=25.3°C  humi=61.2%  seq=0
```

**查看数据库里存了什么**：

```powershell
python 04_store_demo.py
```

---

## 目录结构

```
├── 01_hello_mqtt.py     # 自收自发，一次看完整链路
├── 02_device_sim.py     # 模拟设备，持续上报
├── 03_subscriber.py     # 平台端：接收 + 校验 + 入库
├── 04_store_demo.py     # 查看最近入库的数据
├── 05_explain.py        # 看 SQLite 执行计划（索引有没有生效）
├── 06_bench.py          # 数据库选型压测（10 万行）
├── topic.py             # 主题拼装 / 解析（唯一入口）
├── store.py             # SQLite 读写（建表 / 写入 / 查询）
├── tests/               # 14 个自动化测试
├── docs/architecture.md # 架构图
└── AGENTS.md            # 给协作 AI 的项目规则
```

---

## 数据与存储

**主题规范**（四段，平台端按此切分）：

```
iotclass/byf/esp32-001/telemetry
   ↑      ↑      ↑         ↑
  项目   用户  设备ID    消息类型
```

`+` 是单层通配符：`iotclass/byf/+/telemetry` 匹配所有设备的遥测。

**表结构**：

```sql
CREATE TABLE telemetry (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT    NOT NULL,
    ts        TEXT    NOT NULL,   -- ISO8601
    temp      REAL,
    humi      REAL,
    seq       INTEGER
);
CREATE INDEX idx_device_ts ON telemetry (device_id, ts);
```

**几个决定不是拍脑袋的，是压测过的**（`06_bench.py`，10 万行）：

| 指标 | 实测 |
|---|---|
| 写入 10 万行（单事务批量） | 0.16 秒（带索引 0.19 秒） |
| 逐条 commit 写入 | 241 条/秒 |
| 查「某设备 24 小时」（有索引） | 0.91 毫秒（无索引 13.72 毫秒） |
| ts 存 TEXT vs INTEGER 查询 | 0.95ms vs 0.97ms，无差别 |
| 数据库文件大小（20 万行） | TEXT 21.07MB / INTEGER 12.38MB |

结论：这个量级不需要分表、不需要批量队列，`单表 + 索引` 就够。

---

## 测试

```powershell
python -m pytest -v
```

```
14 passed
```

覆盖三块：

| 文件 | 测什么 |
|---|---|
| `tests/test_first.py` | 主题格式，参数化跑多台设备 + 非法 ID |
| `tests/test_store.py` | 存取正确性，用 `tmp_path` 隔离真实数据库 |
| `tests/test_subscriber.py` | 收到消息的解析与入库，坏 JSON / 坏主题会被跳过 |

测试不连真实 MQTT、不碰真实数据库，所以跑得很快（0.1 秒）。

---

## 关键概念（面试会问）

**QoS 是消息的可靠性等级**

| QoS | 含义 | 用在哪 |
|---|---|---|
| 0 | 最多送一次，可能丢 | 高频、丢了也无所谓的数据 |
| 1 | 至少送一次，可能重复 | 传感器遥测（本项目用的） |
| 2 | 恰好送一次，最慢 | 计费、开关机等不能错的指令 |

> QoS 1 的"可能重复"是真实问题：设备没收到确认会重发，数据库里就会出现重复记录。
> 计划在阶段 4 用 `(device_id, seq)` 唯一约束解决。

---

## MQTT 服务器：自建，带认证和权限隔离

默认配置里 `MQTT_HOST` 留空会走公共测试服务器 `broker.emqx.io`（方便本地练手）。
**线上用的是自建 Mosquitto**，同一个 VPS 上运行，只监听 `127.0.0.1:1883`。

```bash
apt-get install -y mosquitto mosquitto-clients

# 建两个账号：密码交互式输入，不会出现在命令历史里
mosquitto_passwd -c /etc/mosquitto/passwd device
mosquitto_passwd    /etc/mosquitto/passwd platform

# 权限清单：设备只能发自己的数据，平台能读所有设备
cat > /etc/mosquitto/acl <<'EOF'
user device
topic write iotclass/byf/esp32-001/telemetry
topic read  iotclass/byf/esp32-001/cmd
topic write iotclass/byf/esp32-001/ack

user platform
topic read  iotclass/byf/+/telemetry
topic write iotclass/byf/+/cmd
topic read  iotclass/byf/+/ack
EOF

# 关键：allow_anonymous 必须写在 listener 块里才生效（Mosquitto 2.x）
cat > /etc/mosquitto/conf.d/iot.conf <<'EOF'
listener 1883 127.0.0.1
allow_anonymous false
password_file /etc/mosquitto/passwd
acl_file /etc/mosquitto/acl
EOF

chown mosquitto:mosquitto /etc/mosquitto/passwd /etc/mosquitto/acl
chmod 640 /etc/mosquitto/passwd
chmod 700 /etc/mosquitto/acl
systemctl restart mosquitto
```

验证（前者应被拒绝，后者应成功）：

```bash
mosquitto_pub -h 127.0.0.1 -t iotclass/byf/esp32-001/telemetry -m test   # not authorised
mosquitto_pub -h 127.0.0.1 -u device -P '你的密码' -t iotclass/byf/esp32-001/telemetry -m hi
```

**两个坑记下来**：

| 坑 | 现象 | 解决 |
|---|---|---|
| `allow_anonymous false` 写在 listener 之外 | 匿名仍能连上 | 必须写 `listener` 块 |
| ACL 文件权限太宽 | 启动日志警告，未来版本拒绝加载 | `chmod 700` |

---

## 部署到云服务器（7×24 运行）

本项目已实测部署在 1 核 1G 的 Ubuntu 24.04 上（与代理服务共存）。

```bash
# 1. 环境（Ubuntu 24.04 自带 Python 3.12）
apt-get install -y git python3-venv
cd /root && git clone https://github.com/lyx2491796415-boop/mqtt-demo.git
cd mqtt-demo && python3 -m venv .venv && .venv/bin/pip install paho-mqtt fastapi uvicorn

# 2. 配置（Token 只写在服务器上，不进 git）
#    用 printf/read 写 .env，避免编辑器操作失误
#    TELEGRAM_PROXY 留空（境外服务器直连 Telegram）

# 3. 四个 systemd 服务，崩了自动重启、开机自动启动
systemctl enable --now iot-collector iot-alert iot-web iot-device
systemctl is-active iot-collector iot-alert iot-web iot-device   # 期望 4 个 active
```

服务配置要点（完整 unit 见服务器 `/etc/systemd/system/`）：

| 配置 | 作用 |
|---|---|
| `Restart=always` + `RestartSec=5` | 进程崩了 5 秒后自动拉起 |
| `WorkingDirectory=/root/mqtt-demo` | 保证 `telemetry.db` 落在固定位置 |
| `Environment=PYTHONUNBUFFERED=1` | **必须加**，否则日志被缓冲、几小时看不到内容 |
| `StandardOutput=append:.../logs/*.log` | 输出落文件，不依赖 SSH 窗口 |

排查命令：

```bash
systemctl status iot-collector --no-pager
tail -f /root/mqtt-demo/logs/collector.log
journalctl -u iot-collector -n 50 --no-pager
```

### 部署时踩过的坑

| 坑 | 现象 | 解决 |
|---|---|---|
| 本地只 `commit` 没 `push` | 服务器 `git pull` 拿不到新代码，报 `No module named notify` | 改完必须 `git push`，服务器才能拉到 |
| `python3-venv` 没装 | `ensurepip is not available` | `apt-get install -y python3.12-venv` |
| Python 输出被缓冲 | 日志文件长时间为空 | `Environment=PYTHONUNBUFFERED=1` |
| `.env` 拖拽上传失败 | `sed: can't read .env` | 改用 `read -r T` + `printf` 在服务器上生成 |
| Token 截图外泄 | Telegram 返回 `401 Unauthorized` | 用 BotFather `/revoke` 换新，**永远不要把 Token 发出去** |
| 新机器人没 `/start` | `400 chat not found` | 先给机器人发一条消息，它才有资格回你 |

---

## 下一步

1. **阶段 3**：Vue + ECharts 看板，显示实时曲线与设备状态
2. **阶段 4**：MQTT 弱网 / 重连 / 重复投递的测试（`(device_id, seq)` 唯一约束去重）
3. 远程控制：网页下发命令 → 设备执行动作