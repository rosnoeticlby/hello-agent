"""报价引擎：类型匹配 + 难度判断 + 价格计算。

价格 = base_price × 难度系数，四舍五入到 50 的倍数；
范围 = [min_price, max_price] 与计算结果取交集，作为议价空间。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from ..kb.loader import KnowledgeBase


@dataclass
class QuoteResult:
    type_id: str
    type_name: str
    complexity: str
    base_price: int
    price: int
    min_price: int
    max_price: int
    days: str
    matched_keywords: List[str] = field(default_factory=list)
    addons: List[str] = field(default_factory=list)
    auto_start: bool = False
    notes: str = ""


def _round_50(value: float) -> int:
    return int(max(50, round(value / 50.0) * 50))


def build_quote(text: str, kb: KnowledgeBase, max_simple_price: int = 500) -> Optional[QuoteResult]:
    """根据需求文本生成报价。无法识别项目类型时返回 None。"""
    ptype = kb.match_project_type(text)
    if not ptype:
        return None

    complexity = kb.judge_complexity(text)
    level = kb.complexity_levels.get(complexity, {})
    multiplier = float(level.get("multiplier", 1.0))
    price = _round_50(float(ptype.get("base_price", 300)) * multiplier)

    min_price = int(ptype.get("min_price", price))
    max_price = int(ptype.get("max_price", price))
    price = max(min(price, max_price), min_price)

    days = (ptype.get("days") or {}).get(complexity, "5-7天")
    auto_start = complexity == "简单" and price <= max_simple_price

    matched = [kw for kw in ptype.get("keywords", []) if kw.lower() in text.lower()]
    return QuoteResult(
        type_id=ptype["id"],
        type_name=ptype["name"],
        complexity=complexity,
        base_price=int(ptype.get("base_price", 300)),
        price=price,
        min_price=min_price,
        max_price=max_price,
        days=days,
        matched_keywords=matched[:6],
        auto_start=auto_start,
        notes=ptype.get("notes", ""),
    )


def apply_addons(quote: QuoteResult, addon_ids: List[str], kb: KnowledgeBase) -> int:
    """按加购项累加价格，返回最终报价。"""
    total = quote.price
    for addon_id in addon_ids:
        addon = kb.get_addon(addon_id)
        if addon:
            total += int(addon.get("price", 0))
            quote.addons.append(f"{addon.get('name', addon_id)}(+{addon.get('price', 0)})")
    return total


def format_quote(quote: QuoteResult, final_price: Optional[int] = None, addon_text: str = "") -> str:
    """生成报价话术。"""
    price = final_price or quote.price
    parts = [
        f"{quote.type_name}项目，{quote.complexity}难度，报价 {price} 元，工期 {quote.days}。"
    ]
    if addon_text:
        parts.append(addon_text)
    parts.append("源码+数据库脚本+说明文档全含，拍下先付一半定金，交付验收后确认收货。")
    return "".join(parts)
