"""闲鱼 H5 MTOP API 调用与签名。

协议实现改编自 XianYuPilo (Apache-2.0, https://github.com/dameng2026/XianYuPilo)：
- 签名算法: sign = MD5(token + "&" + t_ms + "&" + appKey + "&" + data)
- 令牌过期（FAIL_SYS_TOKEN_EXOIRED / FAIL_SYS_TOKEN_EMPTY）时从响应
  Set-Cookie 提取新 _m_h5_tk 并自动重试一次，无需重新登录。

支持的接口：
- mtop.taobao.idle.trade.merchant.sold.get       卖家订单列表
- mtop.taobao.idle.logistic.consign.dummy        确认发货（无需物流）
- mtop.idle.groupon.activity.seller.freeshipping 小刀订单免拼发货
- mtop.taobao.idlemessage.pc.login.token         获取 WebSocket accessToken
- mtop.taobao.idle.user.hasLogin                 检查登录态
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import uuid
from typing import Any, Dict, Optional

import httpx

from ..config import PROJECT_ROOT

logger = logging.getLogger(__name__)

APP_KEY = "34839810"
WS_BUSINESS_APP_KEY = "444e9908a51d1cb236a27862abc769c9"
H5_API_BASE = "https://h5api.m.goofish.com/h5"
JSV = "2.7.2"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)


def make_sign(token: str, t_ms: int, data_str: str) -> str:
    """生成 Mtop MD5 签名。"""
    raw = f"{token}&{t_ms}&{APP_KEY}&{data_str}"
    return hashlib.md5(raw.encode()).hexdigest()


def extract_token(m_h5_tk: str) -> Optional[str]:
    """从 _m_h5_tk 值中提取 token（第一个 _ 之前的部分）。"""
    if not m_h5_tk:
        return None
    idx = m_h5_tk.find("_")
    return m_h5_tk[:idx] if idx != -1 else m_h5_tk


def extract_m_h5_tk_from_cookie(cookie_str: str) -> str:
    match = re.search(r"_m_h5_tk=([^;]+)", cookie_str or "")
    return match.group(1) if match else ""


def extract_unb_from_cookie(cookie_str: str) -> str:
    match = re.search(r"unb=([^;]+)", cookie_str or "")
    return match.group(1) if match else ""


def generate_device_id(unb: str) -> str:
    """生成与账号 unb 绑定的稳定设备 ID（UUID 形式，token 刷新后保持不变）。"""
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"xianyu-bishi-cs::{unb}"))


def _build_headers(cookie_str: str) -> Dict[str, str]:
    return {
        "User-Agent": UA,
        "Accept": "application/json",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Content-Type": "application/x-www-form-urlencoded",
        "Cookie": cookie_str.replace("\n", "").replace("\r", ""),
        "Referer": "https://www.goofish.com/",
        "Origin": "https://www.goofish.com",
    }


def _is_token_expired_error(ret_list) -> bool:
    if not ret_list:
        return False
    ret_str = str(ret_list)
    return any(
        marker in ret_str
        for marker in ("FAIL_SYS_TOKEN_EXOIRED", "FAIL_SYS_TOKEN_EMPTY", "令牌过期", "令牌为空")
    )


def _is_session_expired(ret_list) -> bool:
    if not ret_list:
        return False
    ret_str = str(ret_list)
    return "FAIL_SYS_SESSION_EXPIRED" in ret_str or "SESSION_EXPIRED" in ret_str


def _is_captcha(ret_list) -> bool:
    if not ret_list:
        return False
    ret_str = str(ret_list)
    return "FAIL_SYS_USER_VALIDATE" in ret_str or "RGV587" in ret_str or "CAPTCHA" in ret_str


class H5Api:
    """闲鱼 H5 API 客户端（无状态；cookie 由外部 auth 模块持久化）。"""

    def __init__(self, cookie_str: str):
        self.cookie = cookie_str or ""

    # ---------- 基础调用 ----------

    async def call(
        self,
        api_name: str,
        data_map: Optional[Dict[str, Any]] = None,
        version: str = "1.0",
        timeout: float = 20,
        extra_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """调用 MTOP 接口，令牌过期时刷新 Cookie 并重试一次。

        返回 {"success": bool, "data": ..., "ret": [...], "cookie_updated": bool}
        """
        result = await self._do_call(api_name, data_map, version, timeout, extra_params)
        if result.get("success"):
            return result
        if _is_token_expired_error(result.get("ret")):
            updated = result.get("cookie_updated")
            if updated:
                logger.info("MTOP 令牌过期，已刷新 Cookie 重试: api=%s", api_name)
                self.cookie = updated
                return await self._do_call(api_name, data_map, version, timeout, extra_params)
        return result

    async def _do_call(
        self,
        api_name: str,
        data_map: Optional[Dict[str, Any]],
        version: str,
        timeout: float,
        extra_params: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        m_h5_tk = extract_m_h5_tk_from_cookie(self.cookie)
        token = extract_token(m_h5_tk) or ""  # 无令牌时用空牌发起请求，服务器会种 _m_h5_tk 并由 call() 自动重试

        data_str = json.dumps(data_map or {}, separators=(",", ":"), ensure_ascii=False)
        t_ms = int(time.time() * 1000)
        sign = make_sign(token, t_ms, data_str)

        params = {
            "jsv": JSV,
            "appKey": APP_KEY,
            "t": str(t_ms),
            "sign": sign,
            "v": version,
            "type": "originaljson",
            "dataType": "json",
            "timeout": "20000",
            "api": api_name,
            "sessionOption": "AutoLoginOnly",
        }
        if extra_params:
            params.update(extra_params)

        url = f"{H5_API_BASE}/{api_name}/{version}/"
        try:
            async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
                resp = await client.post(
                    url, params=params, data={"data": data_str}, headers=_build_headers(self.cookie)
                )
            result = resp.json()
        except httpx.TimeoutException:
            return {"success": False, "error": "TIMEOUT", "ret": [], "cookie_updated": None}
        except Exception as exc:
            logger.warning("MTOP 请求异常 api=%s error=%s", api_name, type(exc).__name__)
            return {"success": False, "error": "REQUEST_FAILED", "ret": [], "cookie_updated": None}

        updated_cookie = self._merge_set_cookie(self.cookie, resp)
        ret = result.get("ret", []) or []
        ret_str = " ".join(ret) if isinstance(ret, list) else str(ret)
        if ret and ret[0].startswith("SUCCESS"):
            return {"success": True, "data": result.get("data", {}), "ret": ret, "cookie_updated": updated_cookie}
        if _is_session_expired(ret):
            return {"success": False, "error": "SESSION_EXPIRED", "ret": ret, "cookie_updated": updated_cookie}
        if _is_captcha(ret):
            self._save_captcha_url(result)
            return {"success": False, "error": "CAPTCHA_NEEDED", "ret": ret, "cookie_updated": updated_cookie}
        return {"success": False, "error": "PLATFORM_REJECTED", "ret": ret, "cookie_updated": updated_cookie}

    @staticmethod
    def _merge_set_cookie(cookie_str: str, resp: httpx.Response) -> Optional[str]:
        """从响应 Set-Cookie 提取更新后的 cookie；无更新返回 None。"""
        updates: Dict[str, str] = {}
        for header in resp.headers.get_list("set-cookie"):
            part = header.split(";")[0]
            name, sep, value = part.partition("=")
            if sep and name.strip() and value:
                updates[name.strip()] = value.strip()
        if not updates:
            return None
        current = {}
        for part in cookie_str.split(";"):
            name, sep, value = part.strip().partition("=")
            if sep and name:
                current[name.strip()] = value.strip()
        changed = False
        for name, value in updates.items():
            if current.get(name) != value:
                current[name] = value
                changed = True
        if not changed:
            return None
        return "; ".join(f"{k}={v}" for k, v in current.items() if k)

    @staticmethod
    def _save_captcha_url(result: Dict[str, Any]) -> None:
        """风控时保存滑块验证 URL，供面板与工具提示。"""
        try:
            url = (result.get("data") or {}).get("url")
            if not url or not isinstance(url, str) or "punish" not in url:
                return
            out = PROJECT_ROOT / "data" / "captcha_url.txt"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(url, encoding="utf-8")
        except Exception:
            pass

    # ---------- 业务接口 ----------

    async def check_login(self) -> Dict[str, Any]:
        """检查登录态。成功返回 {"success": True, "data": {...}}。"""
        return await self.call("mtop.taobao.idle.user.hasLogin", {})

    async def fetch_sold_orders(
        self, page_number: int = 1, page_size: int = 30, query_code: str = "ALL"
    ) -> Dict[str, Any]:
        """拉取卖家订单列表。

        返回 {"success": True, "items": [...], "nextPage": bool, "totalCount": int}
        """
        result = await self.call(
            "mtop.taobao.idle.trade.merchant.sold.get",
            {
                "pageNumber": page_number,
                "rowsPerPage": page_size,
                "orderIds": "",
                "queryCode": query_code,
                "orderSearchParam": "{}",
            },
        )
        if not result.get("success"):
            return result
        module = result.get("data", {}).get("module", {}) or {}
        return {
            "success": True,
            "items": module.get("items", []),
            "nextPage": str(module.get("nextPage", "")).lower() == "true",
            "totalCount": int(module.get("totalCount") or 0),
            "cookie_updated": result.get("cookie_updated"),
        }

    async def confirm_shipment(self, order_id: str) -> Dict[str, Any]:
        """确认发货（无需物流，虚拟商品适用）。

        接口: mtop.taobao.idle.logistic.consign.dummy
        """
        return await self.call(
            "mtop.taobao.idle.logistic.consign.dummy",
            {"orderId": str(order_id), "tradeText": "", "picList": [], "newUnconsign": True},
        )

    async def confirm_freeshipping(self, order_id: str, item_id: Any, buyer_id: Any) -> Dict[str, Any]:
        """小刀订单免拼发货。

        接口: mtop.idle.groupon.activity.seller.freeshipping
        """
        item_numeric = self._normalize_numeric_id(item_id)
        buyer_numeric = self._normalize_numeric_id(buyer_id)
        if item_numeric is None or buyer_numeric is None:
            return {"success": False, "error": "INVALID_ITEM_OR_BUYER_ID", "ret": []}
        return await self.call(
            "mtop.idle.groupon.activity.seller.freeshipping",
            {
                "bizOrderId": str(order_id),
                "itemId": item_numeric,
                "buyerId": buyer_numeric,
            },
        )

    async def get_ws_access_token(self) -> Dict[str, Any]:
        """获取 WebSocket 连接所需的 accessToken。"""
        unb = extract_unb_from_cookie(self.cookie)
        data_map = {"appKey": WS_BUSINESS_APP_KEY, "deviceId": generate_device_id(unb)}
        extra = {
            "accountSite": "xianyu",
            "spm_cnt": "a21ybx.im.0.0",
            "spm_pre": "a21ybx.home.sidebar.1.4c053da6vYwnmf",
        }
        result = await self.call(
            "mtop.taobao.idlemessage.pc.login.token",
            data_map,
            version="1.0",
            extra_params=extra,
        )
        if result.get("success"):
            access_token = (result.get("data") or {}).get("accessToken")
            if access_token:
                return {"success": True, "access_token": access_token, "cookie_updated": result.get("cookie_updated")}
        return {"success": False, "error": result.get("error", "NO_TOKEN"), "ret": result.get("ret", [])}

    @staticmethod
    def _normalize_numeric_id(value: Any) -> Optional[int]:
        if value is None:
            return None
        text = str(value).strip()
        if text.endswith("@goofish"):
            text = text[:-8]
        text = re.sub(r"\D", "", text)
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return None
