# -*- coding: utf-8 -*-
from xianyu_cs.orders.shipping import parse_order_item, shipping_policy


def _item(order_id="1001", status="待发货", title="毕业设计源码代做", amount="300"):
    return {
        "commonData": {"orderId": order_id, "orderStatus": status, "itemId": "2001", "inRefund": False},
        "buyerInfoVO": {"userNick": "买家甲", "buyerId": "3001"},
        "priceVO": {"totalPrice": amount},
        "itemInfoVO": {"itemId": "2001", "title": title},
    }


def test_parse_order_item():
    order = parse_order_item(_item())
    assert order["order_id"] == "1001"
    assert order["order_status"] == 2
    assert order["order_status_text"] == "待发货"
    assert order["total_amount"] == 300
    assert order["item_title"] == "毕业设计源码代做"


def test_policy_off_by_default():
    order = parse_order_item(_item())
    allowed, reason = shipping_policy(order, {"enabled": False})
    assert allowed is False
    assert "未开启" in reason


def test_policy_dry_run():
    order = parse_order_item(_item())
    allowed, reason = shipping_policy(order, {"enabled": True, "dry_run": True})
    assert allowed is False
    assert "dry_run" in reason


def test_policy_amount_cap():
    order = parse_order_item(_item(amount="5000"))
    cfg = {"enabled": True, "dry_run": False, "max_amount": 1000, "virtual_keywords": ["源码"]}
    allowed, reason = shipping_policy(order, cfg)
    assert allowed is False
    assert "上限" in reason


def test_policy_keyword_miss():
    order = parse_order_item(_item(title="一台二手显示器"))
    cfg = {"enabled": True, "dry_run": False, "max_amount": 1000, "virtual_keywords": ["源码", "代做"]}
    allowed, reason = shipping_policy(order, cfg)
    assert allowed is False
    assert "关键词" in reason


def test_policy_ok():
    order = parse_order_item(_item(title="毕业设计代做源码"))
    cfg = {"enabled": True, "dry_run": False, "max_amount": 1000, "virtual_keywords": ["源码", "代做"]}
    allowed, reason = shipping_policy(order, cfg)
    assert allowed is True
    assert reason.startswith("符合")


def test_bargain_detect():
    item = _item()
    item["btnList"] = [{"tradeAction": "SKIP_PIN"}]
    order = parse_order_item(item)
    assert order["is_bargain"] is True

def test_parse_order_item_itemVO_title():
    """真实接口返回中标题位于 itemVO.title（订单列表常见结构）。"""
    item = _item()
    item["itemInfoVO"] = {}
    item["itemVO"] = {"itemId": "2001", "title": "接嵌入式单片机软硬件设计"}
    order = parse_order_item(item)
    assert order["item_id"] == "2001"
    assert order["item_title"] == "接嵌入式单片机软硬件设计"

