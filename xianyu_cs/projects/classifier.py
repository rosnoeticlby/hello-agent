"""自动开工资格判断：简单类型 + 价格上限 + 排除大工程信号。"""
from __future__ import annotations

import logging
from typing import Optional, Tuple

from ..config import settings
from ..kb.loader import KnowledgeBase
from ..agent.quote import QuoteResult, build_quote

logger = logging.getLogger(__name__)

_EXCLUDE_KEYWORDS = [
    "论文", "报告", "开题", "部署", "服务器", "上线", "高并发", "多模块",
    "图片素材", "设计稿", "美工", "UI设计", "需要素材", "配图",
]


def can_auto_start(text: str, kb: KnowledgeBase) -> Tuple[bool, Optional[QuoteResult], str]:
    """判断需求是否可由系统直接开工。

    Returns: (allowed: bool, quote: Optional[QuoteResult], reason: str)
    """
    cfg = settings.get("projects", {})
    if not cfg.get("auto_start_simple"):
        return False, None, "auto_start_simple 未开启"
    if any(kw in text for kw in _EXCLUDE_KEYWORDS):
        return False, None, f"命中排除词: {next(kw for kw in _EXCLUDE_KEYWORDS if kw in text)}"
    quote = build_quote(text, kb, int(cfg.get("max_simple_price", 500)))
    if quote is None:
        return False, None, "无法识别项目类型"
    if not quote.auto_start:
        return False, quote, f"复杂度 {quote.complexity} 超出自动开工范围"
    return True, quote, "符合自动开工条件"
