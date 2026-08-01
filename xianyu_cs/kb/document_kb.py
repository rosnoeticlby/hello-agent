"""文档知识库：按段落分块 + 关键词重叠打分检索。"""
from __future__ import annotations

import re
from typing import List

CHUNK_SIZE = 1500
TOP_K = 6
MAX_CTX_CHARS = 8000


def _split_chunks(text: str) -> List[str]:
    """按空行/换行切块，超长块再按 CHUNK_SIZE 硬切。"""
    raw = [s.strip() for s in re.split(r"\n\s*\n|\n", text) if s.strip()]
    chunks: List[str] = []
    for block in raw:
        if len(block) <= CHUNK_SIZE:
            chunks.append(block)
        else:
            chunks.extend(
                block[i : i + CHUNK_SIZE] for i in range(0, len(block), CHUNK_SIZE)
            )
    return chunks


def _tokens(text: str) -> set:
    return {w for w in re.findall(r"[\u4e00-\u9fff]|[a-zA-Z0-9]+", text.lower())}


class DocumentKB:
    def __init__(self, text: str):
        self._chunks = _split_chunks(text)
        self._tokens = [_tokens(c) for c in self._chunks]
        self._valid = any(t for t in self._tokens)

    @property
    def ready(self) -> bool:
        return self._valid

    def search(self, query: str, top_k: int = TOP_K) -> List[str]:
        q = _tokens(query)
        if not q or not self._chunks:
            return []
        scored = sorted(
            range(len(self._chunks)),
            key=lambda i: len(q & self._tokens[i]),
            reverse=True,
        )
        return [self._chunks[i] for i in scored[:top_k] if len(q & self._tokens[i]) > 0]

    def build_context(self, query: str, max_chars: int = MAX_CTX_CHARS) -> str:
        parts: List[str] = []
        total = 0
        for chunk in self.search(query):
            if total + len(chunk) + 1 > max_chars:
                break
            parts.append(chunk)
            total += len(chunk) + 1
        return "\n".join(parts)
