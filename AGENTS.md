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
设备上报 → MQTT(`broker.emqx.io:1883`) → Python 服务 → SQLite(按天分表) → 心跳超时判离线 → 告警 → Web 看板 → 反向控制。

Topic 固定四段：`iotclass/byf/{设备ID}/telemetry`，**顺序不许改**（平台端按此切分）。

## 进度（2026-12-09）

- ✅ 阶段 0：设备上报链路已通
- ✅ 测试：`topic.py` 抽出主题拼装/解析，`tests/test_first.py` 参数化，6 个用例
- ✅ 阶段 1（第一步）：`store.py` 建表 / 写入 / 查询，`04_store_demo.py` 验收通过
- ✅ 测试夹具：`tests/test_store.py` 用 `tmp_path`，共 **10 passed**
- ⬜ 当前任务：把 `03_subscriber.py` 接上 `store.save()` —— MQTT 收到即入库
- ⬜ 之后：阶段 2 心跳超时判断与离线告警 → 阶段 3 看板 + 设备动作 → 阶段 4 测试覆盖核心链路

## 代码约定

- 主题只允许通过 `topic.build_topic()` 生成、`topic.parse_topic()` 解析，不要各处手写字符串
- 数据库只允许通过 `store.connect/save/recent` 读写，不要各处自己拼 SQL
- 测试放 `tests/`，文件名 `test_*.py`；不要写真实数据库文件，用 `tmp_path`
- 验收标准写进 `## 进度` 这一节

## 你怎么做

- 改代码前**先说你要改哪几个文件、为什么**
- 不要重构无关代码，不要引入新依赖
- 不要提交含 Token 的内容；密钥只在 `.env`（已在 `.gitignore`）
- 不确定就说不确定，**不要编造 API 或命令**

## 红线

❌ 买硬件 ❌ 装 MySQL/Selenium/JMeter ❌ 一次性给 20 个文件 ❌ 同时推进多个项目