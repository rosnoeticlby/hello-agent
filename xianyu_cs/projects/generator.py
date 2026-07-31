"""简单项目代码生成：LLM 生成 → 落盘 → 打包。"""
from __future__ import annotations

import logging
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from ..agent.llm import LLMClient
from ..storage import add_project, audit, update_project
from .scaffolder import create_simple_project

logger = logging.getLogger(__name__)

_GENERATE_PROMPT = (
    "你是一名资深程序员。根据下面的毕业设计/课程设计需求，生成完整可运行的{kind}代码。\n"
    "要求：\n"
    "1. 代码简洁清晰，带必要的注释；\n"
    "2. 输出格式为 JSON：{{\"files\": {{\"相对路径\": \"文件内容\"}}}}，"
    "第一个文件必须是主入口（如 main.py 或 index.html）；\n"
    "3. 必须是单机可运行的完整项目，不依赖付费服务；\n"
    "4. 文件内容里的特殊字符直接输出 JSON 字符串即可。\n\n"
    "需求：{description}\n\n"
    "直接输出 JSON，不要输出其他文字。"
)


class ProjectGenerator:
    def __init__(self, llm: Optional[LLMClient] = None):
        self.llm = llm

    @property
    def available(self) -> bool:
        return bool(self.llm and self.llm.available)

    async def run(self, description: str, kind: str, peer_id: str, quote: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """完整流程：建目录 → LLM 生成 → 打包 → 入库。"""
        project = create_simple_project(description, kind, peer_id, description, quote)
        project_id = add_project(
            {
                "name": project["name"],
                "peer_id": peer_id,
                "kind": kind,
                "complexity": (quote or {}).get("complexity", ""),
                "price": (quote or {}).get("price", 0),
                "status": "generating",
                "root_dir": project["root_dir"],
            }
        )
        result = {"project_id": project_id, **project, "files": [], "deliverable": ""}
        try:
            if self.available:
                files = await self._generate_files(description, kind)
                if files:
                    root = Path(project["root_dir"])
                    for rel, content in files.items():
                        target = root / rel
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_text(content, encoding="utf-8")
                        result["files"].append(rel)
                    deliverable = self._zip_deliverable(root)
                    result["deliverable"] = deliverable
                    update_project(project_id, status="generated", deliverable=deliverable)
                    audit("project_generated", {"project_id": project_id, "root": project["root_dir"], "files": result["files"]})
                else:
                    update_project(project_id, status="needs_manual")
            else:
                update_project(project_id, status="needs_manual")
                result["note"] = "未配置 LLM，项目目录已建好，待人工编写"
        except Exception as exc:
            logger.exception("项目生成失败")
            update_project(project_id, status="failed")
            result["note"] = f"生成失败: {exc}"
        return result

    async def _generate_files(self, description: str, kind: str) -> Dict[str, str]:
        prompt = _GENERATE_PROMPT.format(kind=kind or "项目", description=description)
        data = await self.llm.chat_json([{"role": "user", "content": prompt}])
        if not data:
            return {}
        files = data.get("files")
        if not isinstance(files, dict):
            return {}
        out: Dict[str, str] = {}
        for rel, content in files.items():
            if isinstance(rel, str) and isinstance(content, str):
                out[rel.lstrip("/")] = content
        return out

    @staticmethod
    def _zip_deliverable(root: Path) -> str:
        zip_path = root / f"deliverable_{datetime.now():%Y%m%d_%H%M%S}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for file in sorted(root.rglob("*")):
                if file.is_file() and file != zip_path and "deliverable_" not in file.name:
                    zf.write(file, file.relative_to(root))
        return str(zip_path)
