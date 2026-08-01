# -*- coding: utf-8 -*-
import pytest
from types import SimpleNamespace


@pytest.mark.asyncio
async def test_greeting(kb):
    from xianyu_cs.agent.responder import Responder
    r = Responder(kb)
    sess = SimpleNamespace(kb=kb)
    result = await r.respond(sess, "c1", "peer1", "在吗", [])
    assert "需求" in result.text or "项目" in result.text


@pytest.mark.asyncio
async def test_quote_auto_start(kb):
    from xianyu_cs.agent.responder import Responder
    r = Responder(kb)
    sess = SimpleNamespace(kb=kb)
    result = await r.respond(sess, "c1", "peer1", "帮我写个简单的python爬虫脚本，抓取一个网站的标题", [])
    assert result.text
    actions = {a["type"] for a in result.actions}
    assert "record_quote" in actions
    assert "start_project" in actions


@pytest.mark.asyncio
async def test_quote_no_auto_start_for_complex(kb):
    from xianyu_cs.agent.responder import Responder
    r = Responder(kb)
    sess = SimpleNamespace(kb=kb)
    result = await r.respond(sess, "c1", "peer1", "做一个带登录注册数据库的多功能管理系统", [])
    assert result.text
    assert all(a["type"] != "start_project" for a in result.actions)


@pytest.mark.asyncio
async def test_bargain_flow(kb):
    from xianyu_cs.agent.responder import Responder
    r = Responder(kb)
    sess = SimpleNamespace(kb=kb)
    history = [{"direction": "out", "content": "Web网站项目，简单难度，报价 300 元，工期 2-3天。"}]
    result = await r.respond(sess, "c1", "peer1", "太贵了，便宜点", history)
    assert "元" in result.text
    result2 = await r.respond(sess, "c1", "peer1", "还能再少吗", history)
    assert "底价" in result2.text or "让不了" in result2.text
