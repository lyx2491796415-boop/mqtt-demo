r"""06_bench.py —— 用真实数据验证「数据库设计要不要改」

不猜，全部实测：
1. 灌 10 万行，带索引 vs 不带索引，写入耗时差多少
2. 查「某设备最近 24 小时」，有索引 vs 无索引，查询耗时差多少
3. ts 存 TEXT vs 存 INTEGER，同样查询谁快、谁占空间小
4. 不开 WAL 时，两个连接同时读写会不会真的报 database is locked

运行：
    cd D:\deepseekg工作区\mqtt-demo
    D:\Python314\python.exe 06_bench.py

注意：会在当前目录生成 .bench.db（已被 .gitignore 挡掉），跑完可以手删。
"""

import os
import sqlite3
import threading
import time
from datetime import datetime, timezone

DB = ".bench.db"
ROWS = 100_000
DAYS = 7
BASE_TS = 1_765_000_000          # 固定的起始时间戳，便于复现

DEVICE_COUNT = 10


def gen_rows(n):
    """造 n 行数据：10 台设备，均匀分布在 7 天里"""
    step = DAYS * 86400 // n
    for i in range(n):
        ts = BASE_TS + i * step
        yield (
            f"dev-{i % DEVICE_COUNT:03d}",
            ts,
            20 + (i % 100) / 10,
            50 + (i % 80) / 10,
            i,
        )


def iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def fresh(conn, name):
    conn.execute(f"DROP TABLE IF EXISTS {name}")


def make_table(conn, name, ts_type):
    fresh(conn, name)
    conn.execute(
        f"""CREATE TABLE {name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            device_id TEXT NOT NULL,
            ts {ts_type} NOT NULL,
            temp REAL, humi REAL, seq INTEGER
        )"""
    )
    conn.commit()


def fill(conn, name, ts_type, n=ROWS, with_index=False):
    rows = [
        (d, iso(ts) if ts_type == "TEXT" else ts, t, h, s)
        for d, ts, t, h, s in gen_rows(n)
    ]
    if with_index:
        conn.execute(f"CREATE INDEX idx_{name} ON {name} (device_id, ts)")
    start = time.perf_counter()
    conn.executemany(
        f"INSERT INTO {name} (device_id, ts, temp, humi, seq) VALUES (?,?,?,?,?)", rows
    )
    conn.commit()
    return time.perf_counter() - start


def timeit(fn, repeat=5):
    best = min(fn() for _ in range(repeat))
    return best


print("=" * 72)
print(f"造数据：{ROWS:,} 行 / {DEVICE_COUNT} 台设备 / {DAYS} 天")
print("=" * 72)

if os.path.exists(DB):
    os.remove(DB)
conn = sqlite3.connect(DB)

# ---------- 1. 写入：带索引 vs 不带索引 ----------
make_table(conn, "t_noidx", "TEXT")
t_no = fill(conn, "t_noidx", "TEXT", with_index=False)

make_table(conn, "t_idx", "TEXT")
t_idx = fill(conn, "t_idx", "TEXT", with_index=True)

print(f"\n[1] 写入 {ROWS:,} 行耗时")
print(f"    无索引：{t_no:6.2f} 秒")
print(f"    有索引：{t_idx:6.2f} 秒   （慢了 {(t_idx / t_no - 1) * 100:+.1f}%）")

# ---------- 2. 查询：有索引 vs 无索引 ----------
start_ts = iso(BASE_TS + DAYS * 86400 - 86400)
end_ts = iso(BASE_TS + DAYS * 86400)

SQL_TEXT = (
    "SELECT * FROM {} WHERE device_id = ? AND ts >= ? AND ts <= ? ORDER BY ts"
)


def q(table):
    def run():
        t0 = time.perf_counter()
        rows = conn.execute(
            SQL_TEXT.format(table), ("dev-000", start_ts, end_ts)
        ).fetchall()
        return time.perf_counter() - t0

    return run


n_rows = len(conn.execute(SQL_TEXT.format("t_idx"), ("dev-000", start_ts, end_ts)).fetchall())
print(f"\n[2] 查「dev-000 最近 24 小时」（命中 {n_rows} 行）")
print(f"    有索引：{timeit(q('t_idx')) * 1000:8.2f} 毫秒")
print(f"    无索引：{timeit(q('t_noidx')) * 1000:8.2f} 毫秒")

# ---------- 3. TEXT vs INTEGER ----------
make_table(conn, "t_int", "INTEGER")
t_int_fill = fill(conn, "t_int", "INTEGER", with_index=True)
start_int = BASE_TS + DAYS * 86400 - 86400
end_int = BASE_TS + DAYS * 86400


def q_int():
    t0 = time.perf_counter()
    conn.execute(
        "SELECT * FROM t_int WHERE device_id=? AND ts>=? AND ts<=? ORDER BY ts",
        ("dev-000", start_int, end_int),
    ).fetchall()
    return time.perf_counter() - t0


print(f"\n[3] ts 存 TEXT vs INTEGER（各 10 万行，都带索引）")
print(f"    写入耗时  TEXT：{t_idx:.2f} 秒   INTEGER：{t_int_fill:.2f} 秒")
print(f"    查询耗时  TEXT：{timeit(q('t_idx')) * 1000:8.2f} 毫秒"
      f"   INTEGER：{timeit(q_int) * 1000:8.2f} 毫秒")

size_text = conn.execute("SELECT COUNT(*) FROM t_idx").fetchone()
conn.commit()


def db_size(name, ts_type, n=200_000):
    """单独建一个库，量文件大小：ts 存 TEXT 和 INTEGER 差多少"""
    path = f".bench_{name}.db"
    if os.path.exists(path):
        os.remove(path)
    c = sqlite3.connect(path)
    make_table(c, "t", ts_type)
    fill(c, "t", ts_type, n=n, with_index=True)
    c.close()
    return os.path.getsize(path)


sz_text = db_size("text", "TEXT")
sz_int = db_size("int", "INTEGER")

print(f"\n[3b] 20 万行、带索引，数据库文件大小")
print(f"    ts=TEXT   ：{sz_text / 1024 / 1024:6.2f} MB")
print(f"    ts=INTEGER：{sz_int / 1024 / 1024:6.2f} MB"
      f"   （省了 {(1 - sz_int / sz_text) * 100:.1f}%）")

# ---------- 4. WAL：不开会怎样 ----------
print(f"\n[4] 并发读写测试（一个连接狂写，另一个同时查）")


def concurrency_test(wal: bool, path=".bench_wal.db"):
    if os.path.exists(path):
        os.remove(path)
    c1 = sqlite3.connect(path, timeout=0.2)
    c1.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v INTEGER)")
    c1.executemany("INSERT INTO t (v) VALUES (?)", [(i,) for i in range(1000)])
    c1.commit()
    if wal:
        c1.execute("PRAGMA journal_mode=WAL")
        c1.commit()

    errors = []

    def writer():
        c = sqlite3.connect(path, timeout=0.2)
        try:
            for i in range(200):
                c.execute("INSERT INTO t (v) VALUES (?)", (i,))
                c.commit()
        except sqlite3.OperationalError as exc:
            errors.append(f"写: {exc}")
        finally:
            c.close()

    def reader():
        c = sqlite3.connect(path, timeout=0.2)
        try:
            for _ in range(200):
                c.execute("SELECT COUNT(*) FROM t").fetchone()
        except sqlite3.OperationalError as exc:
            errors.append(f"读: {exc}")
        finally:
            c.close()

    threads = [threading.Thread(target=writer), threading.Thread(target=reader)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    c1.close()
    return errors


err_default = concurrency_test(wal=False)
err_wal = concurrency_test(wal=True, path=".bench_wal2.db")

print(f"    默认模式报错：{len(err_default)} 次   {err_default[:1]}")
print(f"    WAL 模式报错：{len(err_wal)} 次   {err_wal[:1]}")

conn.close()
print("\n" + "=" * 72)
print("说明：数字会随机器性能浮动，看量级和倍数关系，不要盯小数点。")
print("=" * 72)