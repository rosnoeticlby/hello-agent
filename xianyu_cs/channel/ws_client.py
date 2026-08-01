"""闲鱼 WebSocket 消息客户端（异步、自动重连、心跳保活、发送 ACK）。

协议细节改编自 XianYuPilo（Apache-2.0）；本实现为面向单账号的
简洁异步版本，内置：
- 连接失败指数退避重连（5s → 60s）
- 15 秒心跳保活
- 60 秒无入站数据自动重连（防静默断链）
- 发送消息超时控制与 ACK 解析
- accessToken 过期自动刷新（复用 H5 API 的 cookie 刷新）
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any, Awaitable, Callable, Dict, Optional

import websockets

from .auth import CookieManager
from .h5_api import H5Api, extract_unb_from_cookie
from .ws_protocol import (
    build_ack_message,
    build_heartbeat_message,
    build_reg_message,
    build_send_message,
    build_sync_message,
    generate_mid,
    parse_send_response,
    parse_sync_package,
)

logger = logging.getLogger(__name__)

WS_URL = "wss://wss-goofish.dingtalk.com/"
HEARTBEAT_INTERVAL = 15
RECONNECT_BASE_DELAY = 5
RECONNECT_MAX_DELAY = 60
TOKEN_FAIL_RETRY = 300  # 风控时退避间隔，避免持续轰炸风控接口
MESSAGE_TIMEOUT = 10
STALL_TIMEOUT = 60
WS_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36 "
    "DingTalk(2.1.5) OS(Windows/10) Browser(Chrome/133.0.0.0) "
    "DingWeb/2.1.5 IMPaaS DingWeb/2.1.5"
)

OnMessage = Callable[[Dict[str, Any]], Awaitable[None]]
OnStatus = Callable[[str, str], None]


class XianyuWsClient:
    """闲鱼 WebSocket 消息客户端。"""

    def __init__(self, cookie_manager: CookieManager, on_message: OnMessage, on_status: Optional[OnStatus] = None):
        self.cm = cookie_manager
        self.on_message = on_message
        self.on_status = on_status or (lambda phase, info: None)
        self.ws: Optional[websockets.WebSocketClientProtocol] = None
        self._sid: str = ""
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._send_futures: Dict[str, asyncio.Future] = {}
        self._last_recv = 0.0
        self.phase = "idle"
        self.reconnect_count = 0
        self.unb = ""

    # ---------- 生命周期 ----------

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._run_loop(), name="xianyu-ws")

    async def stop(self) -> None:
        self._running = False
        self._set_phase("stopped", "手动停止")
        for fut in self._send_futures.values():
            if not fut.done():
                fut.cancel()
        self._send_futures.clear()
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
        if self.ws:
            try:
                await self.ws.close()
            except Exception:
                pass
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    # ---------- 主循环 ----------

    async def _run_loop(self) -> None:
        delay = RECONNECT_BASE_DELAY
        while self._running:
            try:
                self.unb = extract_unb_from_cookie(self.cm.cookie) or self.unb
                await self._connect_once()
                delay = RECONNECT_BASE_DELAY
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("WS 连接异常: %s", exc)
            if not self._running:
                break
            self._set_phase("reconnecting", f"{delay}s 后重连")
            await asyncio.sleep(delay)
            delay = min(delay * 2, RECONNECT_MAX_DELAY)
            self.reconnect_count += 1

    async def _connect_once(self) -> None:
        if not self.cm.ready:
            self._set_phase("no_cookie", "未配置闲鱼 Cookie")
            await asyncio.sleep(30)
            return

        api = H5Api(self.cm.cookie, account_id=self.cm.account_id)
        token_result = await api.get_ws_access_token()
        if not token_result.get("success"):
            self._set_phase("token_failed", token_result.get("error", "获取 accessToken 失败"))
            await asyncio.sleep(TOKEN_FAIL_RETRY)
            return
        self.cm.apply_h5_cookie_update(token_result)
        access_token = token_result["access_token"]

        headers = {
            "Cookie": self.cm.cookie.replace("\n", "").replace("\r", ""),
            "User-Agent": WS_UA,
            "Origin": "https://www.goofish.com",
        }
        self._set_phase("connecting", "正在连接闲鱼消息服务器")
        async with websockets.connect(WS_URL, additional_headers=headers, ping_interval=None, open_timeout=30) as ws:
            self.ws = ws
            self._set_phase("connected", "已连接")
            await self._register(ws, access_token)
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(ws), name="xianyu-heartbeat")
            try:
                async for raw in ws:
                    self._last_recv = time.time()
                    await self._handle_raw(raw)
            finally:
                if self._heartbeat_task:
                    self._heartbeat_task.cancel()
                    self._heartbeat_task = None
                self.ws = None
                self._sid = ""
                self._set_phase("disconnected", "连接已断开，准备重连")

    async def _register(self, ws, access_token: str) -> None:
        """发送 /reg 并等待 sid。"""
        did = f"{uuid.uuid4()}-{self.unb}"
        reg = build_reg_message(access_token, did, ua=WS_UA)
        await ws.send(json.dumps(reg, ensure_ascii=False))
        deadline = time.time() + 10
        while time.time() < deadline:
            raw = await asyncio.wait_for(ws.recv(), timeout=10)
            self._last_recv = time.time()
            msg = json.loads(raw)
            headers = msg.get("headers") or {}
            if headers.get("mid") == reg["headers"]["mid"]:
                self._sid = headers.get("sid") or ""
                logger.info("WS 注册成功 sid=%s", self._sid[:8])
                break
            if msg.get("lwp") == "/reg" and msg.get("code") not in (None, 200):
                logger.warning("WS 注册失败: %s", raw[:300])
                raise RuntimeError(f"WS reg failed: {raw[:200]}")
        else:
            raise RuntimeError("WS 注册超时")
        sync = build_sync_message()
        await ws.send(json.dumps(sync, ensure_ascii=False))
        self._set_phase("registered", "已注册并同步")

    # ---------- 收发 ----------

    async def _handle_raw(self, raw: Any) -> None:
        try:
            msg = json.loads(raw)
        except Exception:
            return
        lwp = msg.get("lwp", "")
        headers = msg.get("headers") or {}
        mid = headers.get("mid")

        if mid and mid in self._send_futures:
            fut = self._send_futures.pop(mid)
            if not fut.done():
                fut.set_result(parse_send_response(msg) or {"code": msg.get("code"), "raw": msg})
            return

        if lwp in ("/s/para", "/s/sync", "/s/vulcan", "/s/relay"):
            parsed = parse_sync_package(msg)
            if parsed:
                for pnm in parsed.get("ack_pnm_ids", []):
                    try:
                        await self.ws.send(json.dumps(build_ack_message(pnm)))
                    except Exception:
                        pass
                await self.on_message(parsed)
            return

        if lwp == "/!":
            return

    async def send_text(self, cid: str, to_id: str, text: str) -> Dict[str, Any]:
        """发送文本消息，等待服务端 ACK。"""
        if not self.ws or not self._sid:
            return {"code": 503, "error": "WS 未连接"}
        from_id = f"{self.unb}@goofish"
        msg = build_send_message(cid, to_id, from_id, text, self._sid)
        msg_mid = msg["headers"]["mid"]
        fut: asyncio.Future = asyncio.get_event_loop().create_future()
        self._send_futures[msg_mid] = fut
        try:
            await self.ws.send(json.dumps(msg, ensure_ascii=False))
            result = await asyncio.wait_for(fut, timeout=MESSAGE_TIMEOUT)
            return result if isinstance(result, dict) else {"code": 200, "data": result}
        except asyncio.TimeoutError:
            return {"code": 408, "error": "发送超时"}
        except Exception as exc:
            return {"code": 500, "error": str(exc)}
        finally:
            self._send_futures.pop(msg_mid, None)

    async def _heartbeat_loop(self, ws) -> None:
        try:
            while self._running:
                await asyncio.sleep(HEARTBEAT_INTERVAL)
                if self._last_recv and time.time() - self._last_recv > STALL_TIMEOUT:
                    logger.warning("WS 超过 %ds 无入站数据，强制重连", STALL_TIMEOUT)
                    await ws.close()
                    break
                try:
                    await ws.send(json.dumps(build_heartbeat_message()))
                except Exception:
                    break
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    # ---------- 状态 ----------

    def _set_phase(self, phase: str, info: str = "") -> None:
        self.phase = phase
        self.on_status(phase, info)
        logger.info("WS 状态: %s %s", phase, info)

    def status(self) -> Dict[str, Any]:
        return {
            "phase": self.phase,
            "unb": self.unb,
            "reconnect_count": self.reconnect_count,
            "sid": bool(self._sid),
            "connected": self.ws is not None and self._sid != "",
            "last_recv_age": round(time.time() - self._last_recv, 1) if self._last_recv else None,
        }
