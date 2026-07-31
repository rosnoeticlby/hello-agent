# -*- coding: utf-8 -*-
from xianyu_cs import storage


def test_conversation_roundtrip(tmp_storage):
    tmp_storage.upsert_conversation("cid1", "peer1", "买家甲")
    tmp_storage.add_message("cid1", "in", "peer1", "你好")
    tmp_storage.add_message("cid1", "out", "peer1", "在的")
    msgs = tmp_storage.recent_messages("cid1")
    assert [m["direction"] for m in msgs] == ["in", "out"]
    convs = tmp_storage.list_conversations()
    assert convs[0]["cid"] == "cid1"


def test_order_roundtrip(tmp_storage):
    tmp_storage.upsert_order({
        "order_id": "1001", "order_status": 2, "order_status_text": "待发货",
        "total_amount": 300, "buyer_name": "甲", "buyer_id": "1",
        "item_id": "1", "item_title": "源码代做", "is_bargain": False,
    })
    pending = tmp_storage.pending_ship_orders()
    assert len(pending) == 1 and pending[0]["order_id"] == "1001"
    tmp_storage.mark_shipped("1001", note="auto")
    assert tmp_storage.pending_ship_orders() == []


def test_project_roundtrip(tmp_storage):
    pid = tmp_storage.add_project({"name": "p1", "peer_id": "u1", "kind": "web", "status": "generating"})
    tmp_storage.update_project(pid, status="generated", deliverable="x.zip")
    projects = tmp_storage.list_projects()
    assert projects[0]["status"] == "generated"
    assert projects[0]["deliverable"] == "x.zip"


def test_audit(tmp_storage):
    tmp_storage.audit("ship_policy", {"allowed": False})
    rows = tmp_storage.recent_audit()
    assert rows[0]["action"] == "ship_policy"
