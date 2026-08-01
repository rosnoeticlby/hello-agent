"""账号配置存储：data/accounts.json 读写（线程安全）+ config.yaml 单账号迁移。"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import PROJECT_ROOT

logger = logging.getLogger(__name__)

ACCOUNTS_FILE = PROJECT_ROOT / "data" / "accounts.json"
CONFIG_PATH = PROJECT_ROOT / "config.yaml"
MIN_COOKIE_LEN = 50  # cookie 长度阈值，低于视为未配置
_lock = threading.RLock()  # 可重入：upsert_account 内部调用 save_accounts
_cache: Optional[Dict[str, Dict[str, Any]]] = None


class AccountNotFound(KeyError):
    pass


def _load_locked() -> Dict[str, Dict[str, Any]]:
    global _cache
    if _cache is not None:
        return _cache
    if not ACCOUNTS_FILE.exists():
        _cache = {}
        return _cache
    try:
        data = json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8"))
        accs = data.get("accounts", [])
        _cache = {a["id"]: a for a in accs if a.get("id")}
    except Exception as exc:
        logger.warning("accounts.json 解析失败: %s，已备份原文件", exc)
        try:
            ACCOUNTS_FILE.replace(ACCOUNTS_FILE.with_name(ACCOUNTS_FILE.name + ".bak"))
        except Exception:
            pass
        _cache = {}
    return _cache


def save_accounts() -> None:
    """把内存缓存写盘（临时文件 + 原子替换，避免半截 JSON）。"""
    with _lock:
        ACCOUNTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        payload = {"accounts": list(_load_locked().values())}
        tmp = ACCOUNTS_FILE.with_name(ACCOUNTS_FILE.name + ".tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(tmp, ACCOUNTS_FILE)


def load_accounts() -> List[Dict[str, Any]]:
    """重新从磁盘加载（清缓存后返回当前账号列表）。"""
    global _cache
    with _lock:
        _cache = None
        return [dict(a) for a in _load_locked().values()]


def list_accounts() -> List[Dict[str, Any]]:
    with _lock:
        return [dict(a) for a in _load_locked().values()]


def get_account(account_id: str) -> Dict[str, Any]:
    with _lock:
        acc = _load_locked().get(account_id)
        if acc is None:
            raise AccountNotFound(account_id)
        return dict(acc)


def upsert_account(account: Dict[str, Any]) -> Dict[str, Any]:
    with _lock:
        data = _load_locked()
        acc_id = account["id"]
        data[acc_id] = dict(account)
        save_accounts()
        return dict(data[acc_id])


def delete_account(account_id: str) -> None:
    with _lock:
        data = _load_locked()
        if account_id not in data:
            raise AccountNotFound(account_id)
        del data[account_id]
        save_accounts()


def new_account_id(cookie: str) -> str:
    """优先用 cookie 里的 unb 作 id，无 unb 时生成 uuid。"""
    from .channel.h5_api import extract_unb_from_cookie

    unb = extract_unb_from_cookie(cookie) or ""
    if unb and re.fullmatch(r"[A-Za-z0-9_-]+", unb):
        return unb
    return str(uuid.uuid4())


def _write_migrated_mark() -> None:
    """写迁移标记，防止用户删光账号后 config cookie 又自动迁回。"""
    try:
        mark = ACCOUNTS_FILE.with_name(".config_migrated")
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text("1", encoding="utf-8")
    except Exception as exc:
        logger.warning("写迁移标记失败: %s", exc)


def ensure_migrated() -> Optional[str]:
    """首次启动迁移：accounts.json 不存在或为空列表、且 config.yaml 有 cookie 时创建账号 1。
    迁移成功后写标记，后续启动不再重复迁移。
    返回账号 1 的 id（无则 None）。"""
    if ACCOUNTS_FILE.with_name(".config_migrated").exists():
        return None
    with _lock:
        if _load_locked():
            return None
        from .tools import read_cookie_from_config

        cookie = read_cookie_from_config(CONFIG_PATH)
        if not cookie or len(cookie) < MIN_COOKIE_LEN:
            return None
        acc_id = new_account_id(cookie)
        upsert_account(
            {
                "id": acc_id,
                "name": "账号 1",
                "cookie": cookie,
                "enabled": True,
                "auto_reply": False,
                "source": "config",
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
        _write_migrated_mark()
        logger.info("已从 config.yaml 迁移账号 1: id=%s", acc_id)
        return acc_id
