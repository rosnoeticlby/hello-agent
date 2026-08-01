"""账号会话运行时：一个账号 = 独立 WS + 订单监控 + 文档知识库 + 回复器。"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Optional

from .config import PROJECT_ROOT
from .kb.document_kb import DocumentKB

logger = logging.getLogger(__name__)

OnMessage = Callable[[str, Dict[str, Any]], Awaitable[None]]
OnStatus = Callable[[str, str, str], None]  # (account_id, phase, info)

KB_DIR = PROJECT_ROOT / "data" / "kbs"


class AccountSession:
    """单账号运行单元。kb_text 为空时自动回复强制关闭。"""

    def __init__(self, account: Dict[str, Any],
                 on_message: OnMessage, on_status: Optional[OnStatus] = None):
        self.account_id = account["id"]
        self.name = account.get("name", account["id"])
        self._account = dict(account)
        self._on_message = on_message
        self._on_status = on_status or (lambda *a: None)
        self._kb: Optional[DocumentKB] = None
        self._ws = None
        self._cm = None
        self._orders = None
        self._load_kb()

    # ---------- 子组件（延迟构造，便于测试注入） ----------

    @property
    def ws(self):
        return self._ws

    @property
    def orders(self):
        return self._orders

    def _build_ws(self) -> None:
        from .channel.auth import CookieManager
        from .channel.ws_client import XianyuWsClient

        cm = CookieManager(account_id=self.account_id)
        cm.update(self._account.get("cookie", ""))

        async def on_msg(parsed: dict) -> None:
            await self._on_message(self.account_id, parsed)

        self._cm = cm
        self._ws = XianyuWsClient(
            cm, on_msg, lambda phase, info: self._on_status(self.account_id, phase, info)
        )

    def _build_orders(self) -> None:
        from .channel.h5_api import H5Api
        from .orders.monitor import OrderMonitor

        api = H5Api(self._account.get("cookie", ""), account_id=self.account_id)
        unb = self._cm.unb() if self._cm else ""

        async def notify(buyer_id: str, text: str) -> None:
            logger.info("[%s] 订单通知[%s]: %s", self.account_id, buyer_id, text)

        self._orders = OrderMonitor(api, notify=notify, own_uid=unb, account_id=self.account_id)

    # ---------- 知识库 ----------

    def _load_kb(self) -> None:
        kb_text = (self._account.get("kb_text", "") or "").strip()
        if not kb_text and self._account.get("kb_name"):
            txt_path = KB_DIR / self.account_id / "kb.txt"
            if txt_path.exists():
                try:
                    kb_text = txt_path.read_text(encoding="utf-8").strip()
                except OSError:
                    logger.warning("[%s] 知识库磁盘回读失败", self.account_id)
        self._kb = DocumentKB(kb_text) if kb_text else None

    @property
    def kb(self) -> Optional[DocumentKB]:
        return self._kb

    # ---------- 生命周期 ----------

    def start(self) -> None:
        if self._ws is None:
            self._build_ws()
        if self._orders is None:
            self._build_orders()
        self._ws.start()
        self._orders.start()

    async def stop(self) -> None:
        if self._ws:
            await self._ws.stop()
        if self._orders:
            await self._orders.stop()

    def update_account(self, account: Dict[str, Any]) -> bool:
        """更新配置。cookie/知识库变化返回 True（需重启会话）。"""
        old = self._account
        self._account = dict(account)
        self.name = account.get("name", account["id"])
        cookie_changed = old.get("cookie") != account.get("cookie")
        kb_changed = old.get("kb_text") != account.get("kb_text")
        self._load_kb()
        if cookie_changed:
            self._build_ws()
            self._build_orders()
        return cookie_changed or kb_changed

    def status(self) -> Dict[str, Any]:
        from .tools import load_captcha_url

        auto_reply = bool(self._account.get("auto_reply")) and self._kb is not None
        return {
            "account_id": self.account_id,
            "name": self.name,
            "unb": self._cm.unb() if self._cm else "",
            "enabled": bool(self._account.get("enabled")),
            "auto_reply": auto_reply,
            "kb_ready": self._kb is not None,
            "kb_name": self._account.get("kb_name", ""),
            "ws_phase": self._ws.phase if self._ws else "idle",
            "reconnect_count": self._ws.reconnect_count if self._ws else 0,
            "cookie_ready": len(self._account.get("cookie", "")) > 50,
            "captcha_url": load_captcha_url(self.account_id),
        }

    async def manual_reply(self, cid: str, peer_id: str, text: str) -> bool:
        if not self._ws:
            return False
        result = await self._ws.send_text(cid, peer_id, text)
        if not isinstance(result, dict) or result.get("code") != 200:
            logger.warning("[%s] 回复发送失败: %s", self.account_id, result)
            return False
        try:
            from .storage import add_message

            add_message(cid, "out", peer_id, text, account_id=self.account_id)
        except Exception:
            logger.exception("[%s] 消息落库失败（消息已发送）", self.account_id)
        return True
