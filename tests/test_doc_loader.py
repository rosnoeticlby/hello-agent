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
