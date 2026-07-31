# -*- coding: utf-8 -*-
from xianyu_cs.agent.intent import (
    INTENT_AFTER_SALE,
    INTENT_BARGAIN,
    INTENT_GREETING,
    INTENT_ORDER,
    INTENT_QUOTE,
    classify,
    extract_price_from_history,
)


def test_greeting():
    intent, _ = classify("在吗")
    assert intent == INTENT_GREETING


def test_bargain():
    intent, _ = classify("能不能便宜一点")
    assert intent == INTENT_BARGAIN


def test_order():
    intent, _ = classify("好，我拍下了，开始做吧")
    assert intent == INTENT_ORDER


def test_after_sale():
    intent, _ = classify("这个程序运行报错了，帮我看看")
    assert intent == INTENT_AFTER_SALE


def test_quote_request():
    intent, _ = classify("帮我做一个超市管理系统，带进货出货和会员功能")
    assert intent == INTENT_QUOTE


def test_extract_price():
    history = [
        {"direction": "out", "content": "Web网站项目，简单难度，报价 300 元，工期 2-3天。"},
    ]
    assert extract_price_from_history(history) == 300
