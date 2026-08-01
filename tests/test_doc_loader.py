# -*- coding: utf-8 -*-
import pytest

from xianyu_cs.kb.doc_loader import UnsupportedFormat, extract_text


def build_min_pdf(text: str) -> bytes:
    """构造含一行 Helvetica 文本的最小合法 PDF（对象 1-5，xref+trailer）。"""
    content = b"BT /F1 12 Tf 72 720 Td (" + text.encode("latin-1") + b") Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
         b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"),
        b"<< /Length " + str(len(content)).encode("ascii") + b" >> stream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(b"%d 0 obj " % idx + obj + b" endobj\n")
    xref = len(out)
    out.extend(b"xref\n0 6\n")
    out.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.extend(b"%010d 00000 n \n" % offset)
    out.extend(b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n")
    out.extend(str(xref).encode("ascii") + b"\n%%EOF")
    return bytes(out)


def test_txt_utf8(tmp_path):
    note = tmp_path / "note.txt"
    note.write_text("报价：小程序 500 元起", encoding="utf-8")
    assert "500 元起" in extract_text(note)


def test_txt_gbk(tmp_path):
    note = tmp_path / "note.txt"
    note.write_bytes("报价：网站 800 元起".encode("gbk"))
    assert "800 元起" in extract_text(note)


def test_docx(tmp_path):
    from docx import Document

    note = tmp_path / "note.docx"
    doc = Document()
    doc.add_paragraph("小程序开发报价 500 元")
    doc.add_paragraph("源码讲解 100 元")
    doc.save(str(note))
    text = extract_text(note)
    assert "小程序开发报价 500 元" in text
    assert "源码讲解 100 元" in text


def test_pdf(tmp_path):
    note = tmp_path / "note.pdf"
    note.write_bytes(build_min_pdf("Hello PDF pricing 999"))
    assert "pricing 999" in extract_text(note)


def test_unsupported_extension(tmp_path):
    note = tmp_path / "note.exe"
    note.write_bytes(b"not a document")
    with pytest.raises(UnsupportedFormat):
        extract_text(note)


def test_store_kb_txt(tmp_path, monkeypatch):
    from xianyu_cs import accounts as accmod
    from xianyu_cs.kb import doc_loader as dl

    monkeypatch.setattr(dl, "KB_DIR", tmp_path / "kbs")
    monkeypatch.setattr(accmod, "ACCOUNTS_FILE", tmp_path / "accounts.json")
    accmod._cache = None
    accmod.upsert_account({"id": "a1", "name": "A", "cookie": "unb=a1"})
    info = dl.store_kb("a1", "手册.txt", "小程序报价 500 元".encode("utf-8"))
    assert info["kb_name"] == "手册.txt"
    assert "500 元" in info["preview"]
    assert info["truncated"] is False
    acc = accmod.get_account("a1")
    assert acc["kb_name"] == "手册.txt"
    assert (tmp_path / "kbs" / "a1" / "手册.txt").exists()


def test_store_kb_rejects_bad_ext(tmp_path, monkeypatch):
    import pytest

    from xianyu_cs.kb import doc_loader as dl
    from xianyu_cs.kb.doc_loader import UnsupportedFormat

    monkeypatch.setattr(dl, "KB_DIR", tmp_path / "kbs")
    with pytest.raises(UnsupportedFormat):
        dl.store_kb("a1", "evil.exe", b"MZ")
def test_store_kb_sanitizes_traversal_filename(tmp_path, monkeypatch):
    from xianyu_cs import accounts as accmod
    from xianyu_cs.kb import doc_loader as dl

    monkeypatch.setattr(dl, "KB_DIR", tmp_path / "kbs")
    monkeypatch.setattr(accmod, "ACCOUNTS_FILE", tmp_path / "accounts.json")
    accmod._cache = None
    accmod.upsert_account({"id": "a1", "name": "A", "cookie": "unb=a1"})
    info = dl.store_kb("a1", "..\\..\\pwn.txt", "hello".encode("utf-8"))
    assert info["kb_name"] == "pwn.txt"
    assert (tmp_path / "kbs" / "a1" / "pwn.txt").exists()
    assert not (tmp_path / "pwn.txt").exists()


def test_store_kb_rejects_empty(tmp_path, monkeypatch):
    from xianyu_cs import accounts as accmod
    from xianyu_cs.kb import doc_loader as dl

    monkeypatch.setattr(dl, "KB_DIR", tmp_path / "kbs")
    monkeypatch.setattr(accmod, "ACCOUNTS_FILE", tmp_path / "accounts.json")
    accmod._cache = None
    accmod.upsert_account({"id": "a1", "name": "A", "cookie": "unb=a1"})
    with pytest.raises(ValueError):
        dl.store_kb("a1", "empty.txt", b"")


def test_store_kb_rejects_missing_account(tmp_path, monkeypatch):
    from xianyu_cs import accounts as accmod
    from xianyu_cs.accounts import AccountNotFound
    from xianyu_cs.kb import doc_loader as dl

    monkeypatch.setattr(dl, "KB_DIR", tmp_path / "kbs")
    monkeypatch.setattr(accmod, "ACCOUNTS_FILE", tmp_path / "accounts.json")
    accmod._cache = None
    with pytest.raises(AccountNotFound):
        dl.store_kb("nope", "kb.txt", b"hello")
    assert not (tmp_path / "kbs").exists()
