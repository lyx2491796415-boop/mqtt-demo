r"""05_explain.py —— 让数据库交代它打算怎么查

EXPLAIN QUERY PLAN 是 SQLite 的「读心术」：
它不真查数据，只告诉你「我打算怎么查」。

你会看到两种结果：
- SEARCH ... USING INDEX ...   → 走了目录，快
- SCAN ...                     → 一页页翻，慢

运行：
    cd D:\deepseekg工作区\mqtt-demo
    D:\Python314\python.exe 05_explain.py
"""

import store

QUERIES = [
    (
        "查某设备最近的数据（有索引可用）",
        "SELECT * FROM telemetry "
        "WHERE device_id = 'esp32-001' AND ts >= '2026-12-09T00:00:00+00:00'",
    ),
    (
        "查温度大于 25 的记录（没有索引可用）",
        "SELECT * FROM telemetry WHERE temp > 25",
    ),
]

conn = store.connect()

for title, sql in QUERIES:
    print("=" * 72)
    print(title)
    print(sql)
    print("-" * 72)
    for row in conn.execute("EXPLAIN QUERY PLAN " + sql):
        print("   " + row["detail"])
    print()