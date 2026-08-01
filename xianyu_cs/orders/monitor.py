"""订单监控：周期拉取订单 → 入库 → 对符合条件的待发货订单执行自动确认发货。"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable, Dict, Optional

from ..channel.h5_api import H5Api
from ..config import settings
from ..storage import audit, mark_shipped, pending_ship_orders, upsert_order
from .shipping import parse_order_item, shipping_policy

logger = logging.getLogger(__name__)

NotifyFn = Callable[[str, str], Awaitable[None]]  # (buyer_id, text)


class OrderMonitor:
    def __init__(self, api: H5Api, notify: Optional[NotifyFn] = None, own_uid: str = "", account_id: str = ""):
        self.api = api
        self.notify = notify
        self.own_uid = own_uid  # 本人账号 UID，用于防御性排除非卖家订单
        self.account_id = account_id
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self.last_sync_at = ""
        self.total_synced = 0

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._run(), name="order-monitor")

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    async def _run(self) -> None:
        interval = float(settings.get("account.order_poll_interval", 120))
        while self._running:
            try:
                await self.sync_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("订单同步异常: %s", exc)
            await asyncio.sleep(max(30, interval))

    async def sync_once(self) -> Dict[str, Any]:
        """拉取订单并处理待发货订单。返回统计。"""
        max_pages = int(settings.get("orders.auto_confirm_shipment.max_pages", 3))
        stats = {"fetched": 0, "new": 0, "pending": 0, "shipped": 0, "skipped": []}
        try:
            for page in range(1, max_pages + 1):
                result = await self.api.fetch_sold_orders(page_number=page, page_size=30)
                if not result.get("success"):
                    logger.warning("订单列表拉取失败 page=%d: %s", page, result.get("error"))
                    break
                items = result.get("items", []) or []
                stats["fetched"] += len(items)
                for item in items:
                    order = parse_order_item(item, role="sold")
                    if not order:
                        continue
                    if self.own_uid and order.get("buyer_id") == self.own_uid:
                        logger.info("跳过非卖家订单（买家为本人）: %s", order.get("order_id"))
                        continue
                    result = upsert_order(dict(order, account_id=self.account_id))
                    if result.get("inserted"):
                        stats["new"] += 1
                await self._handle_pending()
                if not result.get("nextPage") or not items:
                    break
                await asyncio.sleep(0.5)
        except Exception as exc:
            logger.error("订单同步异常: %s", exc)
        self.total_synced += stats["new"]
        logger.info("订单同步完成: %s", stats)
        return stats

    async def _handle_pending(self) -> None:
        """对本地待发货订单应用发货策略。"""
        cfg = settings.get("orders.auto_confirm_shipment", {})
        for order in pending_ship_orders(self.account_id):
            allowed, reason = shipping_policy(order, cfg)
            if not allowed:
                audit("ship_policy", {"order_id": order["order_id"], "allowed": allowed, "reason": reason}, self.account_id)
                logger.info("跳过自动发货 order=%s reason=%s", order["order_id"], reason)
                continue
            shipped = await self._do_ship(order)
            if shipped:
                mark_shipped(order["order_id"], note="auto")
                if self.notify:
                    try:
                        await self.notify(
                            order["buyer_id"],
                            "亲，你的项目已安排并确认发货，交付物会通过聊天发送，注意查收～",
                        )
                    except Exception:
                        pass

    async def _do_ship(self, order: Dict[str, Any]) -> bool:
        """执行真实发货（小刀订单走免拼接口）。"""
        try:
            if order.get("is_bargain"):
                result = await self.api.confirm_freeshipping(
                    order["order_id"], order.get("item_id"), order.get("buyer_id")
                )
            else:
                result = await self.api.confirm_shipment(order["order_id"])
        except Exception as exc:
            logger.error("发货调用异常 order=%s: %s", order["order_id"], exc)
            return False
        if result.get("success"):
            audit("ship_success", {"order_id": order["order_id"], "is_bargain": order.get("is_bargain")}, self.account_id)
            logger.info("自动确认发货成功 order=%s", order["order_id"])
            return True
        ret = result.get("ret", [])
        ret_str = " ".join(ret) if isinstance(ret, list) else str(ret)
        if "ORDER_ALREADY_DELIVERY" in ret_str or "已发货" in ret_str:
            audit("ship_success_idempotent", {"order_id": order["order_id"]}, self.account_id)
            return True
        audit("ship_failed", {"order_id": order["order_id"], "error": result.get("error"), "ret": ret_str[:200]}, self.account_id)
        logger.warning("自动确认发货失败 order=%s error=%s", order["order_id"], result.get("error"))
        return False
