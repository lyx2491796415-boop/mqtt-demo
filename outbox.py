"""设备端持久化待发队列。"""

import sqlite3
from datetime import datetime, timezone
from threading import Lock


class Outbox:
    def __init__(self, path="device_outbox.db", capacity=5000):
        if capacity < 1:
            raise ValueError("capacity 必须至少为 1")
        self.capacity = capacity
        self._lock = Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS pending (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                seq INTEGER,
                payload TEXT,
                created_at TEXT
            )
        """)
        self._conn.commit()

    def add(self, seq, payload: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO pending (seq, payload, created_at) VALUES (?, ?, ?)",
                (seq, payload, datetime.now(timezone.utc).isoformat()),
            )
            removed = self._conn.execute(
                "DELETE FROM pending WHERE id IN "
                "(SELECT id FROM pending ORDER BY id LIMIT MAX(0, "
                "(SELECT COUNT(*) FROM pending) - ?))",
                (self.capacity,),
            ).rowcount
        if removed:
            print(f"[警告] 待发队列已满，丢弃最旧的 {removed} 条")

    def peek(self, limit=100) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, seq, payload FROM pending ORDER BY seq, id LIMIT ?",
                (limit,),
            )
            return [dict(row) for row in rows]

    def remove(self, row_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM pending WHERE id = ?", (row_id,))

    def count(self) -> int:
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM pending").fetchone()[0]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
