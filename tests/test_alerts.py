from contextlib import closing
from datetime import datetime, timedelta, timezone
from importlib import import_module

import pytest

import store

alert = import_module("07_alert")
NOW = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
LAST_SEEN = (NOW - timedelta(seconds=181)).isoformat()


@pytest.fixture
def db(tmp_path):
    with closing(store.connect(tmp_path / "alerts.db")) as conn:
        yield conn


def test_save_alert_fields(db):
    row_id = store.save_alert(db, "a", NOW.isoformat(), LAST_SEEN, 181, 1)
    assert store.recent_alerts(db) == [{
        "id": row_id, "device_id": "a", "alerted_at": NOW.isoformat(),
        "last_seen": LAST_SEEN, "offline_seconds": 181, "pushed": 1,
    }]


def test_filter_alerts(db):
    expected = store.save_alert(db, "a", NOW.isoformat(), LAST_SEEN, 181, 0)
    store.save_alert(db, "b", NOW.isoformat(), LAST_SEEN, 181, 0)
    assert [row["id"] for row in store.recent_alerts(db, "a")] == [expected]


def test_alert_pagination(db):
    ids = []
    for seconds in (1, 4, 0, 2, 3):
        timestamp = (NOW + timedelta(seconds=seconds)).isoformat()
        ids.append(store.save_alert(db, "a", timestamp, LAST_SEEN, 181 + seconds, 0))
    assert [row["id"] for row in store.recent_alerts(db, limit=2, offset=2)] == [ids[3], ids[0]]


def test_count_alerts(db):
    assert store.count_alerts(db) == 0
    for device in ("a", "b", "a"):
        store.save_alert(db, device, NOW.isoformat(), LAST_SEEN, 181, 0)
    assert store.count_alerts(db) == 3
    assert store.count_alerts(db, "a") == 2
    assert store.count_alerts(db, "missing") == 0


def test_two_outages_make_two_alerts(db):
    store.save(db, "a", 25, ts=LAST_SEEN)
    assert alert.check_once(db, now=NOW) == ["a"]
    recovered = NOW + timedelta(seconds=10)
    store.save(db, "a", 25, ts=recovered.isoformat())
    assert alert.check_once(db, now=recovered) == []
    second = recovered + timedelta(seconds=182)
    assert alert.check_once(db, now=second) == ["a"]
    rows = store.recent_alerts(db, "a")
    assert len({row["id"] for row in rows}) == 2
    assert [row["alerted_at"] for row in rows] == [second.isoformat(), NOW.isoformat()]
    assert [row["offline_seconds"] for row in rows] == [182, 181]


@pytest.mark.parametrize(("result", "expected"), [(False, 0), (True, 1), (None, 0)])
def test_alert_push_result(db, result, expected):
    store.save(db, "a", 25, ts=LAST_SEEN)
    notifier = None if result is None else lambda _: result
    assert alert.check_once(db, now=NOW, notifier=notifier) == ["a"]
    assert store.recent_alerts(db)[0]["pushed"] == expected


def test_same_outage_writes_one_alert(db):
    store.save(db, "a", 25, ts=LAST_SEEN)
    assert alert.check_once(db, now=NOW) == ["a"]
    assert alert.check_once(db, now=NOW + timedelta(seconds=30)) == []
    assert store.count_alerts(db, "a") == 1


def test_history_write_failure_rolls_back_and_scan_continues(db, capsys):
    for device in ("a", "b"):
        store.save(db, device, 25, ts=LAST_SEEN)
    db.execute("""
        CREATE TRIGGER reject_alert BEFORE INSERT ON alerts
        WHEN NEW.device_id = 'a'
        BEGIN SELECT RAISE(ABORT, 'test write failure'); END
    """)

    alert.check_once(db, now=NOW)

    assert "告警入库失败" in capsys.readouterr().out
    assert store.count_alerts(db, "a") == 0
    assert store.count_alerts(db, "b") == 1
    assert [row["device_id"] for row in store.offline_devices(db, now=NOW)] == ["a"]
