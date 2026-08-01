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
