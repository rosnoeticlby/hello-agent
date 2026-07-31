"""OpenAI 兼容 LLM 客户端（默认 DeepSeek，可换任意兼容端点）。"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

import httpx

from ..config import settings

logger = logging.getLogger(__name__)


class LLMClient:
    def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None, model: Optional[str] = None):
        self.base_url = (base_url or settings.get("llm.base_url", "")).rstrip("/")
        self.api_key = api_key or settings.get("llm.api_key", "")
        self.model = model or settings.get("llm.model", "deepseek-chat")
        self.timeout = float(settings.get("llm.timeout", 60))

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    async def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 800,
    ) -> Optional[str]:
        """返回文本回复；不可用或失败返回 None。"""
        if not self.available:
            logger.warning("未配置 LLM API Key，跳过 LLM 调用")
            return None
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
                resp = await client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            return (data.get("choices") or [{}])[0].get("message", {}).get("content")
        except Exception as exc:
            logger.warning("LLM 调用失败: %s", exc)
            return None

    async def chat_json(self, messages: List[Dict[str, str]], temperature: float = 0.2) -> Optional[Dict[str, Any]]:
        text = await self.chat(messages, temperature=temperature, max_tokens=1500)
        if not text:
            return None
        text = text.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.startswith("json"):
                text = text[4:]
        try:
            return json.loads(text)
        except Exception:
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end > start:
                try:
                    return json.loads(text[start : end + 1])
                except Exception:
                    pass
            logger.warning("LLM 返回非 JSON: %s", text[:200])
            return None
