"""\u5b58\u50a8\u5c42\u8d26\u53f7\u7ef4\u5ea6\u6d4b\u8bd5\u3002"""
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

    upsert_conversation("c1", "p1", "\u4e70\u5bb61", account_id="a1")
    upsert_conversation("c2", "p2", "\u4e70\u5bb62", account_id="a2")
    assert [c["cid"] for c in list_conversations(limit=50, account_id="a1")] == ["c1"]
    assert len(list_conversations(limit=50)) == 2


def test_message_account_filter(tmp_storage):
    from xianyu_cs.storage import add_message, recent_messages

    add_message("c1", "in", "p1", "\u4f60\u597d", account_id="a1")
    assert recent_messages("c1", limit=10, account_id="a1")[0]["content"] == "\u4f60\u597d"
    assert recent_messages("c1", limit=10, account_id="a2") == []


def test_migrate_empty_account_ids(tmp_storage, monkeypatch):
    """\u65e7\u6570\u636e account_id='' \u5f52\u5165\u8d26\u53f7 1\u3002"""
    import sqlite3

    from xianyu_cs import storage
    from xianyu_cs.storage import DB_PATH, upsert_conversation

    upsert_conversation("old1", "p9", "\u8001\u4e70\u5bb6")
    monkeypatch.setattr(storage, "ACCOUNT_1_ID", "mig1")
    storage.migrate_account_ids()
    with sqlite3.connect(str(DB_PATH)) as conn:
        row = conn.execute("SELECT account_id FROM conversations WHERE cid='old1'").fetchone()
    assert row[0] == "mig1"

def test_recent_messages_scoped_by_account(tmp_storage):
    from xianyu_cs.storage import add_message, recent_messages

    add_message("c1", "in", "p1", "\u65e0\u8d26\u53f7\u6d88\u606f")
    add_message("c1", "in", "p1", "\u8d26\u53f71\u6d88\u606f", account_id="a1")
    assert [m["content"] for m in recent_messages("c1", limit=10)] == ["\u65e0\u8d26\u53f7\u6d88\u606f"]
    assert [m["content"] for m in recent_messages("c1", limit=10, account_id="a1")] == ["\u8d26\u53f71\u6d88\u606f"]


def test_upsert_order_preserves_account(tmp_storage):
    from xianyu_cs.storage import list_orders, upsert_order

    upsert_order({"order_id": "o3", "account_id": "a1", "role": "sold", "buyer_id": "b1",
                  "item_title": "t1", "order_status": 1, "total_amount": 100})
    upsert_order({"order_id": "o3", "role": "sold", "buyer_id": "b1",
                  "item_title": "t1", "order_status": 2, "total_amount": 120})
    rows = list_orders(limit=50, account_id="a1")
    assert [o["order_id"] for o in rows] == ["o3"]
    assert rows[0]["account_id"] == "a1"


def test_migrate_account_ids_idempotent(tmp_storage, monkeypatch):
    import sqlite3

    from xianyu_cs import storage
    from xianyu_cs.storage import DB_PATH, upsert_conversation

    upsert_conversation("old1", "p9", "\u8001\u4e70\u5bb6")
    upsert_conversation("new1", "p8", "\u65b0\u4e70\u5bb6", account_id="a1")
    monkeypatch.setattr(storage, "ACCOUNT_1_ID", "mig1")
    storage.migrate_account_ids()
    storage.migrate_account_ids()
    with sqlite3.connect(str(DB_PATH)) as conn:
        rows = conn.execute("SELECT cid, account_id FROM conversations ORDER BY cid").fetchall()
    assert dict(rows) == {"old1": "mig1", "new1": "a1"}


def test_conversation_upsert_preserves_account(tmp_storage):
    from xianyu_cs.storage import list_conversations, upsert_conversation

    upsert_conversation("c1", "p1", "\u4e70\u5bb61", account_id="a1")
    upsert_conversation("c1", "p1", "\u4e70\u5bb61\u65b0\u540d")
    rows = list_conversations(limit=50, account_id="a1")
    assert [c["cid"] for c in rows] == ["c1"]
