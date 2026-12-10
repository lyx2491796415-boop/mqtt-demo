from datetime import datetime, timezone
from importlib import import_module

import store

alert = import_module("07_alert")


def test_same_offline_device_alerts_once(tmp_path, capsys):
    conn = store.connect(str(tmp_path / "test.db"))
    now = datetime(2026, 12, 9, 12, 3, tzinfo=timezone.utc)
    store.save(conn, "esp32-001", 20, ts="2026-12-09T12:00:00+00:00")

    assert alert.check_once(conn, 180, now) == ["esp32-001"]
    assert alert.check_once(conn, 180, now) == []
    assert capsys.readouterr().out.count("[告警]") == 1


def test_recovered_device_can_alert_again(tmp_path):
    conn = store.connect(str(tmp_path / "test.db"))
    first_now = datetime(2026, 12, 9, 12, 3, tzinfo=timezone.utc)
    second_now = datetime(2026, 12, 9, 12, 7, tzinfo=timezone.utc)
    store.save(conn, "esp32-001", 20, ts="2026-12-09T12:00:00+00:00")
    assert alert.check_once(conn, 180, first_now) == ["esp32-001"]
    store.save(conn, "esp32-001", 21, ts="2026-12-09T12:04:00+00:00")
    assert alert.check_once(conn, 180, second_now) == ["esp32-001"]


def test_online_device_does_not_alert(tmp_path):
    conn = store.connect(str(tmp_path / "test.db"))
    now = datetime(2026, 12, 9, 12, 3, tzinfo=timezone.utc)
    store.save(conn, "esp32-001", 20, ts="2026-12-09T12:02:00+00:00")

    assert alert.check_once(conn, 180, now) == []


def test_alert_is_pushed_to_phone_once(tmp_path):
    conn = store.connect(str(tmp_path / "test.db"))
    now = datetime(2026, 12, 9, 12, 3, tzinfo=timezone.utc)
    store.save(conn, "esp32-001", 20, ts="2026-12-09T12:00:00+00:00")
    sent = []

    def fake_notifier(text):
        sent.append(text)
        return True

    alert.check_once(conn, 180, now, notifier=fake_notifier)
    alert.check_once(conn, 180, now, notifier=fake_notifier)

    assert len(sent) == 1
    assert "esp32-001" in sent[0]


def test_push_failure_does_not_break_alerting(tmp_path, capsys):
    conn = store.connect(str(tmp_path / "test.db"))
    now = datetime(2026, 12, 9, 12, 3, tzinfo=timezone.utc)
    store.save(conn, "esp32-001", 20, ts="2026-12-09T12:00:00+00:00")

    result = alert.check_once(conn, 180, now, notifier=lambda text: False)

    assert result == ["esp32-001"]
    assert "推送失败" in capsys.readouterr().out
