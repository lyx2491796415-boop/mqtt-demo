r"""tests/test_notify.py —— 推送模块的测试

重点：测试**不联网、不发真消息**。
用假 opener 冒充 urllib，既快又不会骚扰你的手机。
"""

import io
import json

import notify


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class FakeOpener:
    def __init__(self, payload=None, exc=None):
        self.requests = []
        self.payload = payload if payload is not None else {"ok": True}
        self.exc = exc

    def open(self, req, timeout=None):
        self.requests.append(req)
        if self.exc is not None:
            raise self.exc
        return FakeResponse(json.dumps(self.payload).encode())


def test_load_env_skips_comments_and_blanks(tmp_path):
    p = tmp_path / ".env"
    p.write_text(
        "# 注释\n\nTELEGRAM_BOT_TOKEN=abc123\nTELEGRAM_CHAT_ID=42\n没有等号的行\n",
        encoding="utf-8",
    )

    cfg = notify.load_env(p)

    assert cfg == {"TELEGRAM_BOT_TOKEN": "abc123", "TELEGRAM_CHAT_ID": "42"}


def test_send_posts_text_and_chat_id():
    opener = FakeOpener()

    ok = notify.send("测试消息", token="T0KEN", chat_id="42", cfg={}, opener=opener)

    assert ok is True
    assert len(opener.requests) == 1
    req = opener.requests[0]
    assert "T0KEN" in req.full_url
    body = req.data.decode()
    assert "chat_id=42" in body
    assert "text=" in body


def test_send_without_config_returns_false(capsys):
    ok = notify.send("x", token="", chat_id="", cfg={}, opener=FakeOpener())

    assert ok is False
    assert "没有配置" in capsys.readouterr().out


def test_send_network_error_returns_false(capsys):
    opener = FakeOpener(exc=OSError("connection reset"))

    ok = notify.send("x", token="T0KEN", chat_id="42", cfg={}, opener=opener)

    assert ok is False
    assert "推送失败" in capsys.readouterr().out


def test_send_when_telegram_rejects_returns_false(capsys):
    opener = FakeOpener(payload={"ok": False, "description": "chat not found"})

    ok = notify.send("x", token="T0KEN", chat_id="42", cfg={}, opener=opener)

    assert ok is False
    assert "推送失败" in capsys.readouterr().out