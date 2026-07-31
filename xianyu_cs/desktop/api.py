"""桌面面板数据层：通过本地 HTTP 调用服务端 JSON API。

服务端（run.py 内的 FastAPI）与本面板是独立进程，
因此这里只通过 requests 走 127.0.0.1:8899 的 /api/* 接口，
不直接 import run.py 中的 Bot 实例。
"""
from __future__ import annotations

from typing import Any, Dict, Optional

import requests

from ..config import settings

DEFAULT_TIMEOUT = 3.0


class PanelApiError(RuntimeError):
    """服务端不可达或接口报错。"""


class PanelApi:
    """面板数据 API 客户端（纯同步，供后台线程调用）。"""

    def __init__(self, base_url: Optional[str] = None, token: Optional[str] = None) -> None:
        host = str(settings.get("web.host", "127.0.0.1"))
        port = int(settings.get("web.port", 8899))
        self.base_url = (base_url or f"http://{host}:{port}").rstrip("/")
        self.token = token if token is not None else str(settings.get("web.token", "") or "")
        self._headers = {"Authorization": self.token} if self.token else {}

    def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        try:
            resp = requests.get(
                self.base_url + path, params=params, headers=self._headers, timeout=DEFAULT_TIMEOUT
            )
        except requests.RequestException as exc:
            raise PanelApiError(f"无法连接本地服务：{exc}") from exc
        if resp.status_code != 200:
            raise PanelApiError(f"接口 {path} 返回 {resp.status_code}")
        return resp.json()

    def fetch_all(self, limit: int = 50) -> Dict[str, Any]:
        """一次拉取面板所需的全部数据。"""
        return {
            "status": self._get("/api/status"),
            "conversations": self._get("/api/conversations", {"limit": limit}),
            "orders": self._get("/api/orders", {"limit": limit}),
            "projects": self._get("/api/projects", {"limit": limit}),
            "audit": self._get("/api/audit", {"limit": 100}),
        }

    def send_reply(self, cid: str, text: str) -> None:
        """手动回复；失败抛 PanelApiError（含服务端 detail）。"""
        try:
            resp = requests.post(
                self.base_url + "/api/reply",
                json={"cid": cid, "text": text},
                headers=self._headers,
                timeout=DEFAULT_TIMEOUT,
            )
        except requests.RequestException as exc:
            raise PanelApiError(f"无法连接本地服务：{exc}") from exc
        if resp.status_code != 200:
            detail = ""
            try:
                detail = str(resp.json().get("detail", ""))
            except Exception:
                detail = resp.text[:120]
            raise PanelApiError(detail or f"发送失败（{resp.status_code}）")