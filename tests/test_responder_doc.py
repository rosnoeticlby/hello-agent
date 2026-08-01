# -*- coding: utf-8 -*-
"""文档模式回复测试（mock LLM）。"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from xianyu_cs.agent.responder import ReplyResult, Responder


class FakeLLM:
    def __init__(self):
        self.last_system = ""

    async def chat(self, messages, **kwargs):
        self.last_system = messages[0]["content"]
        return "根据文档，小程序报价 500 元。"


class FakeKB:
    def get_template(self, key, default=""):
        return default

    def match_project_type(self, text):
        return None

    def judge_complexity(self, text):
        return "简单"

    def get_addon(self, addon_id):
        return None


def make_sess(kb_text="小程序报价 500 元起，工期 3 天。"):
    from xianyu_cs.kb.document_kb import DocumentKB

    return SimpleNamespace(account_id="a1", kb=DocumentKB(kb_text) if kb_text else None,
                           status=lambda: {"auto_reply": True})


@pytest.mark.asyncio
async def test_doc_mode_uses_document_context():
    llm = FakeLLM()
    kb = FakeKB()
    r = Responder(kb, llm, SimpleNamespace(
        get=lambda k, d=None: {"agent.auto_reply": True}.get(k, d),
        as_dict=lambda: {},
    ))
    sess = make_sess()
    result = await r.respond(sess, "c1", "p1", "小程序多少钱？", [])
    assert result.text
    assert "500 元" in llm.last_system or "500 元" in result.text


@pytest.mark.asyncio
async def test_no_doc_disables_auto_reply():
    llm = FakeLLM()
    kb = FakeKB()
    r = Responder(kb, llm, SimpleNamespace(get=lambda k, d=None: True, as_dict=lambda: {}))
    sess = make_sess(kb_text="")
    result = await r.respond(sess, "c1", "p1", "你好", [])
    assert result.text == ""
