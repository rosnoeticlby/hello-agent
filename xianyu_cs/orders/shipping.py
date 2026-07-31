"""自动确认发货策略与订单解析。

安全设计（重要）：
- 默认 dry_run=True：只记录审计，不真正调用发货接口
- 默认 enabled=False：需在 config.yaml 显式开启
- 仅处理金额 ≤ max_amount 且商品标题命中虚拟关键词的订单
- 小刀订单走免拼发货接口；已发货视为幂等成功
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

ORDER_STATUS_TEXT = {
    0: "待付款",
    1: "已付款",
    2: "待发货",
    3: "已发货",
    4: "交易成功",
    5: "交易关闭",
}


def map_order_status(raw_status: Any, in_refund: bool = False) -> int:
    if in_refund:
        return 2
    text = str(raw_status or "")
    table = {
        "待付款": 0, "已付款": 1, "待发货": 2, "已发货": 3,
        "交易成功": 4, "交易关闭": 5, "退款中": 2, "退款成功": 5,
        "已退款": 5, "退款关闭": 5,
    }
    return table.get(text, 1)


def detect_bargain(item: Dict[str, Any]) -> bool:
    """检测是否为小刀订单：btnList 中存在 tradeAction=SKIP_PIN。"""

    def search(obj: Any) -> bool:
        if isinstance(obj, dict):
            btn_list = obj.get("btnList")
            if isinstance(btn_list, list):
                for btn in btn_list:
                    if isinstance(btn, dict) and btn.get("tradeAction") == "SKIP_PIN":
                        return True
            return any(search(v) for v in obj.values())
        if isinstance(obj, list):
            return any(search(v) for v in obj)
        return False

    return search(item)


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_order_item(item: Dict[str, Any], role: str = "sold") -> Optional[Dict[str, Any]]:
    """解析 mtop 订单列表中的单条订单 → 存储结构。

    role: 订单方向（默认 sold=我卖出的），防御性保留供过滤使用。
    """
    if not isinstance(item, dict):
        return None
    common = item.get("commonData") if isinstance(item.get("commonData"), dict) else {}
    buyer_info = item.get("buyerInfoVO") if isinstance(item.get("buyerInfoVO"), dict) else {}
    price_vo = item.get("priceVO") if isinstance(item.get("priceVO"), dict) else {}
    item_info = item.get("itemInfoVO") if isinstance(item.get("itemInfoVO"), dict) else {}
    item_vo = item.get("itemVO") if isinstance(item.get("itemVO"), dict) else {}
    item_buy_info = common.get("itemBuyInfo") if isinstance(common.get("itemBuyInfo"), dict) else {}

    order_id = _text(common.get("orderId"))
    if not order_id:
        return None

    status = map_order_status(common.get("orderStatus"), bool(common.get("inRefund")))
    item_id = _text(
        common.get("itemId") or item_info.get("itemId") or item_vo.get("itemId") or item_buy_info.get("itemId")
    )
    item_title = _text(
        item.get("itemTitle")
        or common.get("itemTitle")
        or item_info.get("title")
        or item_vo.get("title")
        or item_buy_info.get("title")
    ) or f"商品 {item_id}"
    total = _safe_float(price_vo.get("totalPrice")) or _safe_float(price_vo.get("auctionPrice"))

    return {
        "order_id": order_id,
        "role": role,
        "order_status": status,
        "order_status_text": ORDER_STATUS_TEXT.get(status, str(status)),
        "total_amount": total,
        "buyer_name": _text(buyer_info.get("userNick") or buyer_info.get("name")),
        "buyer_id": _text(buyer_info.get("buyerId")),
        "item_id": item_id,
        "item_title": item_title,
        "is_bargain": detect_bargain(item),
    }


def shipping_policy(order: Dict[str, Any], cfg: Dict[str, Any]) -> tuple:
    """判断订单是否允许自动确认发货。

    Returns: (allowed: bool, reason: str)
    """
    if not cfg.get("enabled"):
        return False, "auto_confirm_shipment 未开启"
    if cfg.get("dry_run"):
        return False, "dry_run 模式，仅记录不发货"
    if order.get("order_status") != 2:
        return False, f"订单状态非待发货: {order.get('order_status_text')}"
    amount = _safe_float(order.get("total_amount"))
    if amount > float(cfg.get("max_amount", 1000)):
        return False, f"金额 {amount} 超过上限 {cfg.get('max_amount')}"
    title = str(order.get("item_title") or "")
    keywords = cfg.get("virtual_keywords", [])
    if not any(kw in title for kw in keywords):
        return False, f"商品标题未命中虚拟关键词: {title[:50]}"
    return True, "符合自动发货条件"
