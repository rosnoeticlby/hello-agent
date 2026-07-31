"""咸鱼毕设智能客服 - 主入口。

用法：
  python run.py            前台运行
  python run.py --no-web   不启动管理面板
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from xianyu_cs.config import settings  # noqa: E402
from xianyu_cs.logging_setup import install_crash_hook, setup_logging  # noqa: E402

logger = setup_logging("bot")
install_crash_hook(logger)

HEARTBEAT_FILE = Path(__file__).parent / "data" / "heartbeat.txt"


class Bot:
    """主服务：WS 消息 + 订单监控 + Web 面板。"""

    def __init__(self, enable_web: bool = True):
        from xianyu_cs.agent.llm import LLMClient
        from xianyu_cs.agent.responder import Responder
        from xianyu_cs.channel.auth import CookieManager
        from xianyu_cs.channel.h5_api import H5Api
        from xianyu_cs.channel.ws_client import XianyuWsClient
        from xianyu_cs.kb.loader import KnowledgeBase
        from xianyu_cs.orders.monitor import OrderMonitor
        from xianyu_cs.projects.generator import ProjectGenerator
        from xianyu_cs.storage import init_db

        init_db()
        self.kb = KnowledgeBase.load()
        self.llm = LLMClient()
        self.cm = CookieManager()
        self.api = H5Api(self.cm.cookie)
        self.generator = ProjectGenerator(self.llm)
        self.responder = Responder(self.kb, self.llm, settings)
        self.enable_web = enable_web

        self.ws = XianyuWsClient(self.cm, self._on_message, self._on_status)
        self.orders = OrderMonitor(self.api, notify=self._notify_buyer, own_uid=self.cm.unb() or "")
        self._started_at = time.time()
        self._recent_pnm: set = set()
        self._server = None
        self._heartbeat_task = None
        self._cookie_watch_task = None

    # ---------- 消息处理 ----------

    async def _on_message(self, parsed: dict) -> None:
        from xianyu_cs.storage import add_message, upsert_conversation
        for msg in parsed.get("messages", []):
            pnm_id = str(msg.get("pnmId") or "")
            if pnm_id and pnm_id in self._recent_pnm:
                continue
            if len(self._recent_pnm) > 500:
                self._recent_pnm.clear()
            if pnm_id:
                self._recent_pnm.add(pnm_id)

            direction = str(msg.get("direction") or "IN")
            if direction != "IN":
                continue
            sender_id = str(msg.get("senderUserId") or "")
            content = str(msg.get("msgContent") or "").strip()
            s_id = str(msg.get("sId") or "")
            if not sender_id or not content:
                continue
            if self._is_system_sender(sender_id, msg):
                continue

            upsert_conversation(s_id, sender_id, str(msg.get("senderUserName") or ""))
            add_message(s_id, "in", sender_id, content)
            logger.info("[%s] %s -> %s", s_id[:12], sender_id[:12], content[:80])

            if not settings.get("agent.auto_reply", True):
                continue
            await self._auto_reply(s_id, sender_id, content)

    def _is_system_sender(self, sender_id: str, msg: dict) -> bool:
        if sender_id.endswith(".PNM"):
            return True
        reminder = str(msg.get("reminderContent") or "")
        if any(k in reminder for k in ("订单提醒", "系统通知", "交易消息", "工作台通知")):
            return True
        return False

    async def _auto_reply(self, cid: str, peer_id: str, text: str) -> None:
        from xianyu_cs.storage import recent_messages
        history = recent_messages(cid, int(settings.get("agent.max_context_messages", 20)))
        try:
            result = await self.responder.respond(cid, peer_id, text, history)
        except Exception:
            logger.exception("回复编排异常")
            return
        if result.text:
            ok = await self.send_reply(cid, peer_id, result.text)
            if ok:
                from xianyu_cs.storage import add_message
                add_message(cid, "out", peer_id, result.text)
        for action in result.actions:
            try:
                await self._execute_action(action, cid, peer_id)
            except Exception:
                logger.exception("动作执行失败: %s", action.get("type"))

    async def _execute_action(self, action: dict, cid: str, peer_id: str) -> None:
        atype = action.get("type")
        if atype == "start_project":
            quote = action.get("quote") or {}
            description = str(action.get("description") or "") or "（需求文本见会话记录）"
            logger.info("触发自动开工 peer=%s kind=%s price=%s", peer_id, quote.get("type_name"), quote.get("price"))
            project = await self.generator.run(description, quote.get("type_name", ""), peer_id, quote)
            follow = f"项目已开工，目录 {project.get('root_dir')}，预计 {quote.get('days', '2-3天')} 内交付源码。"
            ok = await self.send_reply(cid, peer_id, follow)
            if ok:
                from xianyu_cs.storage import add_message
                add_message(cid, "out", peer_id, follow)
        elif atype == "record_quote":
            from xianyu_cs.storage import audit
            audit("quote", {"cid": cid, "quote": action.get("quote", {})})

    async def send_reply(self, cid: str, peer_id: str, text: str) -> bool:
        result = await self.ws.send_text(cid, peer_id, text)
        if result.get("code") not in (200, None):
            logger.warning("回复发送失败: %s", result)
            return False
        return True

    async def _notify_buyer(self, buyer_id: str, text: str) -> None:
        if not buyer_id:
            return
        from xianyu_cs.storage import list_conversations
        for conv in list_conversations(100):
            if conv.get("peer_id") == buyer_id:
                await self.send_reply(conv["cid"], buyer_id, text)
                return

    # ---------- 状态 ----------

    def _on_status(self, phase: str, info: str) -> None:
        from xianyu_cs.storage import audit
        audit("ws_status", {"phase": phase, "info": info})

    def status(self) -> dict:
        from xianyu_cs.storage import count_orders
        from xianyu_cs.tools import load_captcha_url
        return {
            "ws_phase": self.ws.phase,
            "reconnect_count": self.ws.reconnect_count,
            "total_synced": count_orders(),
            "uptime_sec": int(time.time() - self._started_at),
            "llm_available": self.llm.available,
            "cookie_ready": self.cm.ready,
            "unb": self.cm.unb(),
            # 通道已注册时旧滑块链接已失效，不再展示
            "captcha_url": load_captcha_url() if self.ws.phase != "registered" else "",
        }

    async def manual_reply(self, cid: str, text: str) -> bool:
        peer_id = ""
        from xianyu_cs.storage import list_conversations
        for conv in list_conversations(100):
            if conv["cid"] == cid:
                peer_id = conv.get("peer_id") or ""
                break
        if not peer_id:
            return False
        ok = await self.send_reply(cid, peer_id, text)
        if ok:
            from xianyu_cs.storage import add_message
            add_message(cid, "out", peer_id, text)
        return ok

    # ---------- 心跳 ----------

    async def _watch_cookie(self, poll_interval: float = 5) -> None:
        """监视 config.yaml 中 account.cookie 变化，变化时自动重启消息连接。"""
        from xianyu_cs.tools import read_cookie_from_config
        last = self.cm.cookie
        while True:
            await asyncio.sleep(poll_interval)
            try:
                current = read_cookie_from_config()
            except Exception:
                continue
            if not current or current == last:
                continue
            if current == self.cm.cookie:
                last = current
                continue
            changed = self.cm.update(current)
            last = self.cm.cookie
            if changed:
                logger.info("检测到 config.yaml Cookie 更新，重启消息连接")
                try:
                    await self.ws.stop()
                except Exception:
                    pass
                self.ws.start()

    async def _heartbeat(self) -> None:
        while True:
            try:
                HEARTBEAT_FILE.parent.mkdir(parents=True, exist_ok=True)
                HEARTBEAT_FILE.write_text(str(int(time.time())), encoding="utf-8")
            except Exception:
                pass
            await asyncio.sleep(30)

    # ---------- 启动/停止 ----------

    async def run(self) -> None:
        if not self.cm.ready:
            logger.warning("未配置闲鱼 Cookie（config.yaml account.cookie 或环境变量 XIANYU_COOKIE）")
        self.ws.start()
        self.orders.start()
        self._heartbeat_task = asyncio.create_task(self._heartbeat())
        self._cookie_watch_task = asyncio.create_task(self._watch_cookie())

        if self.enable_web and settings.get("web.enabled", True):
            try:
                await self._start_web()
            except Exception:
                logger.exception("Web 面板启动失败（不影响消息与订单服务）")

        logger.info("服务已启动。Web 面板: http://%s:%s", settings.get("web.host"), settings.get("web.port"))
        try:
            while True:
                await asyncio.sleep(3600)
        except asyncio.CancelledError:
            pass
        finally:
            await self.ws.stop()
            await self.orders.stop()
            if self._server:
                self._server.close()
                await self._server.wait_closed()
            logger.info("服务已停止")

    async def _start_web(self) -> None:
        import uvicorn
        from xianyu_cs.web.dashboard import create_app

        app = create_app(self)
        config = uvicorn.Config(
            app,
            host=str(settings.get("web.host", "127.0.0.1")),
            port=int(settings.get("web.port", 8899)),
            log_level="warning",
            log_config=None,  # 兼容 pythonw 无控制台环境（sys.stderr=None 会导致 uvicorn 默认日志配置崩溃）
        )
        self._server = uvicorn.Server(config)
        asyncio.create_task(self._server.serve())


async def _main(enable_web: bool) -> None:
    bot = Bot(enable_web=enable_web)
    await bot.run()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="咸鱼毕设智能客服")
    parser.add_argument("--no-web", action="store_true", help="不启动 Web 管理面板")
    args = parser.parse_args()
    try:
        asyncio.run(_main(enable_web=not args.no_web))
    except KeyboardInterrupt:
        logger.info("收到退出信号")
