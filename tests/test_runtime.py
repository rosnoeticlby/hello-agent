"""AccountSession 单元测试（mock ws/orders/llm）。"""
from __future__ import annotations

import asyncio

import pytest

from xianyu_cs.runtime import AccountSession

ACC = {
    "id": "a1",
    "name": "账号 A",
    "cookie": "unb=a1; _m_h5_tk=t_1",
    "enabled": True,
    "auto_reply": False,
}


def test_session_status_without_doc():
    sess = AccountSession(ACC, on_message=lambda *a: None, on_status=lambda *a: None)
    st = sess.status()
    assert st["account_id"] == "a1"
    assert st["kb_ready"] is False
    assert st["auto_reply"] is False


def test_auto_reply_forced_off_without_kb():
    acc = dict(ACC, auto_reply=True)
    sess = AccountSession(acc, on_message=lambda *a: None, on_status=lambda *a: None)
    assert sess.status()["auto_reply"] is False  # 无文档强制关


def test_auto_reply_on_with_kb():
    acc = dict(ACC, auto_reply=True, kb_text="小程序 500 元起")
    sess = AccountSession(acc, on_message=lambda *a: None, on_status=lambda *a: None)
    st = sess.status()
    assert st["kb_ready"] is True
    assert st["auto_reply"] is True


def test_restart_keeps_instance():
    sess = AccountSession(ACC, on_message=lambda *a: None, on_status=lambda *a: None)
    orig_ws = sess.ws
    sess.update_account(dict(ACC, name="账号 B"))
    assert sess.status()["name"] == "账号 B"
    assert sess.ws is orig_ws  # 仅名字变化不重建


def test_manual_reply_checks_send_result(tmp_storage):
    import asyncio

    from xianyu_cs.storage import recent_messages

    class FakeWs:
        def __init__(self, code):
            self.code = code
            self.sent = []

        async def send_text(self, cid, to_id, text):
            self.sent.append((cid, to_id, text))
            return {"code": self.code}

    sess = AccountSession(ACC, on_message=lambda *a: None, on_status=lambda *a: None)
    sess._ws = FakeWs(503)
    assert asyncio.run(sess.manual_reply("c1", "p1", "hi")) is False
    assert recent_messages("c1", limit=10, account_id="a1") == []

    sess._ws = FakeWs(200)
    assert asyncio.run(sess.manual_reply("c1", "p1", "hi")) is True
    assert recent_messages("c1", limit=10, account_id="a1")[0]["content"] == "hi"


def test_update_account_cookie_rebuilds_components():
    sess = AccountSession(ACC, on_message=lambda *a: None, on_status=lambda *a: None)
    sess._build_ws()
    sess._build_orders()
    old_ws, old_orders = sess.ws, sess.orders
    sess.update_account(dict(ACC, cookie="unb=a1; _m_h5_tk=new_9"))
    assert sess.ws is not old_ws
    assert sess.orders is not old_orders


def test_kb_whitespace_only_is_not_ready():
    sess = AccountSession(dict(ACC, kb_text="   \n  "), on_message=lambda *a: None, on_status=lambda *a: None)
    assert sess.status()["kb_ready"] is False
    assert sess.status()["auto_reply"] is False

def test_kb_loaded_from_disk_when_record_lacks_text(tmp_path, monkeypatch):
    from xianyu_cs import runtime as rt

    monkeypatch.setattr(rt, "KB_DIR", tmp_path / "kbs")
    (tmp_path / "kbs" / "a1").mkdir(parents=True)
    (tmp_path / "kbs" / "a1" / "kb.txt").write_text("小程序 500 元起", encoding="utf-8")
    acc = dict(ACC, kb_name="手册.txt")
    sess = AccountSession(acc, on_message=lambda *a: None, on_status=lambda *a: None)
    assert sess.status()["kb_ready"] is True
    # 热更新（JSON 记录无 kb_text）后仍能磁盘回读
    sess.update_account(dict(acc, name="另一名"))
    assert sess.status()["kb_ready"] is True
