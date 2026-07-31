# -*- coding: utf-8 -*-
"""一键提取闲鱼 Cookie（Edge/Chrome，DPAPI v10 方案）并写入 config.yaml。

注意：新版 Edge/Chrome 的 Cookie 使用 v20 App-Bound 加密，本工具无法解密；
此类情况请改用 cdp_cookie.py（CDP 方案）。

用法：
  1. 用 Edge/Chrome 打开 https://www.goofish.com 并登录闲鱼（扫码即可）
  2. 完全关闭浏览器（否则 Cookie 数据库被锁定）
  3. 双击「提取闲鱼Cookie.bat」或运行: python extract_cookie.py
"""
from __future__ import annotations

import asyncio
import base64
import ctypes
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

from ..config import PROJECT_ROOT
from . import write_cookie_to_config
from .service import restart_service, run_async, verify_login

CONFIG = PROJECT_ROOT / "config.yaml"
LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", ""))
BROWSERS = [
    ("Microsoft Edge", LOCALAPPDATA / "Microsoft" / "Edge" / "User Data"),
    ("Google Chrome", LOCALAPPDATA / "Google" / "Chrome" / "User Data"),
]
HOST_LIKE = ("%goofish%", "%xianyu%", "%taobao%", "%alibaba%")


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def dpapi(data: bytes) -> bytes:
    blob_in = DATA_BLOB(len(data), ctypes.cast(ctypes.create_string_buffer(data), ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    ):
        raise OSError(f"CryptUnprotectData failed: {ctypes.get_last_error()}")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def load_aes_key(local_state: Path):
    try:
        enc = json.loads(local_state.read_text(encoding="utf-8"))["os_crypt"]["encrypted_key"]
        raw = base64.b64decode(enc)
        return dpapi(raw[5:]) if raw.startswith(b"DPAPI") else None
    except Exception:
        return None


def decrypt_value(enc_value: bytes, aes_key: bytes) -> str:
    if not enc_value:
        return ""
    if enc_value.startswith(b"v10"):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        nonce, ct = enc_value[3:15], enc_value[15:]
        return AESGCM(aes_key).decrypt(nonce, ct, None).decode("utf-8", "replace")
    if enc_value.startswith(b"v11") or enc_value.startswith(b"v20"):
        raise NotImplementedError("该 cookie 使用新版 App-Bound 加密，请改用 CDP 方案（cdp_cookie.py）")
    return dpapi(enc_value).decode("utf-8", "replace")


def collect_from(root: Path, aes_key: bytes, found: dict, notes: list) -> None:
    """扫描一个浏览器 User Data 目录下的所有 profile。"""
    if not root.exists():
        return
    local_state = root / "Local State"
    key = aes_key or load_aes_key(local_state)
    for profile_dir in sorted(root.glob("*/Network/Cookies")):
        db = profile_dir
        tmp = Path(tempfile.gettempdir()) / f"xy_cookies_{profile_dir.parent.parent.name}.db"
        try:
            shutil.copy2(db, tmp)
        except Exception:
            notes.append(f"{root.name}/{profile_dir.parent.parent.name}: 数据库被浏览器占用，请关闭浏览器后重试")
            continue
        try:
            con = sqlite3.connect(tmp)
            rows = con.execute(
                "SELECT host_key, name, path, encrypted_value, last_access_utc, creation_utc "
                "FROM cookies WHERE host_key LIKE ? OR host_key LIKE ? OR host_key LIKE ? OR host_key LIKE ? "
                "ORDER BY host_key, path",
                HOST_LIKE,
            ).fetchall()
            con.close()
        except Exception as exc:
            notes.append(f"{profile_dir.parent.parent.name}: 读取失败 {exc}")
            continue
        for host_key, name, path, enc, last_access, creation in rows:
            if not name or not enc:
                continue
            try:
                value = decrypt_value(enc, key)
            except NotImplementedError as exc:
                notes.append(f"{host_key}: {exc}")
                continue
            except Exception:
                continue
            cur = found.get(name)
            score = (host_key.count("."), len(path), last_access)
            if cur is None or score > cur[1]:
                found[name] = ((host_key, path), score, value)
        try:
            os.remove(tmp)
        except Exception:
            pass


def write_config(cookie: str) -> None:
    if not write_cookie_to_config(cookie):
        raise RuntimeError("config.yaml 中未找到 cookie 字段")


def main() -> None:
    print("=" * 50)
    print("提取闲鱼 Cookie")
    print("=" * 50)
    if CONFIG.exists():
        cur = re.search(r"cookie:\s*[\"']?([^\"'\n]*)", CONFIG.read_text(encoding="utf-8"))
        if cur and len(cur.group(1).strip()) > 50:
            print(f"当前已配置 Cookie（长度 {len(cur.group(1).strip())}），将覆盖更新。")

    found: dict = {}
    notes = []
    for label, root in BROWSERS:
        print(f"扫描 {label} ...")
        collect_from(root, None, found, notes)

    if not found:
        print("\n未找到闲鱼相关 Cookie。请先:")
        print("  1. 用 Edge/Chrome 打开 https://www.goofish.com 并扫码登录闲鱼")
        print("  2. 完全关闭浏览器窗口")
        print("  3. 重新双击本脚本")
        for n in notes:
            print("  -", n)
        return

    cookie = "; ".join(f"{name}={info[2]}" for name, info in found.items())
    print(f"\n共提取 {len(found)} 个 Cookie 字段（长度 {len(cookie)}）")
    write_config(cookie)
    print("已写入 config.yaml -> account.cookie")

    print("\n正在验证登录状态 ...")
    result = run_async(verify_login(cookie))
    if result.get("success"):
        print("登录验证: 成功")
        restart_service()
    else:
        print("登录验证: 失败 ->", result.get("error"), result.get("ret"))
    print("\n完成。")


if __name__ == "__main__":
    sys.exit(main())