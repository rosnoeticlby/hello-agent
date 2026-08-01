"""文档知识库分块检索测试。"""
from __future__ import annotations

from xianyu_cs.kb.document_kb import DocumentKB

DOC = """
小程序开发报价：500 元起，工期 3 天。
网站开发报价：800 元起，工期 5 天。
单片机设计报价：300 元起，工期 2 天。
售后：功能问题免费修，源码讲解加 100 元。
"""


def test_search_returns_relevant_chunks():
    kb = DocumentKB(DOC)
    hits = kb.search("网站开发多少钱")
    assert any("网站开发报价" in h for h in hits)


def test_context_limited():
    kb = DocumentKB(DOC)
    ctx = kb.build_context("单片机", max_chars=100)
    assert len(ctx) <= 100
    assert "单片机" in ctx


def test_empty_doc():
    kb = DocumentKB("")
    assert kb.search("x") == []
    assert kb.build_context("x") == ""
