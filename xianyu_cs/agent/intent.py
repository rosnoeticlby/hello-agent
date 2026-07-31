"""意图识别：规则优先，LLM 兜底。"""
from __future__ import annotations

from typing import Any, Dict, Tuple

INTENT_GREETING = "greeting"
INTENT_QUOTE = "quote"
INTENT_BARGAIN = "bargain"
INTENT_ORDER = "place_order"
INTENT_AFTER_SALE = "after_sale"
INTENT_URGENT = "urgent"
INTENT_PAYMENT = "payment"
INTENT_SMALLTALK = "smalltalk"

_GREETING = ["在吗", "在不在", "你好", "您好", "hi", "hello", "哈喽", "老板", "客服", "在的"]
_BARGAIN = ["便宜", "优惠", "少点", "打折", "太贵", "降价", "抹零", "能少", "再低", "优惠点", "少一点", "便宜点", "价格高", "贵了", "砍价", "优惠价", "给个优惠", "再少", "少吗"]
_ORDER = ["拍下", "下单", "付款", "成交", "开工", "开做", "开始做", "交定金", "定金", "可以做", "确定要做", "做吧", "就这么定", "约好了", "买了", "已拍", "下单了"]
_AFTER_SALE = ["有问题", "bug", "报错", "不能用", "跑不起来", "修改", "修一下", "坏了", "不对", "错误", "异常", "失败", "打不开", "登录不上"]
_URGENT = ["加急", "很急", "急用", "明天要", "后天要", "截止", "deadline", "尽快", "快点", "加钱", "紧急"]
_PAYMENT = ["怎么付", "怎么付款", "怎么支付", "支持", "转账", "微信付", "支付宝", "链接", "怎么拍", "流程"]
_PROJECT_HINTS = ["毕设", "毕业设计", "课设", "课程设计", "系统", "网站", "网页", "小程序", "爬虫", "脚本", "算法", "仿真", "app", "前端", "后端", "数据库", "管理系统", "商城", "博客", "代做", "代写", "做一个", "写一个", "开发", "实现", "需求"]


def classify(text: str) -> Tuple[str, Dict[str, Any]]:
    """返回 (intent, meta)。"""
    t = (text or "").strip().lower()
    if not t:
        return INTENT_SMALLTALK, {}
    if any(k in t for k in _GREETING) and len(t) <= 8:
        return INTENT_GREETING, {}
    if any(k in t for k in _URGENT):
        return INTENT_URGENT, {}
    if any(k in t for k in _AFTER_SALE):
        return INTENT_AFTER_SALE, {}
    if any(k in t for k in _PAYMENT):
        return INTENT_PAYMENT, {}
    if any(k in t for k in _BARGAIN):
        return INTENT_BARGAIN, {}
    if any(k in t for k in _ORDER):
        return INTENT_ORDER, {}
    if any(k in t for k in _PROJECT_HINTS):
        return INTENT_QUOTE, {}
    if len(t) >= 10 and any(k in t for k in ["需要", "要", "想", "做", "写", "要求", "功能", "页面", "模块", "登录", "管理"]):
        return INTENT_QUOTE, {}
    return INTENT_SMALLTALK, {}


def extract_price_from_history(history: list) -> int:
    """从历史消息中提取机器人报出的价格（用于议价）。"""
    import re
    for item in reversed(history):
        content = str(item.get("content") or item.get("text") or "")
        m = re.search(r"报价\s*([0-9]+(?:\.[0-9]+)?)\s*元", content)
        if m:
            return int(float(m.group(1)))
    return 0
