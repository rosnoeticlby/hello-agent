# -*- coding: utf-8 -*-
"""文档模式回复测试（mock LLM）。"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from xianyu_cs.agent.responder import Responder


class FakeLLM:
    def __init__(self):
        self.last_system = ""

    async def chat(self, messages, **kwargs):
        self.last_system = messages[0]["content"]
        return '根据文档，小程序报价 500 元。'


class FakeKB:
    def get_template(self, key, default=""):
        return default

    def match_project_type(self, text):
        return None

    def judge_complexity(self, text):
        return '简单'

    def get_addon(self, addon_id):
        return None

    faq = []
    complexity_levels = {"简单": {"multiplier": 1.0}}


class FakeQuoteKB(FakeKB):
    def match_project_type(self, text):
        return {
            "id": "xcx",
            "name": "小程序",
            "base_price": 300,
            "min_price": 200,
            "max_price": 800,
            "days": {"简单": "3天"},
            "keywords": ["小程序"],
            "notes": "",
        }


def make_sess(kb_text='小程序报价 500 元起，工期 3 天。'):
    from xianyu_cs.kb.document_kb import DocumentKB

    return SimpleNamespace(account_id="a1", kb=DocumentKB(kb_text) if kb_text else None,
                           status=lambda: {"auto_reply": True})


def make_responder(kb=None, llm=None):
    from xianyu_cs.config import settings

    return Responder(kb or FakeKB(), llm or FakeLLM(), settings)


@pytest.mark.asyncio
async def test_doc_mode_uses_document_context():
    llm = FakeLLM()
    r = make_responder(llm=llm)
    sess = make_sess()
    result = await r.respond(sess, "c1", "p1", '小程序多少钱？', [])
    assert result.text
    assert "500 元" in llm.last_system


@pytest.mark.asyncio
async def test_no_doc_disables_auto_reply():
    r = make_responder()
    sess = make_sess(kb_text="")
    result = await r.respond(sess, "c1", "p1", '你好', [])
    assert result.text == ""


@pytest.mark.asyncio
async def test_punctuation_only_doc_disables_auto_reply():
    r = make_responder()
    sess = make_sess(kb_text="---===---")
    result = await r.respond(sess, "c1", "p1", '小程序多少钱？', [])
    assert result.text == ""
    assert result.actions == []


@pytest.mark.asyncio
async def test_doc_mode_quote_keeps_actions():
    llm = FakeLLM()
    r = make_responder(kb=FakeQuoteKB(), llm=llm)
    sess = make_sess()
    result = await r.respond(sess, "c1", "p1", '小程序多少钱？', [])
    assert result.text == '根据文档，小程序报价 500 元。'
    types = {a["type"] for a in result.actions}
    assert "record_quote" in types
    assert "start_project" in types
    record = next(a for a in result.actions if a["type"] == "record_quote")
    assert record["quote"]["price"] == 500


@pytest.mark.asyncio
async def test_doc_mode_after_sale_uses_context():
    llm = FakeLLM()
    r = make_responder(llm=llm)
    sess = make_sess()
    result = await r.respond(sess, "c1", "p1", '软件打不开报错了怎么办', [])
    assert result.text
    assert '---手册---' in llm.last_system


@pytest.mark.asyncio
async def test_doc_mode_smalltalk_uses_context():
    llm = FakeLLM()
    r = make_responder(llm=llm)
    sess = make_sess()
    result = await r.respond(sess, "c1", "p1", '随便聊聊今天天气', [])
    assert result.text
    assert '---手册---' in llm.last_system
