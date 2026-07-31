"""Cookie / Token 管理：读取配置、持久化刷新结果、登录态检查。

Cookie 来源优先级：环境变量 XIANYU_COOKIE > config.yaml account.cookie。
运行期间若 H5 接口返回更新后的 Set-Cookie（新 _m_h5_tk），会自动写回配置并落盘，
保证长期运行不掉线、不要求重新扫码。
"""
from __future__ import annotations

import logging
from pathlib import Path

import yaml

from ..config import PROJECT_ROOT, settings
from .h5_api import H5Api

logger = logging.getLogger(__name__)


class CookieManager:
    """Cookie 读写与持久化。"""

    def __init__(self, cookie: str = ""):
        self._cookie = (cookie or settings.cookie or "").strip()
        self._config_path = PROJECT_ROOT / "config.yaml"

    @property
    def cookie(self) -> str:
        return self._cookie

    @property
    def ready(self) -> bool:
        return len(self._cookie) > 50

    def unb(self) -> str:
        from .h5_api import extract_unb_from_cookie
        return extract_unb_from_cookie(self._cookie)

    def update(self, new_cookie: str) -> bool:
        """写入新 cookie（含 _m_h5_tk 刷新结果），返回是否发生变化。"""
        if not new_cookie or new_cookie == self._cookie:
            return False
        self._cookie = new_cookie
        try:
            self._persist()
        except Exception as exc:
            logger.warning("Cookie 持久化失败: %s", exc)
        return True

    def _persist(self) -> None:
        """将 cookie 写入 config.yaml（行级替换，保留注释与其它配置）。"""
        if not self._config_path.exists():
            return
        from ..tools import write_cookie_to_config
        if not write_cookie_to_config(self._cookie, self._config_path):
            logger.warning("config.yaml 未找到 account.cookie 行，Cookie 未持久化")

    async def check_login(self) -> dict:
        api = H5Api(self._cookie)
        result = await api.check_login()
        if result.get("success"):
            logger.info("闲鱼登录态正常 unb=%s", self.unb())
        else:
            logger.warning("闲鱼登录态异常: %s", result.get("error"))
        return result

    def apply_h5_cookie_update(self, result: dict) -> bool:
        """若 H5 调用返回了新 cookie，自动持久化。"""
        updated = result.get("cookie_updated")
        return bool(updated) and self.update(updated)
