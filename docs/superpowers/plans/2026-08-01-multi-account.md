# 多账号管理功能 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 面板可配置多个闲鱼 cookie 账号，每个账号独立在线（消息/订单/知识库），账号必须上传 Word/PDF/TXT 文档才能开启自动回复。

**Architecture:** 单进程多会话。`run.py` 的 Bot 管理 `{account_id: AccountSession}` 字典；每个会话含独立 CookieManager/H5Api/XianyuWsClient/OrderMonitor/DocumentKB/Responder。账号配置存 `data/accounts.json`（新增 `xianyu_cs/accounts.py` 读写）；业务表加 `account_id` 列隔离数据；FastAPI 增加 `/api/accounts*` 管理接口；PySide6 面板加侧边栏账号区 + 账号管理页。

**Tech Stack:** Python 3.12+ / asyncio / FastAPI / SQLite / PySide6 / python-docx / pypdf / pytest

**Spec:** `docs/superpowers/specs/2026-08-01-multi-account-design.md`

---

## 文件结构

新增：
- `xianyu_cs/accounts.py` — accounts.json 读写（线程安全）+ config.yaml 迁移
- `xianyu_cs/kb/doc_loader.py` — txt/docx/pdf 文本提取
- `xianyu_cs/kb/document_kb.py` — 分块 + 关键词检索 + 上下文构建
- `xianyu_cs/runtime.py` — AccountSession（单账号运行单元）
- `tests/test_accounts.py` / `tests/test_doc_loader.py` / `tests/test_document_kb.py` / `tests/test_runtime.py` / `tests/test_dashboard_accounts.py`

修改：
- `xianyu_cs/storage.py` — 表加 account_id + 过滤参数 + 旧数据迁移
- `xianyu_cs/channel/auth.py` — CookieManager 支持写回 accounts.json
- `xianyu_cs/tools/__init__.py` — captcha_url 按账号分文件
- `xianyu_cs/agent/responder.py` — 文档模式（LLM+文档上下文）
- `run.py` — Bot 多会话管理 + _watch_accounts
- `xianyu_cs/web/dashboard.py` — /api/accounts* + 数据接口 account_id
- `xianyu_cs/desktop/api.py` — 面板 API 客户端扩展
- `xianyu_cs/desktop/app.py` — 侧边栏账号区 + 账号管理页 + 数据过滤
- `requirements.txt` — 加 python-docx、pypdf

---

### Task 1: 安装文档解析依赖

**Files:**
- Modify: `requirements.txt`

- [ ] **Step 1: 安装依赖并记录**

```powershell
.\.venv\Scripts\python.exe -m pip install python-docx pypdf
```

Expected: `Successfully installed python-docx-... pypdf-...`

- [ ] **Step 2: 更新 requirements.txt**

在文件末尾追加两行：

```
python-docx>=1.1
pypdf>=4.0
```

- [ ] **Step 3: 验证导入**

```powershell
.\.venv\Scripts\python.exe -c "import docx, pypdf; print('ok', pypdf.__version__)"
```

Expected: `ok 4.x.x`

- [ ] **Step 4: Commit**

```bash
git add requirements.txt
git commit -m "chore: 新增 python-docx/pypdf 文档解析依赖"
```

---

### Task 2: 账号配置存储 accounts.py

**Files:**
- Create: `xianyu_cs/accounts.py`
- Create: `tests/test_accounts.py`

- [ ] **Step 1: 写失败测试**

创建 `tests/test_accounts.py`：

```python
"""账号配置存储测试。"""
from __future__ import annotations

import pytest

from xianyu_cs.accounts import (
    AccountNotFound,
    delete_account,
    get_account,
    list_accounts,
    load_accounts,
    save_accounts,
    upsert_account,
)


@pytest.fixture
def acct_file(tmp_path, monkeypatch):
    """把 accounts.json 指向临时目录。"""
    import xianyu_cs.accounts as mod

    target = tmp_path / "accounts.json"
    monkeypatch.setattr(mod, "ACCOUNTS_FILE", target)
    # 强制重新加载
    monkeypatch.setattr(mod, "_cache", None)
    return target


def test_empty_defaults(acct_file):
    assert list_accounts() == []


def test_upsert_roundtrip(acct_file):
    acc = {
        "id": "10001",
        "name": "账号 A",
        "cookie": "unb=10001; _m_h5_tk=abc_123",
        "enabled": True,
        "auto_reply": False,
    }
    upsert_account(acc)
    assert get_account("10001")["name"] == "账号 A"
    # 更新同名 id 覆盖
    acc2 = dict(acc, name="账号 A2")
    upsert_account(acc2)
    assert len(list_accounts()) == 1
    assert get_account("10001")["name"] == "账号 A2"


def test_delete(acct_file):
    upsert_account({"id": "1", "name": "x", "cookie": "unb=1"})
    delete_account("1")
    assert list_accounts() == []
    with pytest.raises(AccountNotFound):
        get_account("1")


def test_persist_reload(acct_file):
    upsert_account({"id": "9", "name": "持久", "cookie": "unb=9"})
    # 重新加载（模拟重启）
    import xianyu_cs.accounts as mod

    mod._cache = None
    assert get_account("9")["name"] == "持久"


def test_migrate_from_config(tmp_path, monkeypatch):
    """config.yaml 有 cookie 且无 accounts.json 时迁移为账号 1。"""
    import xianyu_cs.accounts as mod

    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        'account:\n  cookie: "unb=777; _m_h5_tk=t_1"\n', encoding="utf-8"
    )
    monkeypatch.setattr(mod, "ACCOUNTS_FILE", tmp_path / "accounts.json")
    monkeypatch.setattr(mod, "CONFIG_PATH", cfg)
    monkeypatch.setattr(mod, "_cache", None)
    mod.ensure_migrated()
    accs = list_accounts()
    assert len(accs) == 1
    assert accs[0]["name"] == "账号 1"
    assert "unb=777" in accs[0]["cookie"]
    assert accs[0]["enabled"] is True
    assert accs[0]["auto_reply"] is False


def test_migrate_skips_when_file_exists(acct_file, monkeypatch):
    upsert_account({"id": "1", "name": "已有", "cookie": "unb=1"})
    import xianyu_cs.accounts as mod

    mod.ensure_migrated()
    assert len(list_accounts()) == 1
```

- [ ] **Step 2: 运行确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_accounts.py -q
```

Expected: `ModuleNotFoundError: No module named 'xianyu_cs.accounts'`（或 import 错误）

- [ ] **Step 3: 实现 accounts.py**

创建 `xianyu_cs/accounts.py`：

```python
"""账号配置存储：data/accounts.json 读写（线程安全）+ config.yaml 单账号迁移。"""
from __future__ import annotations

import json
import logging
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import PROJECT_ROOT

logger = logging.getLogger(__name__)

ACCOUNTS_FILE = PROJECT_ROOT / "data" / "accounts.json"
CONFIG_PATH = PROJECT_ROOT / "config.yaml"
_lock = threading.Lock()
_cache: Optional[Dict[str, Dict[str, Any]]] = None


class AccountNotFound(KeyError):
    pass


def _load_locked() -> Dict[str, Dict[str, Any]]:
    global _cache
    if _cache is not None:
        return _cache
    if not ACCOUNTS_FILE.exists():
        _cache = {}
        return _cache
    try:
        data = json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8"))
        accs = data.get("accounts", [])
        _cache = {a["id"]: a for a in accs if a.get("id")}
    except Exception as exc:
        logger.warning("accounts.json 解析失败: %s", exc)
        _cache = {}
    return _cache


def save_accounts() -> None:
    """把内存缓存写盘。"""
    with _lock:
        ACCOUNTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        payload = {"accounts": list(_load_locked().values())}
        ACCOUNTS_FILE.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def list_accounts() -> List[Dict[str, Any]]:
    with _lock:
        return [dict(a) for a in _load_locked().values()]


def get_account(account_id: str) -> Dict[str, Any]:
    with _lock:
        acc = _load_locked().get(account_id)
        if acc is None:
            raise AccountNotFound(account_id)
        return dict(acc)


def upsert_account(account: Dict[str, Any]) -> Dict[str, Any]:
    with _lock:
        data = _load_locked()
        acc_id = account["id"]
        data[acc_id] = dict(account)
        save_accounts()
        return dict(data[acc_id])


def delete_account(account_id: str) -> None:
    with _lock:
        data = _load_locked()
        if account_id not in data:
            raise AccountNotFound(account_id)
        del data[account_id]
        save_accounts()


def new_account_id(cookie: str) -> str:
    """优先用 cookie 里的 unb 作 id，无 unb 时生成 uuid。"""
    from .channel.h5_api import extract_unb_from_cookie

    unb = extract_unb_from_cookie(cookie)
    return unb or str(uuid.uuid4())


def ensure_migrated() -> Optional[str]:
    """首次启动迁移：accounts.json 不存在且 config.yaml 有 cookie 时创建账号 1。
    返回账号 1 的 id（无则 None）。"""
    if ACCOUNTS_FILE.exists():
        return None
    with _lock:
        if _load_locked():
            return None
        from .tools import read_cookie_from_config

        cookie = read_cookie_from_config()
        if not cookie or len(cookie) < 50:
            return None
        acc_id = new_account_id(cookie)
        upsert_account(
            {
                "id": acc_id,
                "name": "账号 1",
                "cookie": cookie,
                "enabled": True,
                "auto_reply": False,
                "created_at": __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
        logger.info("已从 config.yaml 迁移账号 1: id=%s", acc_id)
        return acc_id
```

- [ ] **Step 4: 运行确认通过**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_accounts.py -q
```

Expected: `6 passed`

- [ ] **Step 5: Commit**

```bash
git add xianyu_cs/accounts.py tests/test_accounts.py
git commit -m "feat: 账号配置存储 accounts.json 与 config.yaml 迁移"
```

---

### Task 3: 存储层 account_id 隔离

**Files:**
- Modify: `xianyu_cs/storage.py`
- Create: `tests/test_storage_account.py`

- [ ] **Step 1: 写失败测试**

创建 `tests/test_storage_account.py`：

```python
"""存储层账号维度测试。"""
from __future__ import annotations

import pytest


def test_order_account_filter(tmp_storage):
    from xianyu_cs.storage import list_orders, upsert_order

    upsert_order({"order_id": "o1", "account_id": "a1", "role": "sold", "buyer_id": "b1",
                  "item_title": "t1", "order_status": 1, "total_amount": 100})
    upsert_order({"order_id": "o2", "account_id": "a2", "role": "sold", "buyer_id": "b2",
                  "item_title": "t2", "order_status": 1, "total_amount": 200})
    assert [o["order_id"] for o in list_orders(limit=50, account_id="a1")] == ["o1"]
    assert [o["order_id"] for o in list_orders(limit=50, account_id="a2")] == ["o2"]
    assert len(list_orders(limit=50)) == 2


def test_conversation_account_filter(tmp_storage):
    from xianyu_cs.storage import list_conversations, upsert_conversation

    upsert_conversation("c1", "p1", "买家1", account_id="a1")
    upsert_conversation("c2", "p2", "买家2", account_id="a2")
    assert [c["cid"] for c in list_conversations(limit=50, account_id="a1")] == ["c1"]
    assert len(list_conversations(limit=50)) == 2


def test_message_account_filter(tmp_storage):
    from xianyu_cs.storage import add_message, recent_messages

    add_message("c1", "in", "p1", "你好", account_id="a1")
    assert recent_messages("c1", limit=10, account_id="a1")[0]["content"] == "你好"
    assert recent_messages("c1", limit=10, account_id="a2") == []


def test_migrate_empty_account_ids(tmp_storage, monkeypatch):
    """旧数据 account_id='' 归入账号 1。"""
    import sqlite3

    from xianyu_cs import storage
    from xianyu_cs.storage import DB_PATH, upsert_conversation

    upsert_conversation("old1", "p9", "老买家")
    monkeypatch.setattr(storage, "ACCOUNT_1_ID", "mig1")
    storage.migrate_account_ids()
    with sqlite3.connect(str(DB_PATH)) as conn:
        row = conn.execute("SELECT account_id FROM conversations WHERE cid='old1'").fetchone()
    assert row[0] == "mig1"
```

- [ ] **Step 2: 运行确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_storage_account.py -q
```

Expected: 失败（`TypeError: upsert_order() got an unexpected keyword argument 'account_id'`）

- [ ] **Step 3: 实现迁移与过滤**

修改 `xianyu_cs/storage.py`：

1. 模块级新增 `ACCOUNT_1_ID = ""`（启动时由 run.py 设置，默认空=不迁移）：

2. `init_db()` 的 SQL 中每个 CREATE TABLE 增加一列 `account_id TEXT DEFAULT ''`，并在 executescript 后追加（旧库兼容）：

```python
for table in ("conversations", "messages", "orders", "projects", "audit"):
    try:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN account_id TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{table}_account ON {table}(account_id)")
    except sqlite3.OperationalError:
        pass
```

3. 新增迁移函数（文件末尾）：

```python
def migrate_account_ids() -> None:
    """旧数据（account_id=''）归入账号 1。"""
    if not ACCOUNT_1_ID:
        return
    with _lock, _conn() as conn:
        for table in ("conversations", "messages", "orders", "projects", "audit"):
            try:
                conn.execute(
                    f"UPDATE {table} SET account_id=? WHERE account_id=''",
                    (ACCOUNT_1_ID,),
                )
            except sqlite3.OperationalError:
                pass
```

4. 带账号参数的核心函数签名（其余表同样模式）：

```python
def upsert_conversation(cid: str, peer_id: str, peer_name: str = "", account_id: str = "") -> None:
    ...
    conn.execute(
        """INSERT INTO conversations(cid, peer_id, peer_name, last_message_at, created_at, account_id)
           VALUES(?,?,?,?,?,?)
           ON CONFLICT(cid) DO UPDATE SET peer_id=excluded.peer_id,
             peer_name=COALESCE(NULLIF(excluded.peer_name,''), conversations.peer_name),
             last_message_at=excluded.last_message_at""",
        (cid, peer_id, peer_name, _now(), _now(), account_id),
    )


def add_message(cid: str, direction: str, peer_id: str, content: str,
                msg_type: str = "text", account_id: str = "") -> None:
    ...


def recent_messages(cid: str, limit: int = 20, account_id: str = "") -> List[Dict[str, Any]]:
    with _lock, _conn() as conn:
        rows = conn.execute(
            """SELECT direction, peer_id, content, created_at FROM messages
               WHERE cid=? AND account_id=? ORDER BY id DESC LIMIT ?""",
            (cid, account_id, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def list_conversations(limit: int = 50, account_id: str = "") -> List[Dict[str, Any]]:
    with _lock, _conn() as conn:
        if account_id:
            rows = conn.execute(
                "SELECT * FROM conversations WHERE account_id=? ORDER BY last_message_at DESC LIMIT ?",
                (account_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM conversations ORDER BY last_message_at DESC LIMIT ?", (limit,)
            ).fetchall()
    return [dict(r) for r in rows]
```

5. `list_orders` / `count_orders` / `pending_ship_orders` 增加 `account_id: str = ""` 参数：`account_id` 为空时**不过滤**（保持旧行为），非空时 `WHERE account_id=?`。旧数据迁移由 `migrate_account_ids()` 统一归入账号 1，调用方总是传具体账号 id。

`upsert_order` 增加 `account_id: str = ""` 字段并写入。

6. `list_projects` / `recent_audit` 同样增加过滤参数。

- [ ] **Step 4: 运行确认通过**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_storage_account.py tests/test_storage.py -q
```

Expected: `all passed`（test_storage.py 原有 6 个用例仍绿）

- [ ] **Step 5: Commit**

```bash
git add xianyu_cs/storage.py tests/test_storage_account.py
git commit -m "feat: 存储层 account_id 列与账号过滤（含旧数据迁移）"
```

---

### Task 4: 文档文本提取 doc_loader.py

**Files:**
- Create: `xianyu_cs/kb/doc_loader.py`
- Create: `tests/test_doc_loader.py`

- [ ] **Step 1: 写失败测试**

创建 `tests/test_doc_loader.py`（含最小 PDF 生成器，格式合法可被 pypdf 读取）：

```python
"""文档解析测试：txt/docx/pdf。"""
from __future__ import annotations

import io

import pytest


def build_min_pdf(text: str) -> bytes:
    """构造含一行 Helvetica 文本的最小合法 PDF。"""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        None,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    content = b"BT /F1 24 Tf 100 700 Td (" + text.encode("latin-1") + b") Tj ET"
    objs[3] = (
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream"
    )
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref_pos = len(out)
    out += b"xref\n0 %d\n" % (len(objs) + 1)
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += ("%010d 00000 n \n" % off).encode()
    out += (
        b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objs) + 1, xref_pos)
    )
    return bytes(out)


def test_txt_utf8(tmp_path):
    from xianyu_cs.kb.doc_loader import extract_text

    p = tmp_path / "kb.txt"
    p.write_text("报价：小程序 500 元起", encoding="utf-8")
    assert "500 元起" in extract_text(p)


def test_txt_gbk(tmp_path):
    from xianyu_cs.kb.doc_loader import extract_text

    p = tmp_path / "kb.txt"
    p.write_bytes("报价：网站 800 元起".encode("gbk"))
    assert "800 元起" in extract_text(p)


def test_docx(tmp_path):
    from docx import Document

    from xianyu_cs.kb.doc_loader import extract_text

    doc = Document()
    doc.add_paragraph("小程序开发报价 500 元")
    doc.add_paragraph("源码讲解 100 元")
    p = tmp_path / "kb.docx"
    doc.save(str(p))
    text = extract_text(p)
    assert "500 元" in text and "100 元" in text


def test_pdf(tmp_path):
    from xianyu_cs.kb.doc_loader import extract_text

    p = tmp_path / "kb.pdf"
    p.write_bytes(build_min_pdf("Hello PDF pricing 999"))
    assert "pricing 999" in extract_text(p)


def test_unsupported_extension(tmp_path):
    from xianyu_cs.kb.doc_loader import UnsupportedFormat, extract_text

    p = tmp_path / "kb.exe"
    p.write_bytes(b"MZ")
    with pytest.raises(UnsupportedFormat):
        extract_text(p)
```

- [ ] **Step 2: 运行确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_doc_loader.py -q
```

Expected: `ModuleNotFoundError: No module named 'xianyu_cs.kb.doc_loader'`

- [ ] **Step 3: 实现 doc_loader.py**

创建 `xianyu_cs/kb/doc_loader.py`：

```python
"""文档文本提取：txt（utf-8/gbk）/ docx / pdf。"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Union

logger = logging.getLogger(__name__)

MAX_TEXT_CHARS = 200_000


class UnsupportedFormat(ValueError):
    pass


def extract_text(path: Union[str, Path]) -> str:
    """按扩展名提取文本，超长截断。"""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".txt":
        text = _read_txt(p)
    elif suffix == ".docx":
        text = _read_docx(p)
    elif suffix == ".pdf":
        text = _read_pdf(p)
    else:
        raise UnsupportedFormat(f"不支持的文件类型: {suffix}")
    text = text.strip()
    if len(text) > MAX_TEXT_CHARS:
        logger.warning("文档超长，截断到 %d 字符", MAX_TEXT_CHARS)
        text = text[:MAX_TEXT_CHARS]
    return text


def _read_txt(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _read_docx(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    parts: list[str] = []
    for para in doc.paragraphs:
        if para.text.strip():
            parts.append(para.text)
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _read_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts: list[str] = []
    for page in reader.pages:
        try:
            text = page.extract_text() or ""
        except Exception as exc:
            logger.warning("PDF 页提取失败: %s", exc)
            text = ""
        if text.strip():
            parts.append(text)
    return "\n".join(parts)
```

- [ ] **Step 4: 运行确认通过**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_doc_loader.py -q
```

Expected: `5 passed`

- [ ] **Step 5: Commit**

```bash
git add xianyu_cs/kb/doc_loader.py tests/test_doc_loader.py
git commit -m "feat: 文档知识库文本提取 txt/docx/pdf"
```

---

### Task 5: 文档分块检索 document_kb.py

**Files:**
- Create: `xianyu_cs/kb/document_kb.py`
- Create: `tests/test_document_kb.py`

- [ ] **Step 1: 写失败测试**

创建 `tests/test_document_kb.py`：

```python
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
```

- [ ] **Step 2: 运行确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_document_kb.py -q
```

Expected: `ModuleNotFoundError: No module named 'xianyu_cs.kb.document_kb'`

- [ ] **Step 3: 实现 document_kb.py**

创建 `xianyu_cs/kb/document_kb.py`：

```python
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

    @property
    def ready(self) -> bool:
        return bool(self._chunks)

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
```

- [ ] **Step 4: 运行确认通过**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_document_kb.py -q
```

Expected: `3 passed`

- [ ] **Step 5: Commit**

```bash
git add xianyu_cs/kb/document_kb.py tests/test_document_kb.py
git commit -m "feat: 文档知识库分块与关键词检索"
```

---

---

### Task 6: CookieManager 多账号写回 + captcha 按账号

**Files:**
- Modify: `xianyu_cs/channel/auth.py`
- Modify: `xianyu_cs/tools/__init__.py`
- Create: `tests/test_cookie_account.py`

- [ ] **Step 1: 写失败测试**

创建 `tests/test_cookie_account.py`：

```python
"""多账号 CookieManager 与验证码分文件测试。"""
from __future__ import annotations

from xianyu_cs.channel.auth import CookieManager


def test_update_persists_to_accounts(tmp_path, monkeypatch):
    import xianyu_cs.accounts as accounts_mod
    import xianyu_cs.channel.auth as auth_mod

    monkeypatch.setattr(accounts_mod, "ACCOUNTS_FILE", tmp_path / "accounts.json")
    accounts_mod._cache = None
    accounts_mod.upsert_account({
        "id": "a1", "name": "A", "cookie": "unb=a1; _m_h5_tk=old_1", "enabled": True,
    })
    cm = CookieManager(account_id="a1")
    cm.update("unb=a1; _m_h5_tk=new_2")
    acc = accounts_mod.get_account("a1")
    assert "_m_h5_tk=new_2" in acc["cookie"]


def test_unbound_manager_keeps_old_behavior(tmp_path, monkeypatch):
    """无 account_id 的 CookieManager 仍写回 config.yaml。"""
    from xianyu_cs.channel.auth import CookieManager

    cm = CookieManager(cookie="unb=9; _m_h5_tk=t")
    assert cm.unb() == "9"


def test_captcha_per_account(tmp_path, monkeypatch):
    from xianyu_cs import tools

    monkeypatch.setattr(tools, "PROJECT_ROOT", tmp_path)
    tools.save_captcha_url("http://captcha/1", account_id="a1")
    tools.save_captcha_url("http://captcha/2", account_id="a2")
    assert tools.load_captcha_url(account_id="a1") == "http://captcha/1"
    assert tools.load_captcha_url(account_id="a2") == "http://captcha/2"
    assert tools.load_captcha_url() == ""  # 旧默认文件不受影响
```

- [ ] **Step 2: 运行确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_cookie_account.py -q
```

Expected: 失败（CookieManager 不支持 account_id 关键字）

- [ ] **Step 3: 修改 auth.py**

`xianyu_cs/channel/auth.py` 的 `CookieManager`：

```python
class CookieManager:
    """Cookie 读写与持久化。account_id 非空时写回 accounts.json，否则写回 config.yaml。"""

    def __init__(self, cookie: str = "", account_id: str = ""):
        self._cookie = (cookie or settings.cookie or "").strip()
        self._account_id = account_id
        self._config_path = PROJECT_ROOT / "config.yaml"

    @property
    def account_id(self) -> str:
        return self._account_id

    def update(self, new_cookie: str) -> bool:
        if not new_cookie or new_cookie == self._cookie:
            return False
        self._cookie = new_cookie
        try:
            self._persist()
        except Exception as exc:
            logger.warning("Cookie 持久化失败: %s", exc)
        return True

    def _persist(self) -> None:
        if self._account_id:
            from ..accounts import get_account, upsert_account

            acc = get_account(self._account_id)
            acc["cookie"] = self._cookie
            upsert_account(acc)
            return
        if not self._config_path.exists():
            return
        from ..tools import write_cookie_to_config

        if not write_cookie_to_config(self._cookie, self._config_path):
            logger.warning("config.yaml 未找到 account.cookie 行，Cookie 未持久化")
```

其余方法（ready/unb/check_login/apply_h5_cookie_update）保持不变。

- [ ] **Step 4: 修改 tools/__init__.py**

```python
def save_captcha_url(url: str, account_id: str = "") -> None:
    """保存滑块验证 URL；多账号时按账号分文件。"""
    name = "captcha_url.txt" if not account_id else f"captcha_{account_id}.txt"
    out = PROJECT_ROOT / "data" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(url, encoding="utf-8")


def load_captcha_url(account_id: str = "") -> str:
    name = "captcha_url.txt" if not account_id else f"captcha_{account_id}.txt"
    out = PROJECT_ROOT / "data" / name
    try:
        return out.read_text(encoding="utf-8").strip() if out.exists() else ""
    except Exception:
        return ""
```

- [ ] **Step 5: 运行确认通过**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_cookie_account.py tests/test_tools.py -q
```

Expected: `all passed`（test_tools.py 原有用例仍绿）

- [ ] **Step 6: Commit**

```bash
git add xianyu_cs/channel/auth.py xianyu_cs/tools/__init__.py tests/test_cookie_account.py
git commit -m "feat: CookieManager 多账号写回与验证码按账号分文件"
```

---

### Task 7: AccountSession 运行时单元

**Files:**
- Create: `xianyu_cs/runtime.py`
- Create: `tests/test_runtime.py`

- [ ] **Step 1: 写失败测试**

创建 `tests/test_runtime.py`：

```python
"""AccountSession 单元测试（mock ws/orders/llm）。"""
from __future__ import annotations

import asyncio

import pytest

from xianyu_cs.runtime import AccountSession

ACC = {
    "id": "a1",
    "name": "账号 A",
    "cookie": "unb=a1; _m_h5_tk=t_1",
    "enabled": True,
    "auto_reply": False,
}


def test_session_status_without_doc():
    sess = AccountSession(ACC, on_message=lambda *a: None, on_status=lambda *a: None)
    st = sess.status()
    assert st["account_id"] == "a1"
    assert st["kb_ready"] is False
    assert st["auto_reply"] is False


def test_auto_reply_forced_off_without_kb():
    acc = dict(ACC, auto_reply=True)
    sess = AccountSession(acc, on_message=lambda *a: None, on_status=lambda *a: None)
    assert sess.status()["auto_reply"] is False  # 无文档强制关


def test_auto_reply_on_with_kb():
    acc = dict(ACC, auto_reply=True, kb_text="小程序 500 元起")
    sess = AccountSession(acc, on_message=lambda *a: None, on_status=lambda *a: None)
    st = sess.status()
    assert st["kb_ready"] is True
    assert st["auto_reply"] is True


def test_restart_keeps_instance():
    sess = AccountSession(ACC, on_message=lambda *a: None, on_status=lambda *a: None)
    orig_ws = sess.ws
    sess.update_account(dict(ACC, name="账号 B"))
    assert sess.status()["name"] == "账号 B"
    assert sess.ws is orig_ws  # 仅名字变化不重建
```

- [ ] **Step 2: 运行确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_runtime.py -q
```

Expected: `ModuleNotFoundError: No module named 'xianyu_cs.runtime'`

- [ ] **Step 3: 实现 runtime.py**

创建 `xianyu_cs/runtime.py`：

```python
"""账号会话运行时：一个账号 = 独立 WS + 订单监控 + 文档知识库 + 回复器。"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Optional

from .config import PROJECT_ROOT
from .kb.document_kb import DocumentKB

logger = logging.getLogger(__name__)

OnMessage = Callable[[str, Dict[str, Any]], Awaitable[None]]
OnStatus = Callable[[str, str, str], None]  # (account_id, phase, info)

KB_DIR = PROJECT_ROOT / "data" / "kbs"


class AccountSession:
    """单账号运行单元。kb_text 为空时自动回复强制关闭。"""

    def __init__(self, account: Dict[str, Any],
                 on_message: OnMessage, on_status: Optional[OnStatus] = None):
        self.account_id = account["id"]
        self.name = account.get("name", account["id"])
        self._account = dict(account)
        self._on_message = on_message
        self._on_status = on_status or (lambda *a: None)
        self._kb: Optional[DocumentKB] = None
        self._ws = None
        self._orders = None
        self._load_kb()

    # ---------- 子组件（延迟构造，便于测试注入） ----------

    @property
    def ws(self):
        return self._ws

    @property
    def orders(self):
        return self._orders

    def _build_ws(self) -> None:
        from .channel.auth import CookieManager
        from .channel.ws_client import XianyuWsClient

        cm = CookieManager(account_id=self.account_id)
        cm.update(self._account.get("cookie", ""))

        async def on_msg(parsed: dict) -> None:
            await self._on_message(self.account_id, parsed)

        self._cm = cm
        self._ws = XianyuWsClient(
            cm, on_msg, lambda phase, info: self._on_status(self.account_id, phase, info)
        )

    def _build_orders(self) -> None:
        from .channel.h5_api import H5Api
        from .orders.monitor import OrderMonitor

        api = H5Api(self._account.get("cookie", ""))
        unb = self._cm.unb() if self._cm else ""

        async def notify(text: str) -> None:
            logger.info("[%s] 订单通知: %s", self.account_id, text)

        self._orders = OrderMonitor(api, notify=notify, own_uid=unb)

    # ---------- 知识库 ----------

    def _load_kb(self) -> None:
        kb_text = self._account.get("kb_text", "")
        self._kb = DocumentKB(kb_text) if kb_text else None

    @property
    def kb(self) -> Optional[DocumentKB]:
        return self._kb

    # ---------- 生命周期 ----------

    def start(self) -> None:
        if self._ws is None:
            self._build_ws()
        if self._orders is None:
            self._build_orders()
        self._ws.start()
        self._orders.start()

    async def stop(self) -> None:
        if self._ws:
            await self._ws.stop()
        if self._orders:
            await self._orders.stop()

    def update_account(self, account: Dict[str, Any]) -> bool:
        """更新配置。cookie/知识库变化返回 True（需重启会话）。"""
        old = self._account
        self._account = dict(account)
        self.name = account.get("name", account["id"])
        cookie_changed = old.get("cookie") != account.get("cookie")
        kb_changed = old.get("kb_text") != account.get("kb_text")
        self._load_kb()
        if cookie_changed:
            self._build_ws()
            self._build_orders()
        return cookie_changed or kb_changed

    def status(self) -> Dict[str, Any]:
        from .tools import load_captcha_url

        auto_reply = bool(self._account.get("auto_reply")) and self._kb is not None
        return {
            "account_id": self.account_id,
            "name": self.name,
            "unb": self._cm.unb() if self._cm else "",
            "enabled": bool(self._account.get("enabled")),
            "auto_reply": auto_reply,
            "kb_ready": self._kb is not None,
            "kb_name": self._account.get("kb_name", ""),
            "ws_phase": self._ws.phase if self._ws else "idle",
            "reconnect_count": self._ws.reconnect_count if self._ws else 0,
            "cookie_ready": len(self._account.get("cookie", "")) > 50,
            "captcha_url": load_captcha_url(self.account_id),
        }

    async def manual_reply(self, cid: str, peer_id: str, text: str) -> bool:
        if not self._ws:
            return False
        ok = await self._ws.send_text(cid, peer_id, text)
        if ok:
            from .storage import add_message

            add_message(cid, "out", peer_id, text, account_id=self.account_id)
        return ok
```

- [ ] **Step 4: 运行确认通过**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_runtime.py -q
```

Expected: `4 passed`（注意：`test_restart_keeps_instance` 中 `sess.ws` 属性在未 start 时为 None，`update_account` 不重建——断言 `sess.ws is orig_ws` 成立）

- [ ] **Step 5: Commit**

```bash
git add xianyu_cs/runtime.py tests/test_runtime.py
git commit -m "feat: AccountSession 单账号运行单元"
```

---

### Task 8: run.py 多会话化

**Files:**
- Modify: `run.py`

- [ ] **Step 1: 改造 Bot.__init__**

```python
def __init__(self, enable_web: bool = True):
    from xianyu_cs.agent.llm import LLMClient
    from xianyu_cs.agent.responder import Responder
    from xianyu_cs.accounts import ensure_migrated, get_account, list_accounts
    from xianyu_cs.kb.loader import KnowledgeBase
    from xianyu_cs.projects.generator import ProjectGenerator
    from xianyu_cs.runtime import AccountSession
    from xianyu_cs.storage import ACCOUNT_1_ID, init_db, migrate_account_ids

    init_db()
    account_1 = ensure_migrated()
    if account_1:
        ACCOUNT_1_ID = account_1
    migrate_account_ids()

    self.kb = KnowledgeBase.load()
    self.llm = LLMClient()
    self.generator = ProjectGenerator(self.llm)
    self.enable_web = enable_web

    self.sessions: Dict[str, AccountSession] = {}
    self._session_order: Dict[str, Any] = {}  # account_id -> account dict
    for acc in list_accounts():
        self._session_order[acc["id"]] = acc
        if acc.get("enabled"):
            self.sessions[acc["id"]] = AccountSession(
                acc, on_message=self._on_message, on_status=self._on_status
            )

    self._started_at = time.time()
    self._server = None
    self._heartbeat_task = None
    self._watch_task = None
```

注意：`storage.ACCOUNT_1_ID` 需改为模块级可赋值（Task 3 已定义 `ACCOUNT_1_ID = ""`，直接赋值即可；文件顶部需 `import xianyu_cs.storage as storage_mod` 或 `from xianyu_cs.storage import ACCOUNT_1_ID` 后用 `storage.ACCOUNT_1_ID = ...` 方式赋值，二选一保持一致）。

- [ ] **Step 2: 改造消息处理回调（原 _on_message 签名改为带 account_id）**

```python
async def _on_message(self, account_id: str, parsed: dict) -> None:
    from xianyu_cs.storage import add_message, upsert_conversation

    for msg in parsed.get("messages", []):
        pnm_id = str(msg.get("pnmId") or "")
        if pnm_id and pnm_id in self._recent_pnm:
            continue
        if len(self._recent_pnm) > 500:
            self._recent_pnm.clear()
        if pnm_id:
            self._recent_pnm.add(pnm_id)

        direction = str(msg.get("direction") or "IN")
        if direction != "IN":
            continue
        sender_id = str(msg.get("senderUserId") or "")
        content = str(msg.get("msgContent") or "").strip()
        s_id = str(msg.get("sId") or "")
        if not sender_id or not content:
            continue
        if self._is_system_sender(sender_id, msg):
            continue

        upsert_conversation(s_id, sender_id, str(msg.get("senderUserName") or ""), account_id=account_id)
        add_message(s_id, "in", sender_id, content, account_id=account_id)
        logger.info("[%s/%s] %s -> %s", account_id, s_id[:12], sender_id[:12], content[:80])

        sess = self.sessions.get(account_id)
        if not sess or not sess.status()["auto_reply"]:
            continue
        await self._auto_reply(sess, s_id, sender_id, content)
```

- [ ] **Step 3: 改造 _auto_reply（带会话参数）**

```python
async def _auto_reply(self, sess, cid: str, peer_id: str, text: str) -> None:
    from xianyu_cs.storage import recent_messages

    history = recent_messages(cid, int(settings.get("agent.max_context_messages", 20)), account_id=sess.account_id)
    try:
        result = await self.responder.respond(sess, cid, peer_id, text, history)
    except Exception:
        logger.exception("回复编排异常")
        return
    if result.text:
        ok = await sess.manual_reply(cid, peer_id, result.text)
        if ok:
            from xianyu_cs.storage import add_message

            add_message(cid, "out", peer_id, result.text, account_id=sess.account_id)
```

`self.responder` 改为单例 Responder（共享 LLM），`respond()` 第一参数改为会话对象（Task 9 会调整 Responder 签名）。

- [ ] **Step 4: 新增 _on_status 与 _watch_accounts**

```python
def _on_status(self, account_id: str, phase: str, info: str) -> None:
    logger.info("账号 %s WS 状态: %s %s", account_id, phase, info)

async def _watch_accounts(self, poll_interval: float = 5) -> None:
    """监听 accounts.json 变化：增删改/开关动态生效。"""
    from xianyu_cs.accounts import list_accounts

    last = {a["id"]: a for a in list_accounts()}
    while True:
        await asyncio.sleep(poll_interval)
        try:
            current = {a["id"]: a for a in list_accounts()}
        except Exception:
            continue
        if current == last:
            continue
        for acc_id in set(last) - set(current):      # 删除
            sess = self.sessions.pop(acc_id, None)
            if sess:
                await sess.stop()
        for acc_id, acc in current.items():          # 新增/更新
            old = last.get(acc_id)
            sess = self.sessions.get(acc_id)
            if sess is None and acc.get("enabled"):
                self.sessions[acc_id] = AccountSession(
                    acc, on_message=self._on_message, on_status=self._on_status
                )
                self.sessions[acc_id].start()
            elif sess is not None and not acc.get("enabled"):
                await sess.stop()
                self.sessions.pop(acc_id, None)
            elif sess is not None and acc.get("enabled") and old != acc:
                restart = sess.update_account(acc)
                if restart:
                    await sess.stop()
                    sess.start()
        last = current
```

- [ ] **Step 5: 改造 run() 与 status()**

`run()` 中：

```python
async def run(self) -> None:
    if not self.sessions:
        logger.warning("未启用任何账号（accounts.json 无 enabled 账号）")
    for sess in self.sessions.values():
        sess.start()
    self._heartbeat_task = asyncio.create_task(self._heartbeat())
    self._watch_task = asyncio.create_task(self._watch_accounts())
    ...（web 部分不变）
```

`status()` 中：

```python
def status(self) -> Dict[str, Any]:
    from xianyu_cs.storage import count_orders
    from xianyu_cs.tools import load_captcha_url

    first = next(iter(self.sessions.values()), None)
    return {
        "accounts": [sess.status() for sess in self.sessions.values()],
        "ws_phase": first.ws.phase if first else "no_account",
        "reconnect_count": first.ws.reconnect_count if first else 0,
        "total_synced": count_orders(),
        "uptime_sec": int(time.time() - self._started_at),
        "llm_available": self.llm.available,
        "cookie_ready": bool(self.sessions),
        "unb": first.status()["unb"] if first else "",
        "captcha_url": first.status()["captcha_url"] if first else "",
    }
```

删除原 `_watch_cookie` 任务（config.yaml cookie 热更新已由账号迁移取代）；`send_reply` 相关旧方法保留给 dashboard 手动回复（改为走会话）。

- [ ] **Step 6: 验证**

```powershell
.\.venv\Scripts\python.exe -m py_compile run.py xianyu_cs\runtime.py
.\.venv\Scripts\python.exe -m pytest tests -q
```

Expected: 全部通过（responder 签名调整在 Task 9，若 Task 9 未完成此处 `responder.respond` 调用先保留旧签名兼容——本任务先保证可编译、存储与既有测试绿）

- [ ] **Step 7: Commit**

```bash
git add run.py
git commit -m "feat: Bot 多会话管理（启停/热更新/状态聚合）"
```

---

### Task 9: Responder 文档模式

**Files:**
- Modify: `xianyu_cs/agent/responder.py`
- Create: `tests/test_responder_doc.py`

- [ ] **Step 1: 写失败测试**

创建 `tests/test_responder_doc.py`：

```python
"""文档模式回复测试（mock LLM）。"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from xianyu_cs.agent.responder import ReplyResult, Responder


class FakeLLM:
    def __init__(self):
        self.last_system = ""

    async def chat(self, messages, **kwargs):
        self.last_system = messages[0]["content"]
        return "根据文档，小程序报价 500 元。"


class FakeKB:
    def get_template(self, key, default=""):
        return default

    def match_project_type(self, text):
        return None

    def judge_complexity(self, text):
        return "简单"

    def get_addon(self, addon_id):
        return None


def make_sess(kb_text="小程序报价 500 元起，工期 3 天。"):
    from xianyu_cs.kb.document_kb import DocumentKB

    return SimpleNamespace(account_id="a1", kb=DocumentKB(kb_text) if kb_text else None,
                           status=lambda: {"auto_reply": True})


@pytest.mark.asyncio
async def test_doc_mode_uses_document_context():
    llm = FakeLLM()
    kb = FakeKB()
    r = Responder(kb, llm, SimpleNamespace(
        get=lambda k, d=None: {"agent.auto_reply": True}.get(k, d),
        as_dict=lambda: {},
    ))
    sess = make_sess()
    result = await r.respond(sess, "c1", "p1", "小程序多少钱？", [])
    assert result.text
    assert "500 元" in llm.last_system or "500 元" in result.text


@pytest.mark.asyncio
async def test_no_doc_disables_auto_reply():
    llm = FakeLLM()
    kb = FakeKB()
    r = Responder(kb, llm, SimpleNamespace(get=lambda k, d=None: True, as_dict=lambda: {}))
    sess = make_sess(kb_text="")
    result = await r.respond(sess, "c1", "p1", "你好", [])
    assert result.text == ""  # 无文档不自动回复
```

- [ ] **Step 2: 运行确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_responder_doc.py -q
```

Expected: 失败（Responder.respond 不接受会话参数）

- [ ] **Step 3: 修改 responder.py**

`Responder.respond` 签名改为 `async def respond(self, sess, cid, peer_id, text, history) -> ReplyResult`：

```python
async def respond(self, sess, cid: str, peer_id: str, text: str,
                  history: List[Dict[str, Any]]) -> ReplyResult:
    doc_kb = getattr(sess, "kb", None)
    if doc_kb is None:
        return ReplyResult()  # 无文档：自动回复禁用（调用方跳过发送）
    self._doc = doc_kb
    try:
        ...  # 现有意图分派逻辑保留，但各分支优先使用文档上下文
    finally:
        self._doc = None
```

文档模式核心改动（`_handle_quote`、`_handle_smalltalk`、`_handle_after_sale` 内）：

```python
def _doc_system_prompt(self, text: str) -> str:
    """基于买家消息检索文档片段，构建 system prompt。"""
    if self._doc is None:
        return SELLER_SYSTEM_PROMPT
    ctx = self._doc.build_context(text, max_chars=8000)
    if ctx:
        return (
            "你是闲鱼卖家智能客服。以下是该账号的知识库手册（按买家问题检索的片段），"
            "报价与回答必须严格依据手册内容：\n---手册---\n" + ctx
            + "\n---手册结束---\n若手册未覆盖，礼貌告知并引导进一步沟通。"
        )
    return SELLER_SYSTEM_PROMPT
```

`_handle_quote` 改为（文档模式下不再走结构化 build_quote）：

```python
async def _handle_quote(self, cid: str, peer_id: str, text: str) -> ReplyResult:
    if self._doc is not None:
        reply = await self.llm.chat(
            [
                {"role": "system", "content": self._doc_system_prompt(text)},
                {"role": "user", "content": f"买家需求：{text}\n请依据手册给出报价、工期与交付内容，简洁中文。"},
            ],
            temperature=0.4,
            max_tokens=300,
        )
        if reply:
            return ReplyResult(text=reply[:300])
    ...  # 原结构化报价逻辑保留为无文档兜底（不会走到，因 respond 已拦截）
```

`_handle_smalltalk` 同理，system prompt 换 `self._doc_system_prompt(text)`。

- [ ] **Step 4: 运行确认通过**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_responder_doc.py tests/test_responder.py -q
```

Expected: `all passed`

- [ ] **Step 5: Commit**

```bash
git add xianyu_cs/agent/responder.py tests/test_responder_doc.py
git commit -m "feat: Responder 文档模式（LLM+手册上下文，无文档禁自动回复）"
```

---

### Task 10: dashboard 账号管理 API

**Files:**
- Modify: `xianyu_cs/web/dashboard.py`
- Create: `tests/test_dashboard_accounts.py`

- [ ] **Step 1: 写失败测试**

创建 `tests/test_dashboard_accounts.py`（用 fastapi TestClient + 假 bot）：

```python
"""账号管理 API 测试。"""
from __future__ import annotations

import io

from fastapi.testclient import TestClient

from xianyu_cs.web.dashboard import create_app


class FakeBot:
    def __init__(self):
        self.accounts = {}

    def status(self):
        return {"accounts": [a["status"] for a in self.accounts.values()]}

    def restart_account(self, account_id):
        return True

    def delete_account(self, account_id):
        self.accounts.pop(account_id, None)

    def list_accounts_api(self):
        return [dict(a, masked_cookie=a["cookie"][:12] + "…") for a in self.accounts.values()]

    def update_account_api(self, account_id, body):
        acc = self.accounts[account_id]
        for f in ("name", "cookie", "enabled", "auto_reply"):
            v = getattr(body, f, None)
            if v is not None:
                acc[f] = v
        return acc

    def upload_kb(self, account_id, file):
        data = file.file.read()
        acc = self.accounts[account_id]
        acc["kb_name"] = file.filename
        return {"kb_name": file.filename, "kb_text_len": len(data),
                "preview": data.decode("utf-8", "replace")[:500], "truncated": False}

    def get_kb(self, account_id):
        acc = self.accounts[account_id]
        return {"kb_name": acc.get("kb_name", ""), "preview": ""}

    def delete_kb(self, account_id):
        acc = self.accounts[account_id]
        acc["kb_name"] = ""

    def add_account(self, name, cookie, enabled=True):
        from xianyu_cs.accounts import new_account_id

        acc_id = new_account_id(cookie)
        acc = {"id": acc_id, "name": name, "cookie": cookie, "enabled": enabled,
               "auto_reply": False, "kb_name": "", "status": {"account_id": acc_id, "name": name}}
        self.accounts[acc_id] = acc
        return acc


@pytest.fixture
def client():
    bot = FakeBot()
    return TestClient(create_app(bot)), bot


def test_list_accounts_empty(client):
    c, _ = client
    r = c.get("/api/accounts")
    assert r.status_code == 200
    assert r.json() == []


def test_create_and_list(client):
    c, _ = client
    r = c.post("/api/accounts", json={"name": "账号A", "cookie": "unb=1001; _m_h5_tk=t1"})
    assert r.status_code == 200
    data = r.json()
    assert data["id"] == "1001"
    lst = c.get("/api/accounts").json()
    assert len(lst) == 1
    assert lst[0]["masked_cookie"].startswith("unb=1001")


def test_update_account(client):
    c, _ = client
    acc = c.post("/api/accounts", json={"name": "A", "cookie": "unb=1; _m_h5_tk=t"}).json()
    r = c.put(f"/api/accounts/{acc['id']}", json={"name": "A2", "enabled": False})
    assert r.status_code == 200
    assert r.json()["name"] == "A2"


def test_delete_account(client):
    c, _ = client
    acc = c.post("/api/accounts", json={"name": "A", "cookie": "unb=2; _m_h5_tk=t"}).json()
    assert c.delete(f"/api/accounts/{acc['id']}").status_code == 200
    assert c.get("/api/accounts").json() == []


def test_upload_kb(client):
    c, bot = client
    acc = c.post("/api/accounts", json={"name": "A", "cookie": "unb=3; _m_h5_tk=t"}).json()
    files = {"file": ("kb.txt", io.BytesIO("小程序报价 500 元".encode("utf-8")), "text/plain")}
    r = c.post(f"/api/accounts/{acc['id']}/kb", files=files)
    assert r.status_code == 200
    body = r.json()
    assert body["kb_name"] == "kb.txt"
    assert "500 元" in body["preview"]
    g = c.get(f"/api/accounts/{acc['id']}/kb")
    assert g.json()["kb_name"] == "kb.txt"


def test_masked_cookie_no_full_secret(client):
    c, _ = client
    acc = c.post("/api/accounts", json={"name": "A", "cookie": "unb=9; _m_h5_tk=SECRETVALUE"}).json()
    assert "SECRETVALUE" not in c.get("/api/accounts").json()[0]["masked_cookie"]
```

- [ ] **Step 2: 运行确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_dashboard_accounts.py -q
```

Expected: 失败（接口不存在 404）

- [ ] **Step 3: 实现 dashboard.py 扩展**

在 `create_app(bot)` 内新增（`_check` 鉴权沿用）：

```python
from fastapi import UploadFile, File  # 顶部导入

def _mask_cookie(cookie: str) -> str:
    if len(cookie) <= 20:
        return cookie[:6] + "…"
    return cookie[:12] + "…(长度 %d)" % len(cookie)

@app.get("/api/accounts")
async def list_accounts(authorization: Optional[str] = Header(None)):
    _check(authorization)
    return bot.list_accounts_api()

@app.post("/api/accounts")
async def create_account(body: AccountBody, authorization: Optional[str] = Header(None)):
    _check(authorization)
    return bot.add_account(body.name, body.cookie, body.enabled if body.enabled is not None else True)

@app.put("/api/accounts/{account_id}")
async def update_account(account_id: str, body: AccountUpdateBody, authorization: Optional[str] = Header(None)):
    _check(authorization)
    return bot.update_account_api(account_id, body)

@app.delete("/api/accounts/{account_id}")
async def delete_account(route_id: str, authorization: Optional[str] = Header(None)):
    _check(authorization)
    bot.delete_account(route_id)
    return {"ok": True}

@app.post("/api/accounts/{account_id}/kb")
async def upload_kb(route_id: str, file: UploadFile = File(...),
                    authorization: Optional[str] = Header(None)):
    _check(authorization)
    return bot.upload_kb(route_id, file)

@app.get("/api/accounts/{account_id}/kb")
async def get_kb(route_id: str, authorization: Optional[str] = Header(None)):
    _check(authorization)
    return bot.get_kb(route_id)

@app.delete("/api/accounts/{account_id}/kb")
async def delete_kb(route_id: str, authorization: Optional[str] = Header(None)):
    _check(authorization)
    bot.delete_kb(route_id)
    return {"ok": True}

@app.post("/api/accounts/{account_id}/restart")
async def restart_account(route_id: str, authorization: Optional[str] = Header(None)):
    _check(authorization)
    bot.restart_account(route_id)
    return {"ok": True}
```

Pydantic 模型（模块级）：

```python
class AccountBody(BaseModel):
    name: str
    cookie: str
    enabled: Optional[bool] = None


class AccountUpdateBody(BaseModel):
    name: Optional[str] = None
    cookie: Optional[str] = None
    enabled: Optional[bool] = None
    auto_reply: Optional[bool] = None
```

- [ ] **Step 4: 运行确认通过**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_dashboard_accounts.py -q
```

Expected: `6 passed`（FakeBot 需补 `list_accounts_api`/`update_account_api`/`upload_kb`/`get_kb`/`delete_kb` 方法——测试的 FakeBot 内补齐，实现这些方法时同步在 run.py 的 Bot 中实现真实版本，见 Task 11）

- [ ] **Step 5: Commit**

```bash
git add xianyu_cs/web/dashboard.py tests/test_dashboard_accounts.py
git commit -m "feat: /api/accounts 账号管理接口（增删改查/上传知识库）"
```

---

---

### Task 11: Bot 账号管理业务方法与知识库落盘

**Files:**
- Modify: `xianyu_cs/kb/doc_loader.py`（追加 store_kb）
- Modify: `tests/test_doc_loader.py`（追加 store_kb 测试）
- Modify: `run.py`（Bot 账号管理方法）

- [ ] **Step 1: 写失败测试（store_kb）**

在 `tests/test_doc_loader.py` 末尾追加：

```python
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
```

- [ ] **Step 2: 运行确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_doc_loader.py -q
```

Expected: 失败（`AttributeError: module 'xianyu_cs.kb.doc_loader' has no attribute 'store_kb'`）

- [ ] **Step 3: 实现 store_kb**

在 `xianyu_cs/kb/doc_loader.py` 追加：

```python
KB_DIR = PROJECT_ROOT / "data" / "kbs"   # 文件顶部常量区（需 import PROJECT_ROOT）
MAX_FILE_BYTES = 10 * 1024 * 1024


def store_kb(account_id: str, filename: str, data: bytes) -> Dict[str, Any]:
    """校验 → 原样落盘 → 解析 → 更新账号记录。返回解析信息。"""
    suffix = Path(filename).suffix.lower()
    if suffix not in (".txt", ".docx", ".pdf"):
        raise UnsupportedFormat(f"仅支持 txt/docx/pdf，收到 {suffix}")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("文件超过 10MB 上限")
    kb_dir = KB_DIR / account_id
    kb_dir.mkdir(parents=True, exist_ok=True)
    raw_path = kb_dir / filename
    raw_path.write_bytes(data)
    text = extract_text(raw_path)
    (kb_dir / "kb.txt").write_text(text, encoding="utf-8")
    from datetime import datetime

    from ..accounts import get_account, upsert_account

    acc = get_account(account_id)
    acc["kb_file"] = str(raw_path)
    acc["kb_name"] = filename
    acc["kb_loaded_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    upsert_account(acc)
    return {
        "kb_name": filename,
        "kb_text_len": len(text),
        "preview": text[:500],
        "truncated": len(text) >= MAX_TEXT_CHARS,
    }
```

注意 `doc_loader.py` 顶部补 `from ..config import PROJECT_ROOT` 与 `from typing import Any, Dict`（若未导入）。

- [ ] **Step 4: 运行确认通过**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_doc_loader.py -q
```

Expected: `7 passed`

- [ ] **Step 5: 实现 Bot 账号管理方法（run.py）**

在 `Bot` 类中追加（复用 accounts/runtime/doc_loader）。方法内使用 `KB_DIR` 时统一 `from xianyu_cs.kb.doc_loader import KB_DIR`（建议在 Bot 模块顶部一次性导入）：

```python
# ---------- 账号管理（供 dashboard API 调用） ----------

def list_accounts_api(self) -> list:
    from xianyu_cs.accounts import list_accounts

    out = []
    for acc in list_accounts():
        sess = self.sessions.get(acc["id"])
        status = sess.status() if sess else {
            "account_id": acc["id"], "name": acc.get("name", acc["id"]),
            "unb": acc.get("unb", ""), "enabled": False, "auto_reply": False,
            "kb_ready": bool(acc.get("kb_name")), "kb_name": acc.get("kb_name", ""),
            "ws_phase": "stopped", "reconnect_count": 0,
            "cookie_ready": len(acc.get("cookie", "")) > 50, "captcha_url": "",
        }
        item = {k: status[k] for k in (
            "account_id", "name", "unb", "enabled", "auto_reply", "kb_ready",
            "kb_name", "ws_phase", "reconnect_count", "cookie_ready", "captcha_url",
        )}
        cookie = acc.get("cookie", "")
        item["masked_cookie"] = (cookie[:12] + "…(长度 %d)" % len(cookie)) if len(cookie) > 20 else cookie
        out.append(item)
    return out

def add_account(self, name: str, cookie: str, enabled: bool = True) -> dict:
    from xianyu_cs.accounts import new_account_id, upsert_account

    acc_id = new_account_id(cookie)
    acc = {"id": acc_id, "name": name, "cookie": cookie, "enabled": enabled,
           "auto_reply": False, "created_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    upsert_account(acc)
    if enabled:
        self._start_session(acc)
    return self._account_public(acc_id)

def update_account_api(self, account_id: str, body) -> dict:
    from xianyu_cs.accounts import get_account, upsert_account

    acc = get_account(account_id)
    for field in ("name", "cookie", "enabled", "auto_reply"):
        value = getattr(body, field, None)
        if value is not None:
            acc[field] = value
    if acc.get("auto_reply") and not acc.get("kb_name"):
        acc["auto_reply"] = False  # 无文档强制关
    upsert_account(acc)
    sess = self.sessions.get(account_id)
    if sess is not None:
        restart = sess.update_account(acc)
        if acc.get("enabled") and restart:
            asyncio.create_task(self._restart_session(sess))
        if not acc.get("enabled"):
            asyncio.create_task(self._stop_session(account_id))
    elif acc.get("enabled"):
        self._start_session(acc)
    return self._account_public(account_id)

def delete_account(self, account_id: str) -> None:
    from xianyu_cs.accounts import delete_account as delete_cfg

    sess = self.sessions.pop(account_id, None)
    if sess:
        asyncio.create_task(self._stop_session(account_id))
    delete_cfg(account_id)
    from xianyu_cs.kb.doc_loader import KB_DIR

    kb_dir = KB_DIR / account_id
    if kb_dir.exists():
        import shutil
        shutil.rmtree(kb_dir, ignore_errors=True)

def upload_kb(self, account_id: str, file) -> dict:
    from xianyu_cs.kb.doc_loader import store_kb

    data = file.file.read() if hasattr(file, "file") else file.read()
    info = store_kb(account_id, file.filename, data)
    sess = self.sessions.get(account_id)
    if sess:
        acc = sess._account
        acc["kb_name"] = info["kb_name"]
        acc["kb_text"] = (KB_DIR / account_id / "kb.txt").read_text(encoding="utf-8")
        sess.update_account(acc)
        asyncio.create_task(self._restart_session(sess))
    return info

def get_kb(self, account_id: str) -> dict:
    from xianyu_cs.accounts import get_account

    acc = get_account(account_id)
    name = acc.get("kb_name", "")
    text = ""
    from xianyu_cs.kb.doc_loader import KB_DIR

    txt_path = KB_DIR / account_id / "kb.txt"
    if txt_path.exists():
        text = txt_path.read_text(encoding="utf-8")[:500]
    return {"kb_name": name, "preview": text}

def delete_kb(self, account_id: str) -> None:
    from xianyu_cs.accounts import get_account, upsert_account

    acc = get_account(account_id)
    acc["kb_file"] = ""
    acc["kb_name"] = ""
    acc["kb_loaded_at"] = ""
    acc["auto_reply"] = False
    upsert_account(acc)
    from xianyu_cs.kb.doc_loader import KB_DIR

    kb_dir = KB_DIR / account_id
    if kb_dir.exists():
        import shutil
        shutil.rmtree(kb_dir, ignore_errors=True)
    sess = self.sessions.get(account_id)
    if sess:
        sess._account = dict(acc)
        sess._load_kb()
        asyncio.create_task(self._restart_session(sess))

def restart_account(self, account_id: str) -> None:
    sess = self.sessions.get(account_id)
    if sess:
        asyncio.create_task(self._restart_session(sess))

def _start_session(self, acc: dict) -> None:
    if acc["id"] in self.sessions:
        return
    from xianyu_cs.runtime import AccountSession

    kb_dir = KB_DIR / acc["id"]
    txt_path = kb_dir / "kb.txt"
    if txt_path.exists():
        acc = dict(acc, kb_text=txt_path.read_text(encoding="utf-8"))
    sess = AccountSession(acc, on_message=self._on_message, on_status=self._on_status)
    self.sessions[acc["id"]] = sess
    sess.start()

async def _stop_session(self, account_id: str) -> None:
    sess = self.sessions.pop(account_id, None)
    if sess:
        await sess.stop()

async def _restart_session(self, sess) -> None:
    await sess.stop()
    if sess.account_id in self.sessions and self.sessions[sess.account_id] is sess:
        sess.start()

def _account_public(self, account_id: str) -> dict:
    for item in self.list_accounts_api():
        if item["account_id"] == account_id:
            return item
    return {"account_id": account_id}
```

说明：`KB_DIR` 需要 `from xianyu_cs.kb.doc_loader import KB_DIR`；`_start_session` 内读 kb.txt 注入 `kb_text` 供 AccountSession 使用（AccountSession 构造函数已支持 `account["kb_text"]`）。

- [ ] **Step 6: 验证**

```powershell
.\.venv\Scripts\python.exe -m py_compile run.py xianyu_cs\kb\doc_loader.py
.\.venv\Scripts\python.exe -m pytest tests/test_doc_loader.py tests/test_accounts.py -q
```

Expected: 全部通过

- [ ] **Step 7: Commit**

```bash
git add xianyu_cs/kb/doc_loader.py tests/test_doc_loader.py run.py
git commit -m "feat: Bot 账号管理业务方法与知识库落盘"
```

---

### Task 12: 面板 API 客户端扩展

**Files:**
- Modify: `xianyu_cs/desktop/api.py`

- [ ] **Step 1: 阅读现有实现确认请求 helper**

```powershell
Get-Content xianyu_cs\desktop\api.py
```

确认现有的 `_get/_post` 或等价 helper 的签名与错误处理（项目用 requests 或 httpx）。以下代码假设存在 `_request(method, path, **kwargs)` 模式；若实际 helper 不同，按其模式改写。

- [ ] **Step 2: 追加账号管理方法**

在 `PanelApi` 类末尾追加：

```python
    # ---------- 多账号管理 ----------

    def list_accounts(self):
        return self._get("/api/accounts")

    def create_account(self, name, cookie, enabled=True):
        return self._post("/api/accounts", json={
            "name": name, "cookie": cookie, "enabled": enabled,
        })

    def update_account(self, account_id, **fields):
        return self._post(f"/api/accounts/{account_id}", json=fields)

    def delete_account(self, account_id):
        return self._delete(f"/api/accounts/{account_id}")

    def upload_kb(self, account_id, filename, data):
        return self._post(f"/api/accounts/{account_id}/kb", files={
            "file": (filename, data),
        })

    def get_kb(self, account_id):
        return self._get(f"/api/accounts/{account_id}/kb")

    def delete_kb(self, account_id):
        return self._delete(f"/api/accounts/{account_id}/kb")

    def restart_account(self, account_id):
        return self._post(f"/api/accounts/{account_id}/restart")
```

若现有类没有 `_delete`，一并添加（对照 `_get/_post` 实现）。数据接口方法（conversations/orders/projects/audit）增加可选参数 `account_id=None`，非 None 时加入 query。

- [ ] **Step 3: 验证**

```powershell
.\.venv\Scripts\python.exe -m py_compile xianyu_cs\desktop\api.py
```

Expected: 无输出（编译通过）

- [ ] **Step 4: Commit**

```bash
git add xianyu_cs/desktop/api.py
git commit -m "feat: 面板 API 客户端账号管理方法"
```

---

### Task 13: 面板 UI（侧边栏账号区 + 账号管理页 + 数据过滤）

**Files:**
- Modify: `xianyu_cs/desktop/app.py`

UI 沿用现有苹果风组件（IconBadge/药丸选中/卡片）。分 4 步实现，每步后跑离屏渲染验证脚本。

- [ ] **Step 1: 侧边栏账号区**

在 `MainWindow` 侧边栏布局中、导航按钮之前插入（定位：现有 sidebar 构建代码中 `self.nav_buttons` 循环之前，约 app.py:1245）：

```python
        # 账号区
        account_label = QLabel("账号")
        account_label.setObjectName("sectionLabel")
        sidebar_layout.addWidget(account_label)
        self.account_buttons: Dict[str, QPushButton] = {}
        self._account_row = QVBoxLayout()
        sidebar_layout.addLayout(self._account_row)
        refresh_btn = QPushButton("管理账号…")
        refresh_btn.setObjectName("toolbtn")
        refresh_btn.clicked.connect(self._open_accounts_page)
        sidebar_layout.addWidget(refresh_btn)
        sidebar_layout.addSpacing(10)
```

新增方法（MainWindow 内）：

```python
    def _rebuild_account_buttons(self, accounts: List[dict]) -> None:
        """重建侧边栏账号按钮。accounts 为空时显示占位提示。"""
        from xianyu_cs.desktop.api import PanelApi  # 若未导入

        while self._account_row.count():
            item = self._account_row.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self.account_buttons.clear()
        if not accounts:
            hint = QLabel("未配置账号")
            hint.setStyleSheet(f"font-size: 11px; color: {TEXT_2}; padding: 4px 12px;")
            self._account_row.addWidget(hint)
            return
        for acc in accounts:
            btn = QPushButton()
            btn.setCheckable(True)
            btn.setFixedHeight(36)
            aid = acc.get("account_id", "")
            name = acc.get("name", aid)
            online = acc.get("ws_phase") == "registered"
            dot = "#34c759" if online else "#aeaeb2"
            doc = "📄 " if acc.get("kb_ready") else ""
            btn.setText(f"  {doc}{name}")
            btn.setStyleSheet(
                "QPushButton{background:transparent;border:none;border-radius:9px;"
                "padding:0 12px;text-align:left;font-size:13px;color:#3a3a3c}"
                "QPushButton:checked{background:#0071e3;color:#ffffff;font-weight:600}"
            )
            btn.clicked.connect(lambda _c=False, a=aid: self._switch_account(a))
            self._account_row.addWidget(btn)
            self.account_buttons[aid] = btn
        self._sync_account_selection()
```

`_switch_account(account_id)`：记录 `self.current_account_id`、更新按钮选中态、刷新数据页与 Hero；`_sync_account_selection()` 按 `current_account_id` 设置 `setChecked`。

`_on_status_data(d)`（现有 status 轮询回调）中调用 `_rebuild_account_buttons(d.get("accounts", []))`，并把 Hero 改为展示当前账号（首次拉取时若 `current_account_id` 为空取第一个账号 id）。

- [ ] **Step 2: 账号管理页**

新增页面类（放在 `StatPage` 之后）：

```python
_ACCOUNT_COLORS = [ACCENT, GREEN, ORANGE, INDIGO, PURPLE, TEAL]


class AccountsPage(QWidget):
    """账号管理：卡片网格 + 添加/编辑/删除/上传知识库。"""

    def __init__(self, api: PanelApi, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._api = api
        self._accounts: List[dict] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        head = QHBoxLayout()
        title = QLabel("账号管理")
        title.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {TEXT};")
        head.addWidget(title)
        head.addStretch(1)
        add_btn = QPushButton("＋ 添加账号")
        add_btn.setObjectName("toolbtn")
        add_btn.clicked.connect(self._open_edit_dialog)
        head.addWidget(add_btn)
        layout.addLayout(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._grid_host = QWidget()
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(14)
        scroll.setWidget(self._grid_host)
        layout.addWidget(scroll, 1)

    def refresh(self) -> None:
        try:
            self._accounts = self._api.list_accounts() or []
        except Exception:
            self._accounts = []
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        if not self._accounts:
            empty = QLabel("还没有账号，点击右上角“添加账号”开始")
            empty.setStyleSheet(f"font-size: 13px; color: {TEXT_2};")
            self._grid.addWidget(empty, 0, 0)
            return
        for i, acc in enumerate(self._accounts):
            self._grid.addWidget(self._build_card(acc), i // 2, i % 2)

    def _build_card(self, acc: dict) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        top = QHBoxLayout()
        aid = acc.get("account_id", "")
        badge = IconBadge((acc.get("name") or "?")[:1], _ACCOUNT_COLORS[sum(ord(ch) for ch in aid) % len(_ACCOUNT_COLORS)], 36, 10)
        top.addWidget(badge)
        info = QVBoxLayout()
        info.setSpacing(1)
        nm = QLabel(acc.get("name", acc.get("account_id", "")))
        nm.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {TEXT};")
        uid = QLabel("UID " + (acc.get("unb") or acc.get("account_id", "")))
        uid.setStyleSheet(f"font-size: 11px; color: {TEXT_2};")
        info.addWidget(nm)
        info.addWidget(uid)
        top.addLayout(info)
        top.addStretch(1)
        phase = acc.get("ws_phase", "stopped")
        dot = "#34c759" if phase == "registered" else ("#ff9f0a" if phase == "reconnecting" else "#aeaeb2")
        status_lbl = QLabel("● " + phase)
        status_lbl.setStyleSheet(f"font-size: 11px; color: {dot};")
        top.addWidget(status_lbl)
        lay.addLayout(top)

        kb_text = acc.get("kb_name") or "未上传知识库"
        kb_ok = bool(acc.get("kb_ready"))
        kb_lbl = QLabel("知识库：" + kb_text)
        kb_lbl.setStyleSheet(
            f"font-size: 12px; color: {TEXT} ;" if kb_ok else f"font-size: 12px; color: {RED};"
        )
        lay.addWidget(kb_lbl)

        row = QHBoxLayout()
        on_ck = QCheckBox("在线")
        on_ck.setChecked(bool(acc.get("enabled")))
        on_ck.stateChanged.connect(lambda s, a=acc: self._toggle_enabled(a, s))
        rep_ck = QCheckBox("自动回复")
        rep_ck.setChecked(bool(acc.get("auto_reply")))
        rep_ck.setEnabled(kb_ok)
        rep_ck.stateChanged.connect(lambda s, a=acc: self._toggle_auto_reply(a, s))
        row.addWidget(on_ck)
        row.addWidget(rep_ck)
        row.addStretch(1)
        edit_btn = QPushButton("编辑")
        edit_btn.setObjectName("toolbtn")
        edit_btn.clicked.connect(lambda: self._open_edit_dialog(acc))
        del_btn = QPushButton("删除")
        del_btn.setObjectName("toolbtn")
        del_btn.setStyleSheet(del_btn.styleSheet() + f"QPushButton{{color:{RED}}}")
        del_btn.clicked.connect(lambda: self._delete(acc))
        row.addWidget(edit_btn)
        row.addWidget(del_btn)
        lay.addLayout(row)
        return card

    def _toggle_enabled(self, acc: dict, state: int) -> None:
        self._api.update_account(acc["account_id"], enabled=bool(state))
        self.refresh()

    def _toggle_auto_reply(self, acc: dict, state: int) -> None:
        self._api.update_account(acc["account_id"], auto_reply=bool(state))
        self.refresh()

    def _delete(self, acc: dict) -> None:
        from PySide6.QtWidgets import QMessageBox

        box = QMessageBox(self)
        box.setWindowTitle("删除账号")
        box.setText(f"确定删除账号“{acc.get('name', '')}”？历史会话/订单数据保留，但不再展示。")
        box.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
        if box.exec() == QMessageBox.StandardButton.Ok:
            self._api.delete_account(acc["account_id"])
            self.refresh()

    def _open_edit_dialog(self, acc: Optional[dict] = None) -> None:
        dlg = AccountDialog(self._api, self, acc)
        if dlg.exec():
            self.refresh()
```

新增 `AccountDialog`（放在 AccountsPage 之后）：

```python
class AccountDialog(QDialog):
    """新增/编辑账号：名称、cookie、上传文档。"""

    def __init__(self, api: PanelApi, parent=None, account: Optional[dict] = None):
        super().__init__(parent)
        self._api = api
        self._account = account or {}
        self.setWindowTitle("添加账号" if not account else "编辑账号")
        self.setFixedWidth(480)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        self._name = QLineEdit(account.get("name", "") if account else "")
        self._name.setPlaceholderText("账号昵称（如：主号 / 小号）")
        self._cookie = QPlainTextEdit(account.get("cookie", "") if account else "")
        self._cookie.setPlaceholderText("粘贴完整 Cookie（含 unb= 与 _m_h5_tk=）")
        self._cookie.setFixedHeight(120)
        self._kb_label = QLabel("知识库：" + (account.get("kb_name") or "未上传"))
        self._kb_label.setStyleSheet(f"font-size: 12px; color: {TEXT_2};")
        kb_btn = QPushButton("上传知识库（txt/docx/pdf）")
        kb_btn.setObjectName("toolbtn")
        kb_btn.clicked.connect(self._pick_kb)
        lay.addWidget(QLabel("昵称"))
        lay.addWidget(self._name)
        lay.addWidget(QLabel("Cookie"))
        lay.addWidget(self._cookie)
        lay.addWidget(self._kb_label)
        lay.addWidget(kb_btn)

        btns = QHBoxLayout()
        cancel = QPushButton("取消")
        cancel.setObjectName("toolbtn")
        cancel.clicked.connect(self.reject)
        save = QPushButton("保存")
        save.setObjectName("toolbtn")
        save.clicked.connect(self._save)
        btns.addStretch(1)
        btns.addWidget(cancel)
        btns.addWidget(save)
        lay.addLayout(btns)

    def _pick_kb(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(
            self, "选择知识库文档", "", "文档 (*.txt *.docx *.pdf)"
        )
        if not path:
            return
        from pathlib import Path

        with open(path, "rb") as fh:
            self._pending_kb = (Path(path).name, fh.read())
        self._kb_label.setText("知识库：待上传 " + Path(path).name)

    def _save(self) -> None:
        name = self._name.text().strip()
        cookie = self._cookie.toPlainText().strip()
        if not name or not cookie:
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.warning(self, "提示", "昵称和 Cookie 不能为空")
            return
        if self._account:
            fields = {"name": name, "cookie": cookie}
            self._api.update_account(self._account["account_id"], **fields)
            aid = self._account["account_id"]
        else:
            created = self._api.create_account(name, cookie, enabled=True)
            aid = created["account_id"]
        if getattr(self, "_pending_kb", None):
            fname, data = self._pending_kb
            self._api.upload_kb(aid, fname, data)
        self.accept()
```

- [ ] **Step 3: 数据页账号过滤 + Hero 当前账号**

1. `TablePage` 增加 `account_id: str = ""` 属性；`ApiWorker` 的 fetch 方法（conversations/orders/projects/audit）带 `account_id` 参数；`MainWindow._switch_page` 刷新时传 `self.current_account_id`。
2. `MainWindow` 增加 `self.current_account_id = ""`；`_switch_account(aid)` 设置并刷新当前页与 Hero；`_on_status_data` 更新 Hero 头部为当前账号名称（`accounts` 列表中匹配）。
3. `_rebuild_account_buttons` 中 `_sync_account_selection` 保证按钮高亮与 `current_account_id` 一致；账号被删除时回退到第一个账号。

- [ ] **Step 4: 离屏渲染验证**

写临时验证脚本 `_ui_acct.py`（模式同此前验证，offscreen 平台）：

```python
import os, sys, io
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, r"E:\codex\xianyu-bishi-cs")
from PySide6.QtWidgets import QApplication
import xianyu_cs.desktop.app as A

app = QApplication([])
app.setStyleSheet(A.APP_QSS)
win = A.MainWindow()
win.resize(1120, 720)
win.show()
# 手工注入账号数据（不依赖服务）
win._rebuild_account_buttons([
    {"account_id": "a1", "name": "主号", "ws_phase": "registered", "kb_ready": True},
    {"account_id": "a2", "name": "小号", "ws_phase": "no_cookie", "kb_ready": False},
])
app.processEvents()
img = win.grab().toImage()
img.save(r"E:\codex\xianyu-bishi-cs\_ui_accounts.png")
# 像素检查：侧边栏账号按钮存在（找绿色状态点 #34c759 像素）
import PySide6.QtGui as G
W, H = img.width(), img.height()
green = 0
for y in range(H):
    for x in range(W):
        c = G.QColor(img.pixel(x, y))
        if abs(c.red()-52) <= 20 and abs(c.green()-199) <= 20 and abs(c.blue()-89) <= 20:
            green += 1
print("green status dots px:", green)
assert green > 30
# 账号管理页渲染
page = A.AccountsPage(win._api if hasattr(win, "_api") else None)
page._accounts = [{"account_id": "a1", "name": "主号", "unb": "1001", "ws_phase": "registered",
                   "enabled": True, "auto_reply": True, "kb_ready": True, "kb_name": "手册.docx"},
                  {"account_id": "a2", "name": "小号", "unb": "1002", "ws_phase": "stopped",
                   "enabled": False, "auto_reply": False, "kb_ready": False, "kb_name": ""}]
page.resize(800, 520)
page.show()
app.processEvents()
img2 = page.grab().toImage()
img2.save(r"E:\codex\xianyu-bishi-cs\_ui_accounts_page.png")
print("saved ok")
os._exit(0)
```

运行并目测两张截图（`_ui_accounts.png` / `_ui_accounts_page.png`）：账号按钮两个、绿色状态点、管理页卡片两张、未上传警示为红色文字。

```powershell
.\.venv\Scripts\python.exe _ui_acct.py
```

Expected: 打印 `green status dots px: >30` 与 `saved ok`；截图目测布局正常。

- [ ] **Step 5: Commit**

```bash
git add xianyu_cs/desktop/app.py
git commit -m "feat: 面板侧边栏账号区与账号管理页（含知识库上传）"
```

---

### Task 14: 全量回归、冒烟验证与文档

**Files:**
- Modify: `README.md`

- [ ] **Step 1: 全量测试 + 编译检查**

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe -m py_compile run.py panel.py xianyu_cs\accounts.py xianyu_cs\runtime.py xianyu_cs\storage.py xianyu_cs\kb\doc_loader.py xianyu_cs\kb\document_kb.py xianyu_cs\channel\auth.py xianyu_cs\tools\__init__.py xianyu_cs\agent\responder.py xianyu_cs\web\dashboard.py xianyu_cs\desktop\api.py xianyu_cs\desktop\app.py
```

Expected: 全部通过

- [ ] **Step 2: 服务重启 + API 冒烟**

1. 重启 watchdog/服务（沿用现有方式：`Start-Process` 启动 `watchdog.py` 或等其自动拉起）。
2. 冒烟脚本：

```python
import requests

base = "http://127.0.0.1:8899"


def req(method, path, **kw):
    r = requests.request(method, base + path, timeout=8, **kw)
    r.raise_for_status()
    return r.json()


print("accounts:", req("GET", "/api/accounts"))
print("status keys:", sorted(req("GET", "/api/status").keys()))
accs = req("GET", "/api/accounts")
if accs:
    aid = accs[0]["account_id"]
    r = requests.post(base + f"/api/accounts/{aid}/kb",
                      files={"file": ("手册.txt", "小程序报价 500 元起".encode("utf-8"))},
                      timeout=15)
    print("upload:", r.status_code, r.json())
    print("get kb:", req("GET", f"/api/accounts/{aid}/kb"))
```

预期：`/api/accounts` 返回迁移后的账号 1（含 masked_cookie）；`/api/status` 含 `accounts` 列表。

3. 上传知识库冒烟：用 `requests` POST multipart 一个 txt 到 `/api/accounts/{id}/kb`，再 GET 预览，确认 `kb_name` 与 `preview` 正确。

- [ ] **Step 3: 面板重启 + UI 截图验证**

```powershell
Start-Process -FilePath "E:\codex\xianyu-bishi-cs\.venv\Scripts\pythonw.exe" -ArgumentList "panel.py" -WorkingDirectory "E:\codex\xianyu-bishi-cs"
```

用离屏脚本（Task 13 Step 4 的脚本）验证侧边栏账号区与账号管理页渲染正常；用户手动双击 `面板.bat` 最终确认。

- [ ] **Step 4: 更新 README**

在 README 增加"多账号"小节（英文/中文按现有风格）：

```markdown
## 多账号管理

- 面板"管理账号"可配置多个闲鱼 Cookie，账号按需启用、可多开（各自独立消息通道/订单监控/知识库）。
- 每个账号需上传知识库文档（txt/docx/pdf）后才能开启自动回复；未上传时仅手动回复。
- 账号配置保存在 `data/accounts.json`（不入库 git）；旧 `config.yaml` 的 cookie 首次启动自动迁移为账号 1。
- 依赖新增：`pip install -r requirements.txt`（python-docx、pypdf）。
```

- [ ] **Step 5: Commit**

```bash
git add README.md
git commit -m "docs: README 多账号说明"
```

---

## Self-Review 检查表

- Spec 覆盖：账号配置存储（Task 2）✓ / config 迁移（Task 2）✓ / 单进程多会话（Task 7-8）✓ / 文档解析（Task 4）✓ / 分块检索（Task 5）✓ / 严格绑定自动回复（Task 7、9）✓ / API 账号管理（Task 10-11）✓ / 数据接口过滤（Task 3、12）✓ / 存储迁移（Task 3）✓ / UI 侧边栏+管理页（Task 13）✓ / 测试计划（各 Task TDD）✓ / README（Task 14）✓
- 占位符：无 TBD/TODO；Task 12 明确指出先读现有 api.py 再按模式改写（唯一依赖现状的部分）。
- 类型一致性：`AccountSession.status()` 字段与 `list_accounts_api()` 一致；`Responder.respond(sess, cid, peer_id, text, history)` 在 Task 8/9 中签名一致；`storage` 各函数 `account_id` 参数名一致。
