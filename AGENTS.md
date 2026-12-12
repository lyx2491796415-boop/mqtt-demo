# AGENTS.md

给所有在本仓库工作的 AI 的规则。**完整背景见 `D:\deepseekg工作区\AI协作\00-项目交接书.md`，开始前请先读它。**

## 我是谁

大专生，物联网应用技术专业，**这是我人生第一个完整项目**。
此前只写过单文件脚本，不懂工程惯例。请按「教新手」的语气回答。

## 硬约束

1. **不买硬件**。所有方案必须能在 Windows 11 上纯软件完成（Wokwi 仿真 / Python 模拟）。
2. 命令只给 **PowerShell / cmd**，不要给 Linux bash。
3. **一次只给一步**，每步说清「什么算成功」。
4. 代码给**完整可复制**的版本，不要片段。
5. 术语要解释，说人话，用中文。
6. 不推荐付费课程，不内推。

## 环境（别假设别的版本）

- Windows 11 · Python `D:\Python314\python.exe` 3.14.10
- 已装包：`paho-mqtt 2.2.0`、`pytest 9.2.0`
- 没装：Docker、MySQL、Selenium、Arduino IDE（**不要建议装这些**）
- pip 用清华镜像；路径**一律纯英文**
- PowerShell 会拦 `.ps1`，必要时 `Set-ExecutionPolicy -Scope Process RemoteSigned`

## 项目是什么

**能远程控制的物联网设备监控平台**：
设备上报 → MQTT（**VPS 自建 Mosquitto，账号认证 + ACL**）→ Python 服务 → SQLite（单表 + 索引，已实测不需要分表）→ 心跳超时判离线 → 告警 → Web 看板 → 反向控制。

Topic 固定四段：`iotclass/byf/{设备ID}/telemetry`，**顺序不许改**（平台端按此切分）。

## 进度（2026-12-09）

- ✅ 阶段 0：设备上报链路已通
- ✅ 阶段 1：`store.py` 建表/写入/查询；`03_subscriber.py` 收到即入库；真实 MQTT 数据已验证
- ✅ 测试：14 个用例（主题参数化 / 存储 / 订阅端解析入库）
- ✅ 索引 `(device_id, ts)`，压测见 `06_bench.py` 与 README
- ✅ 文档：README、`docs/architecture.md`（Mermaid 架构图）
- ✅ 阶段 2-A（`723a90d`）：`devices` 表 + `save()` 内 upsert + `offline_devices()`
- ✅ 缺陷修复（`c02ff58`）：非对象 JSON / 身份只认主题 / 入库异常 / 计数诚实，**22 个用例**
- ✅ 阶段 2-B（`cfdd83c`）：巡检 + 告警去重，26 个用例；**已手动验收**（停设备 → 告警一次 → 再跑不重复）
- ✅ 阶段 2-C（`96e366e`）：告警推送到 Telegram（`notify.py`，走代理，失败不影响巡检），33 个用例；**已真机验证**
- ✅ **已部署上线**：RackNerd 1C1G / Ubuntu 24.04 洛杉矶，systemd 两个服务（`iot-collector`、`iot-alert`），`Restart=always` + 开机自启；跨机器链路已实测（本地设备 → MQTT → VPS 入库 → 手机告警）
- ✅ **安全底座**：VPS 自建 Mosquitto（`127.0.0.1:1883`），关匿名、双账号（device/platform）、主题级 ACL
- ✅ **命令下行**（`152175c` + `d6a293e`）：网页按钮 → `POST /api/devices/{id}/command` → MQTT `cmd` → 设备执行 → `ack` → 入库；白名单 + `cmd_id` 防重放 + 回执确认
- ✅ **功能完成**：采集、存储、离线判定、告警、看板、远程控制六项全通，75 个测试
- ✅ **测试专项 1/3：QoS 重复投递去重**（`91766cd` + 迁移修复）
  幂等键 `(device_id, boot_id, seq)`；线上实测两条相同消息 → 一条入库、一条 `[去重]`
- ✅ **线上迁移**：43767 条老数据平滑升级，588 组重复 `(device_id, seq)` 全部保留（按行分配 `legacy-<id>`）
- ⬜ **当前任务：收尾** —— 简历段落、推 Gitee、可选：数据清理（保留 30 天）

## 测试专项结论（面试用，都是实测）

| 测什么 | 修复前 | 修复后 |
|---|---|---|
| **QoS 1 重复投递** | 同一条消息入库两次 | 幂等键 `(device_id, boot_id, seq)`，一条入库一条 `[去重]` |
| **断线 63 秒** | **丢 31 条**（seq 18~48） | **0 丢失**：本地队列攒 32 条，重连后全部补发 |
| **心跳边界** | 只测过 180 秒一种 | 179 在线 / 180 离线 / 181 离线 / 时钟漂移 / 阈值注入 全覆盖 |
| 老库迁移 | 43767 条数据、588 组重复 seq | 按行分配 `legacy-<id>`，一条不丢，唯一索引建成 |

**测试总数：101 个，全绿。**

**三个关键设计决策**：

1. **为什么不能只用 `(device_id, seq)` 去重**：设备重启后 seq 归零，新数据会被误判成重复丢掉。线上实测有 588 组这样的重复，最多一组 9 次。
2. **为什么需要设备端本地队列**：`publish()` 在断开时返回 `MQTT_ERR_NO_CONN` 并直接丢弃，且 paho 内部缓冲行为不稳定（两次实验一次没丢、一次丢 31 条）。必须自己落盘。
3. **为什么等 PUBACK 才出队**：`publish()` 返回成功只代表 paho 接受了请求，不代表 broker 收到了。提前删会丢。

## 命令下行约定

- 命令白名单唯一来源：`command.ALLOWED_COMMANDS`，设备端与后端都从这里取
- **必须先 `save_command` 再 `publish`**：设备毫秒级回执，顺序反了会把 `ok` 覆盖成 `sent`
- 每条命令带 `cmd_id`，设备端去重（最多记 100 条）防重放
- 发送失败标 `failed`，前端不再等回执

## MQTT 连接约定

- 服务器地址、账号一律从 `.env` 的 `MQTT_*` 读取，**代码里不许再写死 broker**
- 设备用 `MQTT_DEVICE_*`，平台用 `MQTT_PLATFORM_*`（最小权限）
- 建客户端统一走 `mqtt_client.build_client(role)`；日志只打印 `host:port（账号 xxx）`，**绝不打印密码**

## 已修复的缺陷（留档，别再犯）

> 这几条由 Codex 审查发现，已在 `c02ff58` 修复。**以后改 `handle_message` 不要退回这些写法。**

- [x] `handle_message()`：`json.loads` 的结果没有校验是不是 dict，收到 `null` / 数组 / 字符串会抛 `AttributeError`
- [x] `handle_message()`：`device` 取自 payload，可被伪造（主题说 A、payload 说 B，数据就存到 B 名下）。**身份只认 `topic.parse_topic()`**
- [x] `handle_message()`：`store.save()` 没捕获 `sqlite3.Error`，入库失败时数据丢失但仍打印「[入库]」
- [x] 计数不诚实：Ctrl+C 时说「已全部写入数据库」，实际可能有失败/跳过

## 代码约定

- 主题只允许通过 `topic.build_topic()` 生成、`topic.parse_topic()` 解析，不要各处手写字符串
- 数据库只允许通过 `store.connect/save/recent` 读写，不要各处自己拼 SQL
- 新增表也放进 `store.py`，跟现有表结构放在一起
- 测试放 `tests/`，文件名 `test_*.py`；不要写真实数据库文件，用 `tmp_path`
- **一次只做一小步，做完停下等验收**，不要顺手把下一阶段也做了
- 验收标准写进 `## 进度` 这一节

## 你怎么做

- 改代码前**先说你要改哪几个文件、为什么**
- 不要重构无关代码，不要引入新依赖
- 不要提交含 Token 的内容；密钥只在 `.env`（已在 `.gitignore`）
- 不确定就说不确定，**不要编造 API 或命令**

## 红线

❌ 买硬件 ❌ 装 MySQL/Selenium/JMeter ❌ 一次性给 20 个文件 ❌ 同时推进多个项目
