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
from xianyu_cs.kb.doc_loader import KB_DIR  # noqa: E402

logger = setup_logging("bot")
install_crash_hook(logger)

HEARTBEAT_FILE = Path(__file__).parent / "data" / "heartbeat.txt"


class Bot:
    """主服务：WS 消息 + 订单监控 + Web 面板。"""

    def __init__(self, enable_web: bool = True):
        from xianyu_cs.agent.llm import LLMClient
        from xianyu_cs.agent.responder import Responder
        from xianyu_cs.accounts import ensure_migrated, list_accounts
        from xianyu_cs import storage as storage_mod
        from xianyu_cs.kb.loader import KnowledgeBase
        from xianyu_cs.projects.generator import ProjectGenerator
        from xianyu_cs.runtime import AccountSession
        from xianyu_cs.storage import init_db, migrate_account_ids

        init_db()
        account_1 = ensure_migrated()
        if not account_1:
            first = list_accounts()
            account_1 = first[0]["id"] if first else ""
        if account_1:
            storage_mod.ACCOUNT_1_ID = account_1
        migrate_account_ids()

        self.kb = KnowledgeBase.load()
        self.llm = LLMClient()
        self.generator = ProjectGenerator(self.llm)
        self.responder = Responder(self.kb, self.llm, settings)
        self.enable_web = enable_web

        self.sessions: Dict[str, AccountSession] = {}
        self._session_order: Dict[str, Any] = {}
        for acc in list_accounts():
            self._session_order[acc["id"]] = acc
            if acc.get("enabled"):
                self.sessions[acc["id"]] = AccountSession(
                    acc, on_message=self._on_message, on_status=self._on_status
                )
        self._started_at = time.time()
        self._recent_pnm: set = set()
        self._server = None
        self._heartbeat_task = None
        self._watch_task = None

    # ---------- 消息处理 ----------

    async def _on_message(self, account_id: str, parsed: dict) -> None:
        from xianyu_cs.storage import add_message, upsert_conversation
        for msg in parsed.get("messages", []):
            pnm_id = str(msg.get("pnmId") or "")
            dedup_key = (account_id, pnm_id) if pnm_id else None
            if dedup_key and dedup_key in self._recent_pnm:
                continue
            if len(self._recent_pnm) > 500:
                self._recent_pnm.clear()
            if dedup_key:
                self._recent_pnm.add(dedup_key)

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

            upsert_conversation(s_id, sender_id, str(msg.get("senderUserName") or ""), account_id=account_id)
            add_message(s_id, "in", sender_id, content, account_id=account_id)
            logger.info("[%s/%s] %s -> %s", account_id, s_id[:12], sender_id[:12], content[:80])

            sess = self.sessions.get(account_id)
            if not sess or not sess.status()["auto_reply"]:
                continue
            await self._auto_reply(sess, s_id, sender_id, content)

    def _is_system_sender(self, sender_id: str, msg: dict) -> bool:
        if sender_id.endswith(".PNM"):
            return True
        reminder = str(msg.get("reminderContent") or "")
        if any(k in reminder for k in ("订单提醒", "系统通知", "交易消息", "工作台通知")):
            return True
        return False

    async def _auto_reply(self, sess, cid: str, peer_id: str, text: str) -> None:
        from xianyu_cs.storage import recent_messages
        history = recent_messages(cid, int(settings.get("agent.max_context_messages", 20)), account_id=sess.account_id)
        try:
            result = await self.responder.respond(sess, cid, peer_id, text, history)
        except Exception:
            logger.exception("回复编排异常")
            return
        if result.text:
            await sess.manual_reply(cid, peer_id, result.text)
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
            await self.send_reply(cid, peer_id, follow)
        elif atype == "record_quote":
            from xianyu_cs.storage import audit
            audit("quote", {"cid": cid, "quote": action.get("quote", {})})

    async def send_reply(self, cid: str, peer_id: str, text: str) -> bool:
        from xianyu_cs.storage import recent_messages
        target = None
        for acc_id in self.sessions:
            if recent_messages(cid, 1, account_id=acc_id):
                target = self.sessions[acc_id]
                break
        if target is None:
            target = next(iter(self.sessions.values()), None)
        if target is None:
            return False
        return await target.manual_reply(cid, peer_id, text)

    async def _notify_buyer(self, buyer_id: str, text: str) -> None:
        if not buyer_id:
            return
        from xianyu_cs.storage import list_conversations
        for conv in list_conversations(100):
            if conv.get("peer_id") == buyer_id:
                await self.send_reply(conv["cid"], buyer_id, text)
                return

    # ---------- 状态 ----------

    def _on_status(self, account_id: str, phase: str, info: str) -> None:
        logger.info("账号 %s WS 状态: %s %s", account_id, phase, info)

    def status(self) -> dict:
        from xianyu_cs.storage import count_orders
        first = next(iter(self.sessions.values()), None)
        return {
            "accounts": self.list_accounts_api(),
            "ws_phase": first.ws.phase if first and first.ws else "no_account",
            "reconnect_count": first.ws.reconnect_count if first and first.ws else 0,
            "total_synced": count_orders(),
            "uptime_sec": int(time.time() - self._started_at),
            "llm_available": self.llm.available,
            "cookie_ready": bool(self.sessions),
            "unb": first.status()["unb"] if first else "",
            "captcha_url": first.status()["captcha_url"] if first else "",
        }

    async def manual_reply(self, cid: str, text: str) -> bool:
        from xianyu_cs.storage import list_conversations
        for acc_id in self.sessions:
            for conv in list_conversations(50, account_id=acc_id):
                if conv["cid"] == cid:
                    peer_id = conv.get("peer_id") or ""
                    if peer_id:
                        return await self.send_reply(cid, peer_id, text)
                    return False
        return False

    # ---------- 账号管理（供 dashboard API 调用） ----------

    def list_accounts_api(self) -> list:
        from xianyu_cs.accounts import list_accounts

        out = []
        for acc in list_accounts():
            sess = self.sessions.get(acc["id"])
            status = sess.status() if sess else {
                "account_id": acc["id"], "name": acc.get("name", acc["id"]),
                "unb": acc.get("unb", ""), "enabled": False, "auto_reply": False,
                "kb_ready": bool(acc.get("kb_name")), "kb_name": acc.get("kb_name", ""),
                "ws_phase": "stopped", "reconnect_count": 0,
                "cookie_ready": len(acc.get("cookie", "")) > 50, "captcha_url": "",
            }
            item = {k: status[k] for k in (
                "account_id", "name", "unb", "enabled", "auto_reply", "kb_ready",
                "kb_name", "ws_phase", "reconnect_count", "cookie_ready", "captcha_url",
            )}
            cookie = acc.get("cookie", "")
            if cookie:
                item["masked_cookie"] = cookie[:12] + "…(长度 %d)" % len(cookie)
            else:
                item["masked_cookie"] = ""
            out.append(item)
        return out

    def add_account(self, name: str, cookie: str, enabled: bool = True) -> dict:
        from xianyu_cs.accounts import new_account_id, upsert_account

        acc_id = new_account_id(cookie)
        acc = {"id": acc_id, "name": name, "cookie": cookie, "enabled": enabled,
               "auto_reply": False, "created_at": time.strftime("%Y-%m-%d %H:%M:%S")}
        upsert_account(acc)
        if enabled:
            self._start_session(acc)
        return self._account_public(acc_id)

    def update_account_api(self, account_id: str, body) -> dict:
        from xianyu_cs.accounts import get_account, upsert_account

        acc = get_account(account_id)
        for field in ("name", "cookie", "enabled", "auto_reply"):
            value = getattr(body, field, None)
            if value is not None:
                acc[field] = value
        if acc.get("auto_reply") and not acc.get("kb_name"):
            acc["auto_reply"] = False  # 无文档强制关
        upsert_account(acc)
        sess = self.sessions.get(account_id)
        if sess is not None:
            restart = sess.update_account(acc)
            if acc.get("enabled") and restart:
                asyncio.create_task(self._restart_session(sess))
            if not acc.get("enabled"):
                asyncio.create_task(self._stop_session(account_id))
        elif acc.get("enabled"):
            self._start_session(acc)
        return self._account_public(account_id)

    def delete_account(self, account_id: str) -> None:
        from xianyu_cs.accounts import delete_account as delete_cfg

        sess = self.sessions.pop(account_id, None)
        if sess:
            asyncio.create_task(self._stop_session(account_id))
        delete_cfg(account_id)
        kb_dir = KB_DIR / account_id
        if kb_dir.exists() and kb_dir.resolve().is_relative_to(KB_DIR.resolve()):
            import shutil
            shutil.rmtree(kb_dir, ignore_errors=True)

    def upload_kb(self, account_id: str, file) -> dict:
        from xianyu_cs.accounts import get_account
        from xianyu_cs.kb.doc_loader import store_kb

        data = file.file.read() if hasattr(file, "file") else file.read()
        info = store_kb(account_id, file.filename, data)
        sess = self.sessions.get(account_id)
        if sess:
            acc = get_account(account_id)
            acc["kb_text"] = (KB_DIR / account_id / "kb.txt").read_text(encoding="utf-8")
            sess.update_account(dict(acc))
            asyncio.create_task(self._restart_session(sess))
        return info

    def get_kb(self, account_id: str) -> dict:
        from xianyu_cs.accounts import get_account

        acc = get_account(account_id)
        name = acc.get("kb_name", "")
        text = ""
        txt_path = KB_DIR / account_id / "kb.txt"
        if txt_path.exists():
            text = txt_path.read_text(encoding="utf-8")[:500]
        return {"kb_name": name, "preview": text}

    def delete_kb(self, account_id: str) -> None:
        from xianyu_cs.accounts import get_account, upsert_account

        acc = get_account(account_id)
        acc["kb_file"] = ""
        acc["kb_name"] = ""
        acc["kb_loaded_at"] = ""
        acc["auto_reply"] = False
        upsert_account(acc)
        kb_dir = KB_DIR / account_id
        if kb_dir.exists() and kb_dir.resolve().is_relative_to(KB_DIR.resolve()):
            import shutil
            shutil.rmtree(kb_dir, ignore_errors=True)
        sess = self.sessions.get(account_id)
        if sess:
            sess.update_account(dict(acc))
            asyncio.create_task(self._restart_session(sess))

    def restart_account(self, account_id: str) -> None:
        from xianyu_cs.accounts import get_account
        get_account(account_id)  # 不存在丢 AccountNotFound（由 API 层映射 404）
        sess = self.sessions.get(account_id)
        if sess:
            asyncio.create_task(self._restart_session(sess))

    def _start_session(self, acc: dict) -> None:
        if acc["id"] in self.sessions:
            return
        from xianyu_cs.runtime import AccountSession

        kb_dir = KB_DIR / acc["id"]
        txt_path = kb_dir / "kb.txt"
        if txt_path.exists():
            acc = dict(acc, kb_text=txt_path.read_text(encoding="utf-8"))
        sess = AccountSession(acc, on_message=self._on_message, on_status=self._on_status)
        self.sessions[acc["id"]] = sess
        sess.start()

    async def _stop_session(self, account_id: str) -> None:
        sess = self.sessions.pop(account_id, None)
        if sess:
            await sess.stop()

    async def _restart_session(self, sess) -> None:
        await sess.stop()
        if sess.account_id in self.sessions and self.sessions[sess.account_id] is sess:
            sess.start()

    def _account_public(self, account_id: str) -> dict:
        for item in self.list_accounts_api():
            if item["account_id"] == account_id:
                return item
        return {"account_id": account_id}

    # ---------- 心跳 ----------

    async def _watch_accounts(self, poll_interval: float = 5) -> None:
        """监听 accounts.json 变化：增删改/开关动态生效。"""
        from xianyu_cs.accounts import list_accounts
        from xianyu_cs.runtime import AccountSession

        last = {a["id"]: a for a in list_accounts()}
        while True:
            await asyncio.sleep(poll_interval)
            try:
                current = {a["id"]: a for a in list_accounts()}
            except Exception:
                continue
            if current == last:
                continue
            try:
                for acc_id in set(last) - set(current):
                    sess = self.sessions.pop(acc_id, None)
                    if sess:
                        await sess.stop()
                for acc_id, acc in current.items():
                    old = last.get(acc_id)
                    sess = self.sessions.get(acc_id)
                    if sess is None and acc.get("enabled"):
                        self.sessions[acc_id] = AccountSession(
                            acc, on_message=self._on_message, on_status=self._on_status
                        )
                        self.sessions[acc_id].start()
                    elif sess is not None and not acc.get("enabled"):
                        await sess.stop()
                        self.sessions.pop(acc_id, None)
                    elif sess is not None and acc.get("enabled") and old != acc:
                        needs_restart = old.get("cookie") != acc.get("cookie") or old.get("kb_text") != acc.get("kb_text")
                        if needs_restart:
                            await sess.stop()
                        sess.update_account(acc)
                        sess.start()
            except Exception:
                logger.exception("账号热更新处理异常")
            last = current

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
        if not self.sessions:
            logger.warning("未启用任何账号（accounts.json 无 enabled 账号）")
        for sess in self.sessions.values():
            sess.start()
        self._heartbeat_task = asyncio.create_task(self._heartbeat())
        self._watch_task = asyncio.create_task(self._watch_accounts())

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
            for task in (self._heartbeat_task, self._watch_task):
                if task:
                    task.cancel()
            for task in (self._heartbeat_task, self._watch_task):
                if task:
                    try:
                        await task
                    except (asyncio.CancelledError, Exception):
                        pass
            for sess in list(self.sessions.values()):
                await sess.stop()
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
