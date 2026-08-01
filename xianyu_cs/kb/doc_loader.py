"""文档文本提取：txt（utf-8/gbk）/ docx / pdf。"""
import logging
from pathlib import Path
from typing import Union

logger = logging.getLogger(__name__)

MAX_TEXT_CHARS = 200_000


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
