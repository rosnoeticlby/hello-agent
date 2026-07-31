"""知识库加载与校验。"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..config import PROJECT_ROOT, settings

logger = logging.getLogger(__name__)

DEFAULT_FILE = PROJECT_ROOT / "xianyu_cs" / "kb" / "knowledge.json"


class KnowledgeBase:
    """毕设知识库：项目类型、报价、FAQ、模板。"""

    def __init__(self, data: Dict[str, Any]):
        self.data = data
        self.project_types: List[Dict[str, Any]] = data.get("project_types", [])
        self.complexity_levels: Dict[str, Dict[str, Any]] = data.get("complexity_levels", {})
        self.complexity_keywords: Dict[str, List[str]] = data.get("complexity_keywords", {})
        self.addons: List[Dict[str, Any]] = data.get("addons", [])
        self.faq: List[Dict[str, str]] = data.get("faq", [])
        self.templates: Dict[str, str] = data.get("reply_templates", {})

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "KnowledgeBase":
        file = Path(path or settings.get("knowledge.file", "") or DEFAULT_FILE)
        if not file.is_absolute():
            file = PROJECT_ROOT / file
        with open(file, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        validate_knowledge(data)
        return cls(data)

    def match_project_type(self, text: str) -> Optional[Dict[str, Any]]:
        """按关键词匹配项目类型；返回命中类型（未命中返回 None）。"""
        text_lower = text.lower()
        best: Optional[Dict[str, Any]] = None
        best_hits = 0
        for ptype in self.project_types:
            hits = sum(1 for kw in ptype.get("keywords", []) if kw.lower() in text_lower)
            if hits > best_hits:
                best_hits = hits
                best = ptype
        return best

    def judge_complexity(self, text: str) -> str:
        """规则判断复杂度：复杂 > 中等 > 简单 > 默认中等。"""
        text_lower = text.lower()
        scores = {"简单": 0, "中等": 0, "复杂": 0}
        for level, kws in self.complexity_keywords.items():
            for kw in kws:
                if kw.lower() in text_lower:
                    scores[level] += 1
        if scores["复杂"] >= 1:
            return "复杂"
        if scores["中等"] >= 2:
            return "中等"
        if scores["中等"] == 1 and scores["简单"] == 0:
            return "中等"
        if scores["简单"] >= 1:
            return "简单"
        return "中等"

    def get_addon(self, addon_id: str) -> Optional[Dict[str, Any]]:
        for addon in self.addons:
            if addon.get("id") == addon_id:
                return addon
        return None

    def get_template(self, key: str, default: str = "") -> str:
        return self.templates.get(key, default)


def validate_knowledge(data: Dict[str, Any]) -> None:
    """基础校验：必填字段与价格范围。"""
    assert isinstance(data.get("project_types"), list) and data["project_types"], "project_types 不能为空"
    for ptype in data["project_types"]:
        assert ptype.get("id") and ptype.get("name"), "项目类型缺少 id/name"
        assert ptype.get("base_price", 0) > 0, f"{ptype['name']} base_price 必须为正"
    assert isinstance(data.get("complexity_levels"), dict) and data["complexity_levels"], "complexity_levels 不能为空"
    assert isinstance(data.get("reply_templates"), dict), "reply_templates 缺失"
