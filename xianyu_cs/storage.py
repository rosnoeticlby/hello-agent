"""SQLite 存储：会话、消息、订单、项目、审计日志。线程安全（连接 per-call）。"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

from .config import PROJECT_ROOT

DB_PATH = PROJECT_ROOT / "data" / "xianyu_cs.db"
ACCOUNT_1_ID = ""
_lock = threading.Lock()
_initialized = False


def _conn() -> sqlite3.Connection:
    global _initialized
    if not _initialized:
        init_db()
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def init_db() -> None:
    global _initialized
    if _initialized:
        return
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                cid TEXT PRIMARY KEY,
                peer_id TEXT,
                peer_name TEXT,
                last_message_at TEXT,
                created_at TEXT,
                account_id TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cid TEXT,
                direction TEXT,
                peer_id TEXT,
                content TEXT,
                msg_type TEXT DEFAULT 'text',
                created_at TEXT,
                account_id TEXT DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_messages_cid ON messages(cid, id);
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                order_status INTEGER,
                order_status_text TEXT,
                total_amount REAL,
                buyer_name TEXT,
                buyer_id TEXT,
                item_id TEXT,
                item_title TEXT,
                is_bargain INTEGER DEFAULT 0,
                shipped INTEGER DEFAULT 0,
                shipped_at TEXT,
                ship_note TEXT,
                created_at TEXT,
                updated_at TEXT,
                role TEXT DEFAULT 'sold',
                account_id TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                peer_id TEXT,
                kind TEXT,
                complexity TEXT,
                price REAL,
                status TEXT,
                root_dir TEXT,
                deliverable TEXT,
                created_at TEXT,
                updated_at TEXT,
                role TEXT DEFAULT 'sold',
                account_id TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT,
                detail TEXT,
                created_at TEXT,
                account_id TEXT DEFAULT ''
            );
            """
        )
        try:
            conn.execute("ALTER TABLE orders ADD COLUMN role TEXT DEFAULT 'sold'")
        except sqlite3.OperationalError:
            pass  # 旧库已存在该列
        for table in ("conversations", "messages", "orders", "projects", "audit"):
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN account_id TEXT DEFAULT ''")
            except sqlite3.OperationalError:
                pass
            try:
                conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{table}_account ON {table}(account_id)")
            except sqlite3.OperationalError:
                pass
    finally:
        conn.close()
    _initialized = True


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def upsert_conversation(cid: str, peer_id: str, peer_name: str = "", account_id: str = "") -> None:
    with _lock, _conn() as conn:
        conn.execute(
            """INSERT INTO conversations(cid, peer_id, peer_name, last_message_at, created_at, account_id)
               VALUES(?,?,?,?,?,?)
               ON CONFLICT(cid) DO UPDATE SET peer_id=excluded.peer_id,
                 peer_name=COALESCE(NULLIF(excluded.peer_name,''), conversations.peer_name),
                 last_message_at=excluded.last_message_at""",
            (cid, peer_id, peer_name, _now(), _now(), account_id),
        )


def add_message(cid: str, direction: str, peer_id: str, content: str, msg_type: str = "text", account_id: str = "") -> None:
    with _lock, _conn() as conn:
        conn.execute(
            "INSERT INTO messages(cid, direction, peer_id, content, msg_type, created_at, account_id) VALUES(?,?,?,?,?,?,?)",
            (cid, direction, peer_id, content, msg_type, _now(), account_id),
        )
        conn.execute(
            "UPDATE conversations SET last_message_at=? WHERE cid=?",
            (_now(), cid),
        )


def recent_messages(cid: str, limit: int = 20, account_id: str = "") -> List[Dict[str, Any]]:
    with _lock, _conn() as conn:
        rows = conn.execute(
            "SELECT direction, peer_id, content, created_at FROM messages WHERE cid=? AND account_id=? ORDER BY id DESC LIMIT ?",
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


def upsert_order(order: Dict[str, Any]) -> Dict[str, Any]:
    """写入或更新订单；返回 {"inserted": 是否新订单, "order_id": 订单号}。"""
    order_id = str(order.get("order_id") or "")
    if not order_id:
        return {"inserted": False, "order_id": ""}
    values = {
        "order_id": order_id,
        "order_status": order.get("order_status", 1),
        "order_status_text": order.get("order_status_text", ""),
        "total_amount": order.get("total_amount", 0),
        "buyer_name": order.get("buyer_name", ""),
        "buyer_id": order.get("buyer_id", ""),
        "item_id": order.get("item_id", ""),
        "item_title": order.get("item_title", ""),
        "is_bargain": 1 if order.get("is_bargain") else 0,
        "shipped": 1 if order.get("shipped") else 0,
        "shipped_at": order.get("shipped_at"),
        "ship_note": order.get("ship_note", ""),
        "role": str(order.get("role") or "sold"),
        "account_id": order.get("account_id", ""),
        "created_at": _now(),
        "updated_at": _now(),
    }
    with _lock, _conn() as conn:
        cur = conn.execute(
            """INSERT OR IGNORE INTO orders(order_id, order_status, order_status_text, total_amount,
                  buyer_name, buyer_id, item_id, item_title, is_bargain, shipped, shipped_at,
                  ship_note, role, account_id, created_at, updated_at)
               VALUES(:order_id, :order_status, :order_status_text, :total_amount,
                  :buyer_name, :buyer_id, :item_id, :item_title, :is_bargain, :shipped, :shipped_at,
                  :ship_note, :role, :account_id, :created_at, :updated_at)""",
            values,
        )
        inserted = cur.rowcount == 1
        conn.execute(
            """UPDATE orders SET
                  order_status = :order_status,
                  order_status_text = :order_status_text,
                  total_amount = :total_amount,
                  buyer_name = :buyer_name,
                  buyer_id = :buyer_id,
                  item_id = :item_id,
                  item_title = COALESCE(NULLIF(:item_title, ''), orders.item_title),
                  is_bargain = :is_bargain,
                  shipped = :shipped,
                  shipped_at = :shipped_at,
                  ship_note = :ship_note,
                  role = :role,
                  account_id = COALESCE(NULLIF(:account_id, ''), orders.account_id),
                  updated_at = :updated_at
               WHERE order_id = :order_id""",
            values,
        )
    return {"inserted": inserted, "order_id": order_id}


def pending_ship_orders(account_id: str = "") -> List[Dict[str, Any]]:
    """????status=2????????????"""
    with _lock, _conn() as conn:
        if account_id:
            rows = conn.execute(
                "SELECT * FROM orders WHERE order_status=2 AND shipped=0 AND role='sold' AND account_id=? ORDER BY created_at ASC",
                (account_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM orders WHERE order_status=2 AND shipped=0 AND role='sold' ORDER BY created_at ASC"
            ).fetchall()
    return [dict(r) for r in rows]


def list_orders(limit: int = 50, role: str = "sold", account_id: str = "") -> List[Dict[str, Any]]:
    """????????????????"""
    with _lock, _conn() as conn:
        if account_id:
            rows = conn.execute(
                "SELECT * FROM orders WHERE role=? AND account_id=? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (role, account_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM orders WHERE role=? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (role, limit),
            ).fetchall()
    return [dict(r) for r in rows]


def count_orders(role: str = "sold", account_id: str = "") -> int:
    """???????????????"""
    with _lock, _conn() as conn:
        if account_id:
            row = conn.execute(
                "SELECT COUNT(*) FROM orders WHERE role=? AND account_id=?", (role, account_id)
            ).fetchone()
        else:
            row = conn.execute("SELECT COUNT(*) FROM orders WHERE role=?", (role,)).fetchone()
    return int(row[0]) if row else 0


def mark_shipped(order_id: str, note: str = "") -> None:
    with _lock, _conn() as conn:
        conn.execute(
            "UPDATE orders SET shipped=1, shipped_at=?, ship_note=? WHERE order_id=?",
            (_now(), note, order_id),
        )


def get_order(order_id: str) -> Optional[Dict[str, Any]]:
    with _lock, _conn() as conn:
        row = conn.execute("SELECT * FROM orders WHERE order_id=?", (order_id,)).fetchall()
    return dict(row) if row else None


def add_project(project: Dict[str, Any]) -> int:
    with _lock, _conn() as conn:
        cur = conn.execute(
            """INSERT INTO projects(name, peer_id, kind, complexity, price, status, root_dir,
                  deliverable, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                project.get("name", ""),
                project.get("peer_id", ""),
                project.get("kind", ""),
                project.get("complexity", ""),
                project.get("price", 0),
                project.get("status", "created"),
                project.get("root_dir", ""),
                project.get("deliverable", ""),
                _now(),
                _now(),
            ),
        )
        return int(cur.lastrowid)


def update_project(project_id: int, **fields: Any) -> None:
    allowed = {"status", "root_dir", "deliverable", "complexity", "price", "name"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return
    cols = ", ".join(f"{k}=?" for k in updates)
    values = list(updates.values())
    with _lock, _conn() as conn:
        conn.execute(f"UPDATE projects SET {cols}, updated_at=? WHERE id=?", (*values, _now(), project_id))


def list_projects(limit: int = 50, account_id: str = "") -> List[Dict[str, Any]]:
    with _lock, _conn() as conn:
        if account_id:
            rows = conn.execute(
                "SELECT * FROM projects WHERE account_id=? ORDER BY id DESC LIMIT ?", (account_id, limit)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM projects ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def audit(action: str, detail: Any, account_id: str = "") -> None:
    try:
        with _lock, _conn() as conn:
            conn.execute(
                "INSERT INTO audit(action, detail, created_at, account_id) VALUES(?,?,?,?)",
                (action, json.dumps(detail, ensure_ascii=False, default=str), _now(), account_id),
            )
    except Exception:
        pass


def recent_audit(limit: int = 100, account_id: str = "") -> List[Dict[str, Any]]:
    with _lock, _conn() as conn:
        if account_id:
            rows = conn.execute(
                "SELECT * FROM audit WHERE account_id=? ORDER BY id DESC LIMIT ?", (account_id, limit)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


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
