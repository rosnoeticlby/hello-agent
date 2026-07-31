# -*- coding: utf-8 -*-
"""过滑块辅助工具（双击 过滑块.bat 或 python captcha_helper.py）。

步骤：
  1. 打开系统捕获的滑块验证页（闲鱼对消息通道的风控滑块）
  2. 打开闲鱼网页版消息页，完成页面上的验证
  3. 提示用户关闭浏览器后运行「提取闲鱼Cookie.bat」重新导出 Cookie
"""
from __future__ import annotations

import asyncio
import webbrowser

from ..channel.h5_api import H5Api
from . import load_captcha_url, read_cookie_from_config

GOOFISH_MSG_URL = "https://www.goofish.com/message"


def refresh_captcha_url() -> tuple:
    """实时调用一次消息令牌接口，抓取最新滑块链接（一次性，短时效）。

    返回 (url, captcha_needed) — captcha_needed=False 表示令牌获取成功，风控已解除。
    """
    cookie = read_cookie_from_config()
    if not cookie:
        return "", False
    api = H5Api(cookie)

    async def _call():
        return await api.get_ws_access_token()

    try:
        result = asyncio.run(_call())
    except Exception:
        return load_captcha_url(), True
    if result.get("success"):
        return "", False
    return load_captcha_url(), True


def main() -> int:
    print("=" * 56)
    print("闲鱼消息通道风控 - 过滑块向导")
    print("=" * 56)
    url, needed = refresh_captcha_url()
    if not needed:
        print("消息令牌获取成功，风控似乎已解除，无需过滑块。")
        print("请检查面板 http://127.0.0.1:8899 状态。")
    elif url:
        print("已实时刷新滑块链接（刚刚生成，几分钟内有效）……")
        print(f"滑块页: {url}")
    else:
        print("未能生成滑块链接（Cookie 可能未配置），将直接打开消息页。")
    print("\n正在打开闲鱼网页版消息页（登录后进入消息页同样会触发滑块）……")
    print(f"消息页: {GOOFISH_MSG_URL}")
    print()
    print("请按以下步骤操作：")
    print("  1. 确保浏览器已登录闲鱼（未登录请先登录 goofish.com）")
    print("  2. 在打开的页面中完成滑块/验证码（可多试几次直到进入消息列表）")
    print("  3. 确认消息列表能正常加载（聊天记录可见）")
    print("  4. 完全关闭浏览器（否则 Cookie 数据库被锁定无法读取）")
    print("  5. 双击「提取闲鱼Cookie.bat」重新导出 Cookie")
    print("  6. 系统会自动检测 Cookie 更新并重连消息通道（约 10 秒内）")
    print("注意：滑块验证必须在浏览器里完成，通过后 x5sec 会写入 Cookie。")
    if url:
        webbrowser.open(url)
    webbrowser.open(GOOFISH_MSG_URL)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())