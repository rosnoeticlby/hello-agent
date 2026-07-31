# -*- coding: utf-8 -*-
"""客服服务运维辅助：登录态验证、WS 令牌检查、服务重启。

供各 CLI 工具（extract / cdp_cookie / captcha）复用，避免重复实现。
"""
from __future__ import annotations

import asyncio
import subprocess
import time

from ..channel.h5_api import H5Api
from ..config import PROJECT_ROOT


async def verify_login(cookie: str) -> dict:
    """验证登录态，返回 mtop 接口原始结果。"""
    return await H5Api(cookie).call("mtop.idle.web.user.page.head", {"self": True}, version="1.0")


async def check_ws_token(cookie: str) -> dict:
    """检查能否获取 WebSocket accessToken（风控时返回 CAPTCHA_NEEDED）。"""
    return await H5Api(cookie).get_ws_access_token()


def run_async(coro) -> dict:
    """安全执行协程，异常包装为失败结果。"""
    try:
        return asyncio.run(coro)
    except Exception as exc:
        return {"success": False, "error": type(exc).__name__, "ret": [str(exc)]}


def restart_service() -> None:
    """关闭旧服务并重新拉起 watchdog，让新配置生效。"""
    ps = (
        "Get-CimInstance Win32_Process -Filter \"Name like '%python%'\" | "
        "Where-Object { $_.CommandLine -match 'watchdog\\.py|run\\.py' } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], timeout=30, capture_output=True)
    time.sleep(2)
    subprocess.Popen(
        [str(PROJECT_ROOT / ".venv" / "Scripts" / "pythonw.exe"), str(PROJECT_ROOT / "watchdog.py")],
        cwd=str(PROJECT_ROOT),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )