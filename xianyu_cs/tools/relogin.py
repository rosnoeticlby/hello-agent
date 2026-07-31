# -*- coding: utf-8 -*-
"""闲鱼扫码重新登录：生成二维码 -> 手机闲鱼扫码 -> 获取新 Cookie。

流程：
  1. passport.goofish.com 生成二维码（无需登录态）
  2. 输出二维码图片并自动打开，等待手机闲鱼扫码确认
  3. 轮询登录状态，确认后收集完整 Cookie
  4. 用新 Cookie 调用 mtop 用户接口验证登录，补齐 unb / _m_h5_tk
  5. 写回 config.yaml（保留注释）
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
import webbrowser
from pathlib import Path
from typing import Dict, Optional, Tuple

import httpx
import qrcode

from ..channel.h5_api import H5Api, extract_unb_from_cookie
from ..config import PROJECT_ROOT
from . import cookie_join, read_cookie_from_config, write_cookie_to_config

logger = logging.getLogger(__name__)

PASSPORT_BASE = "https://passport.goofish.com"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)
MAX_ATTEMPTS = 120          # 最多等待 6 分钟
POLL_INTERVAL = 3           # 轮询间隔（秒）
QR_FINISHED = {"CONFIRMED", "CANCELED", "EXPIRED", "ERROR"}
QR_LABEL = {
    "NEW": "等待扫码",
    "SCANED": "已扫码，请在手机上确认",
    "CONFIRMED": "登录成功",
    "CANCELED": "用户取消",
    "EXPIRED": "二维码已过期",
    "ERROR": "二维码异常",
}


def _headers(referer: str = "https://www.goofish.com/") -> Dict[str, str]:
    return {
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": referer,
    }


async def generate_qr(client: httpx.AsyncClient) -> Dict:
    params = {
        "appName": "xianyu",
        "fromSite": "77",
        "appEntrance": "web",
        "isMobile": "false",
        "lang": "zh_CN",
    }
    resp = await client.get(
        f"{PASSPORT_BASE}/newlogin/qrcode/generate.do",
        params=params,
        headers=_headers(),
    )
    resp.raise_for_status()
    body = resp.json()
    data = (body.get("content") or {}).get("data") or {}
    if not data.get("codeContent"):
        raise RuntimeError(f"二维码生成失败: {body}")
    return data


async def query_qr(client: httpx.AsyncClient, t, ck) -> Dict:
    data = {
        "appName": "xianyu",
        "fromSite": "77",
        "t": str(t),
        "ck": str(ck),
        "appEntrance": "web",
        "mainPage": "false",
        "isMobile": "false",
        "lang": "zh_CN",
        "returnUrl": "",
        "umidTag": "SERVER",
        "isIframe": "true",
        "defaultView": "password",
        "bx_et": "not_loaded",
    }
    resp = await client.post(
        f"{PASSPORT_BASE}/newlogin/qrcode/query.do",
        data=data,
        headers=_headers(f"{PASSPORT_BASE}/qrcodeCheck.htm"),
    )
    resp.raise_for_status()
    body = resp.json()
    return (body.get("content") or {}).get("data") or {}


def show_qr(code_content: str) -> Path:
    """生成二维码 PNG 并调用系统看图打开。"""
    img = qrcode.make(code_content)
    out = PROJECT_ROOT / "data" / "login_qr.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    webbrowser.open(out.resolve().as_uri())
    return out


def collect_cookie(client: httpx.AsyncClient, base: str = "") -> str:
    """从 httpx 累积的 Cookies 收集 Cookie 头字符串。"""
    parts: list[str] = []
    for name, value in client.cookies.items():
        if name and value:
            parts.append(f"{name}={value}")
    return cookie_join(base, "; ".join(parts))


def _find_user_id_in_json(text) -> Optional[str]:
    """从 mtop 响应中提取 userId（支持 str 或 dict）。"""
    import json as _json
    if not isinstance(text, str):
        try:
            text = _json.dumps(text, ensure_ascii=False)
        except Exception:
            return None
    for key in ("userId", "userIdStr", "sellerUserId", "buyerUserId"):
        for m in re.finditer(rf'"{key}"\s*:\s*"?(\d{{8,20}})"?', text):
            return m.group(1)
    return None


async def verify_and_fix_cookie(cookie: str) -> Tuple[str, Optional[str]]:
    """用新 Cookie 调用户接口验证登录，返回 (最终cookie, unb)。

    H5Api 调用时会自动处理 _m_h5_tk 令牌刷新；若响应含 unb 信息则补进 cookie。
    """
    unb = extract_unb_from_cookie(cookie)
    api = H5Api(cookie)
    result = await api.call("mtop.idle.web.user.page.head", {"self": True}, version="1.0")
    refreshed = api.cookie
    updated = result.get("cookie_updated")
    if updated:
        refreshed = cookie_join(refreshed, updated)
    if result.get("success") and not unb:
        uid = _find_user_id_in_json(str(result.get("data") or {}))
        if uid:
            unb = uid
            refreshed = cookie_join(refreshed, f"unb={uid}")
    return refreshed, unb


async def relogin() -> Tuple[str, Optional[str]]:
    """完整扫码登录流程，成功返回 (cookie, unb)。"""
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        data = await generate_qr(client)
        code_content = str(data.get("codeContent") or "")
        t, ck = data.get("t"), data.get("ck")
        if not code_content or not t or not ck:
            raise RuntimeError("二维码参数不完整")
        png = show_qr(code_content)
        print(f"二维码已生成: {png}")
        print(f"手机闲鱼扫码链接: {code_content}")
        print("等待扫码（最多 6 分钟）...")

        last_status = ""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            await asyncio.sleep(POLL_INTERVAL)
            try:
                qdata = await query_qr(client, t, ck)
            except Exception as exc:
                print(f"[{attempt}] 查询失败: {exc}")
                continue
            status = str(qdata.get("qrCodeStatus") or "NEW")
            if status != last_status:
                print(f"[{attempt * POLL_INTERVAL}s] {QR_LABEL.get(status, status)}")
                last_status = status
            if status in QR_FINISHED:
                if status != "CONFIRMED":
                    raise RuntimeError(f"登录失败: {QR_LABEL.get(status, status)}")
                break
        else:
            raise RuntimeError("扫码超时")

        cookie = collect_cookie(client)
        if not cookie:
            raise RuntimeError("未获取到任何 Cookie")
        cookie, unb = await verify_and_fix_cookie(cookie)
        return cookie, unb


async def run() -> int:
    """CLI 入口。"""
    old_cookie = read_cookie_from_config()
    try:
        cookie, unb = await relogin()
    except Exception as exc:
        print(f"重新登录失败: {exc}")
        return 1
    if write_cookie_to_config(cookie):
        print("新 Cookie 已写入 config.yaml")
    else:
        print("警告：未能写入 config.yaml（请手动填写 account.cookie）")
    print(f"unb: {unb or '未知'}")
    print("请重启服务使配置生效（或运行 start.bat）。")
    if old_cookie and old_cookie != cookie:
        print("提示：如 WS 消息通道仍被风控，请打开闲鱼网页版消息页完成一次滑块后再提取 Cookie。")
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(asyncio.run(run()))
