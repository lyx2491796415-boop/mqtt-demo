# 架构图

> 这张图用 Mermaid 写成**纯文本**，GitHub 会直接渲染成图。
> 好处：改一行文字图就变、能进 git 版本管理、中文不会乱码。

```mermaid
flowchart LR
    D["虚拟设备<br/>Wokwi ESP32 / Python 模拟"]
    B["MQTT Broker<br/>broker.emqx.io:1883"]
    S["Python 采集服务<br/>03_subscriber.py"]
    DB[("SQLite<br/>telemetry 表")]
    T["离线巡检<br/>超 3 分钟无心跳 = 离线"]
    A["告警推送<br/>Telegram"]
    W["Web 看板<br/>Vue + ECharts"]

    D -->|"MQTT 上报<br/>iotclass/byf/{设备ID}/telemetry"| B
    B -->|"订阅 iotclass/byf/+/telemetry"| S
    S -->|"store.save()"| DB
    DB --> T
    T -.->|"设备离线"| A
    DB --> W

    classDef device fill:#1f6feb,stroke:#1f6feb,color:#fff
    classDef broker fill:#8957e5,stroke:#8957e5,color:#fff
    classDef svc fill:#238636,stroke:#238636,color:#fff
    classDef store fill:#9e6a03,stroke:#9e6a03,color:#fff
    classDef alarm fill:#da3633,stroke:#da3633,color:#fff
    classDef ui fill:#0d419d,stroke:#0d419d,color:#fff

    class D device
    class B broker
    class S svc
    class DB store
    class T svc
    class A alarm
    class W ui
```

## 数据流说明

| 步骤 | 发生什么 | 对应代码 |
|---|---|---|
| 1 | 虚拟设备每 2 秒上报一次温湿度 | `02_device_sim.py` |
| 2 | 消息经 MQTT 服务器转发 | `broker.emqx.io:1883` |
| 3 | 平台端订阅所有设备主题 | `03_subscriber.py` |
| 4 | 解析 JSON、校验主题、写入数据库 | `03_subscriber.py` → `store.save()` |
| 5 | 巡检：超过 3 分钟没消息判离线 | 阶段 2 待做 |
| 6 | 看板展示实时曲线 | 阶段 3 待做 |