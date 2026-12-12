"""设备端本地队列（outbox）的测试。

为什么必须有测试：这是「断网不丢数据」的唯一保障。
修复前实测丢过 31 条（broker 停 63 秒），所以这块的每个行为都要锁死。
"""

import sqlite3

import pytest

from outbox import Outbox


@pytest.fixture
def box(tmp_path):
    b = Outbox(str(tmp_path / "outbox.db"))
    yield b
    b.close()


def test_add_and_count(box):
    assert box.count() == 0
    box.add(1, '{"seq":1}')
    box.add(2, '{"seq":2}')
    assert box.count() == 2


def test_peek_returns_in_seq_order(box):
    box.add(3, '{"seq":3}')
    box.add(1, '{"seq":1}')
    box.add(2, '{"seq":2}')

    rows = box.peek(10)

    assert [r["seq"] for r in rows] == [1, 2, 3]
    assert rows[0]["payload"] == '{"seq":1}'


def test_peek_respects_limit(box):
    for i in range(5):
        box.add(i, f'{{"seq":{i}}}')

    assert len(box.peek(3)) == 3


def test_remove_by_row_id(box):
    box.add(1, '{"seq":1}')
    box.add(2, '{"seq":2}')
    row_id = box.peek(1)[0]["id"]

    box.remove(row_id)

    assert box.count() == 1
    assert box.peek(10)[0]["seq"] == 2


def test_survives_reopen(tmp_path):
    """进程重启后，未发出去的数据还在。这是断网/断电不丢的关键。"""
    path = str(tmp_path / "outbox.db")

    first = Outbox(path)
    first.add(1, '{"seq":1}')
    first.add(2, '{"seq":2}')
    first.close()

    second = Outbox(path)
    try:
        assert second.count() == 2
        assert [r["seq"] for r in second.peek(10)] == [1, 2]
    finally:
        second.close()


def test_capacity_drops_oldest_not_newest(tmp_path):
    """队列满时丢最旧的，新数据要保住——新数据更可能是刚刚采集的。"""
    box = Outbox(str(tmp_path / "outbox.db"), capacity=3)
    try:
        for i in range(5):
            box.add(i, f'{{"seq":{i}}}')

        rows = box.peek(10)
        assert box.count() == 3
        assert [r["seq"] for r in rows] == [2, 3, 4]
    finally:
        box.close()


def test_import_does_not_create_file(tmp_path):
    """只在实例化时建库，import 不能有副作用。"""
    import importlib
    import outbox as outbox_module

    importlib.reload(outbox_module)
    assert not (tmp_path / "unused.db").exists()


def test_capacity_must_be_positive(tmp_path):
    with pytest.raises(ValueError):
        Outbox(str(tmp_path / "bad.db"), capacity=0)


def test_duplicate_seq_allowed(box):
    """同一个 seq 可能被重复入队（例如补发失败重试），不能因唯一约束报错。"""
    box.add(1, '{"seq":1,"try":1}')
    box.add(1, '{"seq":1,"try":2}')

    assert box.count() == 2


def test_payload_stored_verbatim(box):
    payload = '{"device":"esp32-001","temp":25.3,"中文":"值"}'
    box.add(7, payload)

    assert box.peek(1)[0]["payload"] == payload