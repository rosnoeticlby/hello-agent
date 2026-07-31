"""项目脚手架：在 E:/projects 下为每个客户项目创建独立文件夹。"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from ..config import settings

logger = logging.getLogger(__name__)

_ILLEGAL = re.compile(r'[\\/:*?"<>|\s]+')


def sanitize_name(text: str, max_len: int = 30) -> str:
    """把需求文本转成安全的文件夹名。"""
    name = _ILLEGAL.sub("_", str(text or "")).strip("_")
    name = re.sub(r"_+", "_", name)
    if not name:
        name = "project"
    return name[:max_len]


def project_root() -> Path:
    root = Path(str(settings.get("projects.root_dir", "E:/projects")))
    root.mkdir(parents=True, exist_ok=True)
    return root


def create_simple_project(name: str, kind: str, peer_id: str, description: str, quote: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """创建项目文件夹并写入说明文件。返回项目信息字典。"""
    safe = sanitize_name(name)
    dir_path = project_root() / f"{datetime.now():%Y%m%d}_{safe}"
    if dir_path.exists():
        dir_path = project_root() / f"{datetime.now():%Y%m%d}_{safe}_{peer_id[:6] or 'x'}"
    dir_path.mkdir(parents=True, exist_ok=True)

    spec = [
        "# 项目需求",
        f"- 客户: {peer_id or '未知'}",
        f"- 类型: {kind or '未分类'}",
        f"- 创建时间: {datetime.now():%Y-%m-%d %H:%M:%S}",
        "",
        "## 需求描述",
        description.strip() or "（需求描述待补充）",
        "",
    ]
    if quote:
        spec += [
            "## 报价",
            f"- 类型: {quote.get('type_name', '')}",
            f"- 难度: {quote.get('complexity', '')}",
            f"- 报价: {quote.get('price', 0)} 元",
            f"- 工期: {quote.get('days', '')}",
        ]
    spec += ["", "## 交付物", "- 源码", "- 说明文档", "- 打包文件"]

    (dir_path / "SPEC.md").write_text("\n".join(spec), encoding="utf-8")
    (dir_path / "README.md").write_text(f"# {safe}\n\n自动创建于 {datetime.now():%Y-%m-%d %H:%M:%S}\n", encoding="utf-8")
    logger.info("项目目录已创建: %s", dir_path)
    return {"name": safe, "root_dir": str(dir_path), "created_at": datetime.now().isoformat()}
