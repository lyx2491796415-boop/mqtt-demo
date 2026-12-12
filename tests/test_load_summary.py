"""压测结果统计的单元测试。

08_load_test.py 本身要连真实 broker，不能进单测；
但它「怎么算丢失」这段逻辑是纯函数，必须锁住——算错了会得出错误的结论。
"""

from importlib import import_module

load = import_module("08_load_test")


def test_no_loss():
    r = load.summarize(100, 100)
    assert r["lost"] == 0
    assert r["loss_rate"] == 0.0
    assert r["ok"] is True


def test_partial_loss():
    r = load.summarize(100, 73)
    assert r["lost"] == 27
    assert r["loss_rate"] == 27.0
    assert r["ok"] is False


def test_stored_more_than_published_is_not_loss():
    """数据库里多出来的（比如历史数据）不能算成负数丢失。"""
    r = load.summarize(50, 80)
    assert r["lost"] == 0
    assert r["ok"] is True


def test_zero_published_does_not_divide_by_zero():
    r = load.summarize(0, 0)
    assert r["loss_rate"] == 0.0
    assert r["ok"] is True


def test_loss_rate_is_rounded():
    r = load.summarize(300, 299)
    assert r["lost"] == 1
    assert r["loss_rate"] == 0.33