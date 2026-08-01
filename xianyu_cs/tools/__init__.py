# -*- coding: utf-8 -*-
"""闲鱼账号辅助工具：扫码登录、过滑块、配置写入。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Optional

from ..config import PROJECT_ROOT


def cookie_join(base: str, extra: str) -> str:
    """合并两份 cookie 字符串，extra 中的同名键覆盖 base，保持 base 键顺序。"""
    merged: Dict[str, str] = {}
    for source in (base, extra):
        for part in source.split(";"):
            part = part.strip()
            if not part:
                continue
            name, sep, value = part.partition("=")
            if sep and name.strip():
                merged[name.strip()] = value.strip()
    return "; ".join(f"{k}={v}" for k, v in merged.items())


def write_cookie_to_config(cookie: str, path: Optional[Path] = None) -> bool:
    """行级替换 config.yaml 中 account.cookie 的引号内内容，保留注释与其它配置。"""
    cfg = path or PROJECT_ROOT / "config.yaml"
    if not cfg.exists():
        return False
    text = cfg.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    replaced = False
    out: list[str] = []
    for line in lines:
        m = re.match(r'^(\s*cookie:\s*")[^"]*(".*)$', line)
        if m and not replaced:
            out.append(m.group(1) + cookie.replace('"', "") + m.group(2) + "\n")
            replaced = True
        else:
            out.append(line)
    if not replaced:
        return False
    cfg.write_text("".join(out), encoding="utf-8")
    return True


def read_cookie_from_config(path: Optional[Path] = None) -> str:
    cfg = path or PROJECT_ROOT / "config.yaml"
    if not cfg.exists():
        return ""
    text = cfg.read_text(encoding="utf-8")
    m = re.search(r'^\s*cookie:\s*"([^"]*)"', text, re.MULTILINE)
    return m.group(1).strip() if m else ""


def save_captcha_url(url: str, account_id: str = "") -> None:
    """保存滑块验证 URL，供面板与工具展示。"""
    name = "captcha_url.txt" if not account_id else f"captcha_{account_id}.txt"
    out = PROJECT_ROOT / "data" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(url, encoding="utf-8")


def load_captcha_url(account_id: str = "") -> str:
    name = "captcha_url.txt" if not account_id else f"captcha_{account_id}.txt"
    out = PROJECT_ROOT / "data" / name
    try:
        return out.read_text(encoding="utf-8").strip() if out.exists() else ""
    except Exception:
        return ""

