"""回复编排：根据意图生成回复，并产出可执行动作（如自动开工）。

respond() 返回 ReplyResult(text, actions)：
- text: 发送给买家的回复（可为空，表示不回复）
- actions: 交给上层执行的动作列表，例如
  {"type": "start_project", "quote": {...}, "peer_id": ...}
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Dict, List, Optional

if TYPE_CHECKING:
    from ..kb.document_kb import DocumentKB

from ..config import Settings
from ..kb.loader import KnowledgeBase
from .intent import (
    INTENT_AFTER_SALE,
    INTENT_BARGAIN,
    INTENT_GREETING,
    INTENT_ORDER,
    INTENT_PAYMENT,
    INTENT_QUOTE,
    INTENT_SMALLTALK,
    INTENT_URGENT,
    classify,
    extract_price_from_history,
)
from .llm import LLMClient
from .quote import build_quote, format_quote

logger = logging.getLogger(__name__)

SELLER_SYSTEM_PROMPT = (
    "你是一个闲鱼卖家，卖计算机毕设/课程设计代做服务。"
    "你说话简短直接，像真人一样，每条只回1-2句，不要长篇大论，不要用表情符号。"
    "涉及价格、工期直接说数字。不要自称AI或机器人。"
)


@dataclass
class ReplyResult:
    text: str = ""
    actions: List[Dict[str, Any]] = field(default_factory=list)


def _extract_price(text: str) -> Optional[int]:
    """从文本中提取第一个 “N 元” 价格。"""
    m = re.search(r"(\d+)\s*元", text or "")
    return int(m.group(1)) if m else None


class Responder:
    def __init__(self, kb: KnowledgeBase, llm: Optional[LLMClient] = None, cfg: Optional[Settings] = None):
        self.kb = kb
        self.llm = llm
        from ..config import settings as _default_cfg
        self.cfg = cfg or _default_cfg
        self._bargain_state: Dict[str, int] = {}  # cid -> 已让价次数

    async def respond(self, sess, cid: str, peer_id: str, text: str, history: List[Dict[str, Any]]) -> ReplyResult:
        doc_kb = getattr(sess, "kb", None)
        if doc_kb is None or not getattr(doc_kb, "ready", True):
            return ReplyResult()  # 无文档或文档无有效内容：自动回复禁用（调用方跳过发送）
        intent, meta = classify(text)
        result = ReplyResult()

        if intent == INTENT_GREETING:
            result.text = self.kb.get_template("greeting", "在的，需要做什么项目？")
            return result

        if intent == INTENT_URGENT:
            result.text = self.kb.get_template(
                "busy", "可以加急，简单项目当天能开工，加急费 +100。发下需求我评估。"
            )
            return result

        if intent == INTENT_BARGAIN:
            return self._handle_bargain(cid, text, history)

        if intent == INTENT_PAYMENT:
            result.text = "流程：闲鱼拍下付款 → 先付一半定金开工 → 交付验收后确认收货。发需求清单我报价。"
            return result

        if intent == INTENT_AFTER_SALE:
            return await self._handle_after_sale(text, doc_kb)

        if intent == INTENT_ORDER:
            result.text = "好，确认需求：把功能清单发我一份，报价没问题的话你直接拍下，我先收一半定金开工，做完交付验收。"
            return result

        if intent == INTENT_QUOTE:
            return await self._handle_quote(cid, peer_id, text, doc_kb)

        return await self._handle_smalltalk(text, doc_kb)

    # ---------- 各意图处理 ----------

    def _doc_system_prompt(self, text: str, doc: Optional[DocumentKB] = None) -> str:
        """基于买家消息检索文档片段，构建 system prompt。"""
        if doc is None or not hasattr(doc, "build_context"):
            return SELLER_SYSTEM_PROMPT
        ctx = doc.build_context(text, max_chars=8000)
        if not ctx:
            return SELLER_SYSTEM_PROMPT
        return (
            "你是闲鱼卖家智能客服。以下是该账号的知识库手册（按买家问题检索的片段），"
            "报价与回答必须严格依据手册内容：\n---手册---\n" + ctx
            + "\n---手册结束---\n若手册未覆盖，礼貌告知并引导进一步沟通。"
        )

    async def _handle_quote(self, cid: str, peer_id: str, text: str, doc: Optional[DocumentKB] = None) -> ReplyResult:
        if self.llm is not None and doc is not None and hasattr(doc, "build_context"):
            reply = await self.llm.chat(
                [
                    {"role": "system", "content": self._doc_system_prompt(text, doc)},
                    {"role": "user", "content": "买家需求：" + text + "\n请依据手册给出报价、工期与交付内容，简洁中文。"},
                ],
                temperature=0.4,
                max_tokens=300,
            )
            if reply:
                return self._doc_quote_result(cid, peer_id, text, reply)

        quote = build_quote(text, self.kb, int(self.cfg.get("projects.max_simple_price", 500)))
        result = ReplyResult()
        if quote is None:
            result.text = self.kb.get_template("no_match", "能做，发下具体需求描述（功能点+技术栈），我马上评估报价。")
            return result

        from ..projects.classifier import can_auto_start
        auto_start_allowed, _, auto_start_reason = can_auto_start(text, self.kb)
        if auto_start_allowed:
            result.text = self.kb.get_template(
                "simple_auto_start",
                "{type_name}项目，简单难度，报价 {price} 元，预计 {days} 交付。确认的话拍下付款，我马上开始做。",
            ).format(
                type_name=quote.type_name, price=quote.price, days=quote.days
            )
            result.actions.append(
                {
                    "type": "start_project",
                    "quote": quote.__dict__,
                    "peer_id": peer_id,
                    "cid": cid,
                    "description": text,
                }
            )
        else:
            addon_text = "可加：加急+100、源码讲解+100、部署上线+150、论文辅助+300。" if quote.complexity != "简单" else ""
            result.text = format_quote(quote, addon_text=addon_text)
        result.actions.insert(0, {"type": "record_quote", "quote": quote.__dict__, "cid": cid})
        return result

    def _doc_quote_result(self, cid: str, peer_id: str, text: str, reply: str) -> ReplyResult:
        """文档模式报价：回复文本以 LLM 手册报价为准，动作沿用结构化管线（报价审计 + 自动开工）。"""
        result = ReplyResult(text=reply[:300])
        max_simple_price = int(self.cfg.get("projects.max_simple_price", 500))
        quote = build_quote(text, self.kb, max_simple_price)
        if quote is None:
            return result
        price = _extract_price(reply)
        if price:
            quote.price = price
        result.actions.insert(0, {"type": "record_quote", "quote": quote.__dict__, "cid": cid})
        from ..projects.classifier import can_auto_start
        auto_start_allowed, _, _ = can_auto_start(text, self.kb)
        if auto_start_allowed and (price is None or price <= max_simple_price):
            result.actions.append(
                {
                    "type": "start_project",
                    "quote": quote.__dict__,
                    "peer_id": peer_id,
                    "cid": cid,
                    "description": text,
                }
            )
        return result

    def _handle_bargain(self, cid: str, text: str, history: List[Dict[str, Any]]) -> ReplyResult:
        result = ReplyResult()
        current_price = extract_price_from_history(history)
        if not current_price:
            result.text = "价格可以谈，你先发下需求清单，我报个价咱们再聊。"
            return result
        attempts = self._bargain_state.get(cid, 0)
        if attempts >= 1:
            result.text = "这个真是底价了，含源码文档和修改服务。要的话送一次远程讲解，别的真让不了。"
            return result
        discounted = max(int(current_price * 0.92), int(current_price * 0.8))
        self._bargain_state[cid] = attempts + 1
        result.text = f"可以少一点，{discounted} 元是最低，工期不变，源码文档都含。确认就拍。"
        return result

    async def _handle_after_sale(self, text: str, doc: Optional[DocumentKB] = None) -> ReplyResult:
        for item in self.kb.faq:
            q = item.get("q", "")
            if q and q in text:
                return ReplyResult(text=item.get("a", ""))
        result = ReplyResult(text=self.kb.get_template("after_sale", "收到，说下具体什么问题，我安排处理，功能问题免费修。"))
        if self.llm:
            reply = await self.llm.chat(
                [
                    {"role": "system", "content": self._doc_system_prompt(text, doc)},
                    {"role": "user", "content": f"买家反馈问题：{text}，请简短安抚并确认处理。每条1-2句。"},
                ],
                temperature=0.4,
                max_tokens=200,
            )
            if reply:
                result.text = reply[:120]
        return result

    async def _handle_smalltalk(self, text: str, doc: Optional[DocumentKB] = None) -> ReplyResult:
        result = ReplyResult()
        if self.llm:
            reply = await self.llm.chat(
                [
                    {"role": "system", "content": self._doc_system_prompt(text, doc)},
                    {"role": "user", "content": text},
                ],
                temperature=0.7,
                max_tokens=200,
            )
            if reply:
                result.text = reply[:150]
                return result
        result.text = self.kb.get_template("no_match", "能做，发下具体需求描述，我马上评估报价。")
        return result

    def reset_bargain(self, cid: str) -> None:
        self._bargain_state.pop(cid, None)
