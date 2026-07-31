"""配置加载：YAML + 环境变量覆盖。

优先级：环境变量 > config.yaml > 内置默认值。
密钥类配置（cookie、api_key）建议使用环境变量，避免明文落盘：
  XIANYU_COOKIE、LLM_API_KEY
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULTS: Dict[str, Any] = {
    "account": {
        "cookie": "",
        "poll_interval": 5,
        "order_poll_interval": 120,
    },
    "llm": {
        "base_url": "https://api.deepseek.com/v1",
        "api_key": "",
        "model": "deepseek-chat",
        "timeout": 60,
    },
    "knowledge": {"file": str(PROJECT_ROOT / "xianyu_cs" / "kb" / "knowledge.json")},
    "agent": {
        "auto_reply": True,
        "reply_min_interval": 3,
        "max_context_messages": 20,
        "quote_padding": 0.05,
        "system_prompt_file": "",
    },
    "orders": {
        "auto_confirm_shipment": {
            "enabled": False,
            "dry_run": True,
            "max_amount": 1000,
            "virtual_keywords": [
                "源码", "虚拟", "代做", "资料", "设计", "文档", "教程",
                "代写", "开发", "服务", "程序", "脚本", "网页", "系统",
            ],
            "confirm_after_minutes": 1,
            "max_pages": 3,
        }
    },
    "projects": {
        "root_dir": "E:/projects",
        "auto_start_simple": True,
        "max_simple_price": 500,
        "llm_generate": True,
    },
    "web": {"enabled": True, "host": "127.0.0.1", "port": 8899, "token": ""},
    "watchdog": {"restart_delay": 10},
}

_ENV_OVERRIDES = {
    "account.cookie": "XIANYU_COOKIE",
    "llm.api_key": "LLM_API_KEY",
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


class Settings:
    """带点路径访问的配置对象。"""

    def __init__(self, data: Dict[str, Any]):
        self._data = data

    def __getattr__(self, name: str) -> Any:
        try:
            return Settings(self._data[name]) if isinstance(self._data[name], dict) else self._data[name]
        except KeyError:
            raise AttributeError(name)

    def get(self, dotted: str, default: Any = None) -> Any:
        cur: Any = self._data
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def as_dict(self) -> Dict[str, Any]:
        return self._data

    @property
    def cookie(self) -> str:
        return str(self.get("account.cookie", "") or "").strip()

    @property
    def cookie_ready(self) -> bool:
        return len(self.cookie) > 50


def _load_config() -> Settings:
    data = _deep_merge(DEFAULTS, {})
    cfg_path = PROJECT_ROOT / "config.yaml"
    if cfg_path.exists():
        try:
            with open(cfg_path, "r", encoding="utf-8") as fh:
                loaded = yaml.safe_load(fh) or {}
            data = _deep_merge(data, loaded)
        except Exception as exc:
            import logging
            logging.getLogger("config").warning("config.yaml 解析失败，使用默认配置: %s", exc)
    for dotted, env_name in _ENV_OVERRIDES.items():
        value = os.environ.get(env_name)
        if value is not None and str(value).strip():
            cur = data
            parts = dotted.split(".")
            for part in parts[:-1]:
                cur = cur[part]
            cur[parts[-1]] = str(value).strip()
    return Settings(data)


settings = _load_config()
