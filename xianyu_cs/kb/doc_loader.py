"""文档文本提取：txt（utf-8/gbk）/ docx / pdf。"""
import logging
from pathlib import Path
from typing import Any, Dict, Union

from ..config import PROJECT_ROOT

logger = logging.getLogger(__name__)

MAX_TEXT_CHARS = 200_000
KB_DIR = PROJECT_ROOT / "data" / "kbs"
MAX_FILE_BYTES = 10 * 1024 * 1024


class UnsupportedFormat(ValueError):
    pass


def extract_text(path: Union[str, Path]) -> str:
    """按后缀分派提取文档文本。"""
    suffix = Path(path).suffix.lower()
    if suffix == ".txt":
        text = _read_txt(Path(path))
    elif suffix == ".docx":
        text = _read_docx(Path(path))
    elif suffix == ".pdf":
        text = _read_pdf(Path(path))
    else:
        raise UnsupportedFormat(f"不支持的文件类型: {suffix}")
    text = text.strip()
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS]
        logger.warning("文档超长，截断到 %d 字符", MAX_TEXT_CHARS)
    return text


def _read_txt(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8", "gbk"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _read_docx(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _read_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = []
    for page in reader.pages:
        try:
            text = page.extract_text() or ""
        except Exception as exc:
            logger.warning("PDF 页提取失败: %s", exc)
            text = ""
        if text.strip():
            pages.append(text.strip())
    return "\n".join(pages)


def store_kb(account_id: str, filename: str, data: bytes) -> Dict[str, Any]:
    """校验账号 → 校验文件 → 落盘 → 解析 → 更新账号记录。返回解析信息。"""
    from datetime import datetime

    from ..accounts import get_account, upsert_account

    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    suffix = Path(name).suffix.lower()
    if suffix not in (".txt", ".docx", ".pdf"):
        raise UnsupportedFormat(f"仅支持 txt/docx/pdf，收到 {suffix}")
    if not data:
        raise ValueError("文件内容为空")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("文件超过 10MB 上限")
    get_account(account_id)  # 账号不存在抛 AccountNotFound，避免落盘残留
    kb_dir = KB_DIR / account_id
    if not kb_dir.resolve().is_relative_to(KB_DIR.resolve()):
        raise ValueError("账号 id 非法")
    kb_dir.mkdir(parents=True, exist_ok=True)
    raw_path = kb_dir / name
    raw_path.write_bytes(data)
    try:
        text = extract_text(raw_path)
    except Exception:
        raw_path.unlink(missing_ok=True)
        raise
    (kb_dir / "kb.txt").write_text(text, encoding="utf-8")

    acc = get_account(account_id)
    acc["kb_file"] = str(raw_path)
    acc["kb_name"] = name
    acc["kb_loaded_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    upsert_account(acc)
    return {
        "kb_name": name,
        "kb_text_len": len(text),
        "preview": text[:500],
        "truncated": len(text) > MAX_TEXT_CHARS,
    }
