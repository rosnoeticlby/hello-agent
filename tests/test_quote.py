# -*- coding: utf-8 -*-
from xianyu_cs.agent.quote import apply_addons, build_quote, format_quote


def test_quote_simple_web(kb):
    q = build_quote("做一个简单的静态网站，就一个页面", kb, max_simple_price=500)
    assert q is not None
    assert q.type_id == "web_app"
    assert q.complexity == "简单"
    assert q.price <= q.max_price
    assert q.auto_start is True
    assert "元" in format_quote(q)


def test_quote_complex_system(kb):
    q = build_quote("做一个图书管理系统，带登录、数据库、管理员和用户多角色权限", kb)
    assert q is not None
    assert q.complexity == "中等"
    assert q.auto_start is False
    assert q.price >= q.base_price


def test_quote_mini_program(kb):
    q = build_quote("微信小程序，含商品列表和下单功能", kb)
    assert q is not None
    assert q.type_id == "mini_program"


def test_quote_no_match(kb):
    q = build_quote("今天天气怎么样", kb)
    assert q is None


def test_addons(kb):
    q = build_quote("简单爬虫脚本", kb)
    assert q is not None
    total = apply_addons(q, ["urgent", "explain"], kb)
    assert total == q.price + 100 + 100
