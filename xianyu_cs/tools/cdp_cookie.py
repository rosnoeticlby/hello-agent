# -*- coding: utf-8 -*-
"""闲鱼 Cookie 提取工具（CDP 方案）。

背景
----
新版 Edge/Chrome 的 Cookie 使用 v20 App-Bound 加密，无法通过 SQLite + DPAPI
直接解密（见 extract.py）。本模块改用 Chrome DevTools Protocol（CDP）：
以 --remote-debugging-port 启动浏览器，通过 Network.getAllCookies 读取
浏览器内存中的明文 Cookie（含 HttpOnly/Secure 与 x5sec）。

用法
----
  python cdp_cookie.py               启动 CDP 浏览器 -> 自动打开滑块页/消息页 ->
                                     人工过滑块后回车 -> 提取 Cookie -> 写配置
  python cdp_cookie.py --direct      直接导航 goofish 首页提取 Cookie（不等待滑块）
  python cdp_cookie.py --yes         不确认直接杀掉已运行的浏览器（配合 --direct）
  python cdp_cookie.py --no-verify   跳过登录态验证
  python cdp_cookie.py --restart     提取完成后自动重启客服服务
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from ..config import PROJECT_ROOT
from . import read_cookie_from_config, write_cookie_to_config
from .captcha import refresh_captcha_url
from .service import check_ws_token, restart_service, run_async, verify_login

LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", "") or "")

BROWSER_CANDIDATES = [
    ("Microsoft Edge", Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
    ("Microsoft Edge", Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
    ("Microsoft Edge", LOCALAPPDATA / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
    ("Google Chrome", Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Google" / "Chrome" / "Application" / "chrome.exe"),
    ("Google Chrome", Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe"),
    ("Google Chrome", LOCALAPPDATA / "Google" / "Chrome" / "Application" / "chrome.exe"),
]
DEFAULT_EDGE_USER_DATA = LOCALAPPDATA / "Microsoft" / "Edge" / "User Data"
DEFAULT_CHROME_USER_DATA = LOCALAPPDATA / "Google" / "Chrome" / "User Data"
HOST_MARKERS = ("goofish", "xianyu", "taobao", "alibaba")
GOOFISH_HOME = "https://www.goofish.com/"
GOOFISH_MSG = "https://www.goofish.com/message"


# ---------- 浏览器定位与生命周期 ----------

def find_browser():
    for label, path in BROWSER_CANDIDATES:
        if path.exists():
            return label, path
    return None, None


def is_running(process_name: str) -> bool:
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"(Get-Process -Name {process_name} -ErrorAction SilentlyContinue | Measure-Object).Count"],
            capture_output=True, text=True, timeout=15,
        )
        return (out.stdout or "").strip().isdigit() and int((out.stdout or "").strip()) > 0
    except Exception:
        return False


def kill_browser(process_name: str) -> None:
    subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"Get-Process -Name {process_name} -ErrorAction SilentlyContinue | Stop-Process -Force"],
        capture_output=True, timeout=30,
    )


def launch_browser(browser: Path, port: int, user_data: Path) -> subprocess.Popen:
    args = [
        str(browser),
        f"--remote-debugging-port={port}",
        f"--user-data-dir={user_data}",
        "--remote-allow-origins=*",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------- CDP HTTP ----------

def http_json(url: str, method: str = "GET", timeout: float = 5):
    req = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def wait_cdp(port: int, timeout: float = 45):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            info = http_json(f"http://127.0.0.1:{port}/json/version", timeout=3)
            if info.get("Browser"):
                return info
        except Exception as exc:
            last = exc
        time.sleep(0.5)
    raise RuntimeError(f"CDP 端口 {port} 等待超时（最后错误: {last})")


def list_pages(port: int):
    return [t for t in http_json(f"http://127.0.0.1:{port}/json/list", timeout=5) if t.get("type") == "page"]


def create_target(port: int, url: str):
    try:
        return http_json(f"http://127.0.0.1:{port}/json/new?{urllib.parse.quote(url, safe='')}", method="PUT", timeout=8)
    except Exception:
        return http_json(f"http://127.0.0.1:{port}/json/new?{url}", method="PUT", timeout=8)


def pick_page_ws(port: int) -> str:
    pages = list_pages(port)
    if pages:
        return pages[0].get("webSocketDebuggerUrl") or ""
    target = create_target(port, "about:blank")
    return (target or {}).get("webSocketDebuggerUrl") or ""


# ---------- CDP WebSocket ----------

def ws_json_call(ws_url: str, msg_id: int, method: str, params=None, timeout: float = 30):
    import websocket
    ws = websocket.create_connection(ws_url, timeout=timeout)
    try:
        ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
        while True:
            raw = ws.recv()
            if not raw:
                continue
            data = json.loads(raw)
            if data.get("id") == msg_id:
                return data.get("result") or {}
    finally:
        try:
            ws.close()
        except Exception:
            pass


def fetch_all_cookies(ws_url: str) -> list:
    result = ws_json_call(ws_url, 1, "Network.getAllCookies")
    return result.get("cookies", []) or []


def navigate(ws_url: str, url: str) -> None:
    ws_json_call(ws_url, 2, "Page.enable")
    ws_json_call(ws_url, 3, "Page.navigate", {"url": url})


def close_browser(ws_url: str) -> None:
    try:
        import websocket
        ws = websocket.create_connection(ws_url, timeout=5)
        ws.send(json.dumps({"id": 99, "method": "Browser.close"}))
        ws.close()
        time.sleep(1.5)
    except Exception:
        pass


# ---------- Cookie 处理 ----------

def host_match(host: str) -> bool:
    h = (host or "").lower()
    return any(m in h for m in HOST_MARKERS)


def filter_cookies(cookies: list) -> list:
    return [c for c in cookies if host_match(c.get("domain") or "")]


def build_cookie_string(cookies: list):
    """按 name 去重：同名列取 host 更具体 / path 更长 / 不过期 / value 更长的那个。"""
    best = {}
    for c in cookies:
        name = (c.get("name") or "").strip()
        if not name:
            continue
        host = (c.get("domain") or "").lstrip(".")
        path = c.get("path") or "/"
        expires = c.get("expires") or -1
        value = c.get("value") or ""
        score = (host.count("."), len(path), expires, len(value))
        if name not in best or score > best[name][0]:
            best[name] = (score, host, value)
    parts = []
    stats = {"count": 0, "x5sec": False, "mh5tk": False, "unb": False}
    for name in sorted(best):
        _, host, value = best[name]
        parts.append(f"{name}={value}")
        stats["count"] += 1
        if name == "x5sec":
            stats["x5sec"] = True
        elif name == "_m_h5_tk":
            stats["mh5tk"] = True
        elif name == "unb":
            stats["unb"] = True
    return "; ".join(parts), stats


# ---------- 配置读写与验证 ----------

def write_config(cookie: str) -> bool:
    return write_cookie_to_config(cookie)


def read_config_cookie() -> str:
    return read_cookie_from_config()


# ---------- 主流程 ----------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="提取闲鱼 Cookie（CDP 方案）")
    parser.add_argument("--direct", action="store_true", help="直接提取 Cookie，不等待过滑块")
    parser.add_argument("--yes", action="store_true", help="不确认直接关闭已运行的浏览器")
    parser.add_argument("--no-verify", action="store_true", help="跳过登录态与令牌验证")
    parser.add_argument("--restart", action="store_true", help="提取完成后自动重启客服服务")
    parser.add_argument("--port", type=int, default=9222)
    args = parser.parse_args(argv)

    print("=" * 58)
    print("提取闲鱼 Cookie（CDP 方案）")
    print("=" * 58)

    label, browser = find_browser()
    if not browser:
        print("未检测到 Edge/Chrome（推荐 Microsoft Edge，闲鱼登录态在 Edge 中）")
        return 1
    proc_name = "msedge" if "Edge" in label else "chrome"
    user_data = DEFAULT_EDGE_USER_DATA if "Edge" in label else DEFAULT_CHROME_USER_DATA
    print(f"检测到浏览器: {label}")
    print(f"用户目录:   {user_data}")
    if not user_data.exists():
        print(f"用户目录不存在: {user_data}")
        return 1

    if is_running(proc_name):
        if not args.yes:
            try:
                input("浏览器正在运行，提取期间需要占用其用户目录。继续将自动关闭浏览器（回车确认 / Ctrl+C 取消）...")
            except KeyboardInterrupt:
                print("\n已取消")
                return 2
        print("正在关闭浏览器...")
        kill_browser(proc_name)
        time.sleep(2)

    try:
        http_json(f"http://127.0.0.1:{args.port}/json/version", timeout=2)
        print(f"端口 {args.port} 已被占用（疑似已有 CDP 实例），请换 --port 或先关闭占用进程")
        return 1
    except Exception:
        pass

    print("正在启动 CDP 浏览器...")
    launch_browser(browser, args.port, user_data)
    ws_url = ""
    try:
        info = wait_cdp(args.port, timeout=45)
        print(f"CDP 已就绪: {info.get('Browser')}")
        ws_url = pick_page_ws(args.port)
        if not ws_url:
            print("未找到页面 target，无法提取 Cookie")
            return 1

        if not args.direct:
            url, needed = refresh_captcha_url()
            if needed and url:
                print("检测到风控滑块，正在打开滑块验证页...")
                try:
                    create_target(args.port, url)
                except Exception as exc:
                    print(f"滑块页打开失败: {exc}（可稍后手动打开 data/captcha_url.txt 中的链接）")
            print("正在打开闲鱼消息页（登录后进入消息页同样会触发滑块）...")
            try:
                create_target(args.port, GOOFISH_MSG)
            except Exception as exc:
                print(f"消息页打开失败: {exc}")
            print()
            print("请在浏览器中完成滑块验证：")
            print("  1. 打开滑块页/消息页后，拖动滑块完成验证（可多试几次）")
            print("  2. 确认能进入消息列表（聊天记录可见）")
            print("  3. 完成后回到本窗口按回车继续")
            try:
                input(">>> 滑块完成后按回车继续...")
            except KeyboardInterrupt:
                print("\n已取消")
                return 2
        else:
            print("直接导航 goofish 首页提取 Cookie...")
            try:
                navigate(ws_url, GOOFISH_HOME)
                time.sleep(6)
            except Exception as exc:
                print(f"导航失败: {exc}")
                time.sleep(4)

        print("正在提取 Cookie...")
        all_cookies = fetch_all_cookies(ws_url)
        matched = filter_cookies(all_cookies)
        cookie_str, stats = build_cookie_string(matched)
        print(f"共获取 {len(all_cookies)} 个 Cookie：匹配 {len(matched)} 个，写入 {stats['count']} 个")
        print(f"关键 Cookie: x5sec={'✓' if stats['x5sec'] else '✗'}  _m_h5_tk={'✓' if stats['mh5tk'] else '✗'}  unb={'✓' if stats['unb'] else '✗'}")
        if len(cookie_str) < 30 or not stats["unb"]:
            print("提取到的 Cookie 不完整（缺少 unb 或字段过少），请先在浏览器中登录闲鱼")
            return 1

        old = read_config_cookie()
        if not write_config(cookie_str):
            print("config.yaml 未找到 cookie 行，写入失败")
            return 1
        print(f"已写入 config.yaml（Cookie 长度 {len(cookie_str)}）")

        if args.no_verify:
            print("已跳过验证（--no-verify）")
        else:
            print("正在验证登录态...")
            result = run_async(verify_login(cookie_str))
            if not result.get("success"):
                print("验证失败 ->", result.get("error"), result.get("ret"))
                if old and old != cookie_str:
                    write_config(old)
                    print("已回滚旧 Cookie")
                return 3
            print("验证通过")
            token = run_async(check_ws_token(cookie_str))
            if token.get("success"):
                print("令牌获取成功，WS 通道可用")
            else:
                print("令牌获取失败 ->", token.get("error"), token.get("ret"))
                if token.get("error") == "CAPTCHA_NEEDED":
                    print("提示：可在过滑块后重试 --direct 提取完整 Cookie")
                print("若 Cookie 缺少 x5sec，消息通道可能仍会进入 token_failed 状态")

        print("Cookie 已更新，服务会在 10 秒内自动重连")
        if args.restart:
            print("正在重启服务...")
            restart_service()
        return 0
    finally:
        if ws_url:
            close_browser(ws_url)
        kill_browser(proc_name)


if __name__ == "__main__":
    sys.exit(main())