r"""04_store_demo.py —— 阶段 1 验收脚本

干三件事：
1. 打开数据库（自动建表）
2. 写 3 条假的遥测数据
3. 查出来打印

运行：
    cd D:\deepseekg工作区\mqtt-demo
    D:\Python314\python.exe 04_store_demo.py

看到 3 行记录就是成功。
"""

import store

conn = store.connect()

store.save(conn, "esp32-001", temp=25.3, humi=61.2, seq=1)
store.save(conn, "esp32-001", temp=25.6, humi=60.8, seq=2)
store.save(conn, "esp32-002", temp=27.1, humi=55.0, seq=1)

print("最近 5 条记录：")
print("-" * 72)
print(f"{'id':>3}  {'device_id':<12} {'ts':<22} {'temp':>6} {'humi':>6} {'seq':>4}")
print("-" * 72)

for row in store.recent(conn, limit=5):
    print(
        f"{row['id']:>3}  {row['device_id']:<12} {row['ts']:<22} "
        f"{row['temp']:>6} {row['humi']:>6} {row['seq']:>4}"
    )

print("-" * 72)
print(f"共 {len(store.recent(conn, limit=100))} 条记录")