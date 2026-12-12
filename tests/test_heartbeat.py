from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

import store


NOW = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
DEVICE_ID = "esp32-001"


@pytest.fixture
def db(tmp_path):
    with closing(store.connect(tmp_path / "heartbeat.db")) as conn:
        yield conn


def save_heartbeat(db, seconds_ago):
    last_seen = NOW - timedelta(seconds=seconds_ago)
    store.save(db, DEVICE_ID, temp=25.0, ts=last_seen.isoformat())


@pytest.mark.parametrize(
    ("seconds_ago", "expected"),
    [
        (179, []),
        (180, [DEVICE_ID]),
        (181, [DEVICE_ID]),
        (0, []),
        (-1, []),
    ],
    ids=["179-online", "180-offline", "181-offline", "just-reported", "future-heartbeat"],
)
def test_heartbeat_boundary(db, seconds_ago, expected):
    save_heartbeat(db, seconds_ago)
    assert [row["device_id"] for row in store.offline_devices(db, now=NOW)] == expected


def test_empty_devices(db):
    assert store.offline_devices(db, now=NOW) == []


def test_default_threshold_can_be_changed(db, monkeypatch):
    save_heartbeat(db, 10)
    assert store.offline_devices(db, now=NOW) == []

    monkeypatch.setattr(store, "OFFLINE_TIMEOUT_SECONDS", 5)
    assert [row["device_id"] for row in store.offline_devices(db, now=NOW)] == [DEVICE_ID]


def test_alerted_device_is_excluded(db):
    save_heartbeat(db, 181)
    assert [row["device_id"] for row in store.offline_devices(db, now=NOW)] == [DEVICE_ID]

    store.mark_alerted(db, DEVICE_ID, NOW.isoformat())
    assert store.offline_devices(db, now=NOW) == []
