"""桌面面板数据层：通过本地 HTTP 调用服务端 JSON API。

服务端（run.py 内的 FastAPI）与本面板是独立进程，
因此这里只通过 requests 走 127.0.0.1:8899 的 /api/* 接口，
不直接 import run.py 中的 Bot 实例。
"""
from __future__ import annotations

from typing import Any, Dict, Optional

import subprocess
import sys
import time
from pathlib import Path

import requests

from ..config import settings

DEFAULT_TIMEOUT = 3.0


def _raise_for(resp, path: str) -> None:
    """非 200：优先带出服务端 detail。"""
    detail = ""
    try:
        detail = str(resp.json().get("detail", ""))
    except Exception:
        detail = resp.text[:120]
    raise PanelApiError(detail or f"接口 {path} 返回 {resp.status_code}")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WATCHDOG_PATH = PROJECT_ROOT / "watchdog.py"


def service_alive(timeout: float = 2.0) -> bool:
    """Check whether the local panel service (127.0.0.1:8899) is reachable."""
    try:
        host = str(settings.get("web.host", "127.0.0.1"))
        port = int(settings.get("web.port", 8899))
        resp = requests.get(f"http://{host}:{port}/api/status", timeout=timeout)
        return resp.status_code == 200
    except requests.RequestException:
        return False


def ensure_service(wait_sec: float = 15.0) -> bool:
    """Auto-start the local watchdog when the service is down, then poll until ready."""
    if service_alive():
        return True
    try:
        exe = Path(sys.executable)
        if exe.name.lower().startswith("python"):
            exe = exe.with_name("pythonw.exe")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen([str(exe), str(WATCHDOG_PATH)], cwd=str(PROJECT_ROOT), creationflags=flags)
    except Exception:
        pass
    deadline = time.time() + wait_sec
    while time.time() < deadline:
        if service_alive():
            return True
        time.sleep(1)
    return service_alive()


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
            _raise_for(resp, path)
        return resp.json()

    def _post(self, path: str, json: Optional[Dict[str, Any]] = None,
              files: Optional[Dict[str, Any]] = None) -> Any:
        try:
            resp = requests.post(
                self.base_url + path, json=json, files=files,
                headers=self._headers, timeout=DEFAULT_TIMEOUT,
            )
        except requests.RequestException as exc:
            raise PanelApiError(f"无法连接本地服务：{exc}") from exc
        if resp.status_code != 200:
            _raise_for(resp, path)
        return resp.json()

    def _put(self, path: str, json: Optional[Dict[str, Any]] = None) -> Any:
        try:
            resp = requests.put(
                self.base_url + path, json=json,
                headers=self._headers, timeout=DEFAULT_TIMEOUT,
            )
        except requests.RequestException as exc:
            raise PanelApiError(f"无法连接本地服务：{exc}") from exc
        if resp.status_code != 200:
            _raise_for(resp, path)
        return resp.json()

    def _delete(self, path: str) -> Any:
        try:
            resp = requests.delete(
                self.base_url + path, headers=self._headers, timeout=DEFAULT_TIMEOUT,
            )
        except requests.RequestException as exc:
            raise PanelApiError(f"无法连接本地服务：{exc}") from exc
        if resp.status_code != 200:
            _raise_for(resp, path)
        return resp.json()

    def fetch_all(self, limit: int = 50, account_id: Optional[str] = None) -> Dict[str, Any]:
        """一次拉取面板所需的全部数据。"""
        params = {"limit": limit}
        audit_params = {"limit": 100}
        if account_id is not None:
            params["account_id"] = account_id
            audit_params["account_id"] = account_id
        return {
            "status": self._get("/api/status"),
            "conversations": self._get("/api/conversations", params),
            "orders": self._get("/api/orders", params),
            "projects": self._get("/api/projects", params),
            "audit": self._get("/api/audit", audit_params),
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
    # ---------- 多账号管理 ----------

    def list_accounts(self):
        return self._get("/api/accounts")

    def create_account(self, name, cookie, enabled=True):
        return self._post("/api/accounts", json={
            "name": name, "cookie": cookie, "enabled": enabled,
        })

    def update_account(self, account_id, **fields):
        return self._put(f"/api/accounts/{account_id}", json=fields)

    def delete_account(self, account_id):
        return self._delete(f"/api/accounts/{account_id}")

    def upload_kb(self, account_id, filename, data):
        return self._post(f"/api/accounts/{account_id}/kb", files={
            "file": (filename, data),
        })

    def get_kb(self, account_id):
        return self._get(f"/api/accounts/{account_id}/kb")

    def delete_kb(self, account_id):
        return self._delete(f"/api/accounts/{account_id}/kb")

    def restart_account(self, account_id):
        return self._post(f"/api/accounts/{account_id}/restart")
