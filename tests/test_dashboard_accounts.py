"""账号管理 API 测试。"""
from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient

from xianyu_cs.accounts import AccountNotFound

from xianyu_cs.web.dashboard import create_app


class FakeBot:
    def __init__(self):
        self.accounts = {}

    def status(self):
        return {"accounts": list(self.accounts.values())}

    def restart_account(self, account_id):
        if account_id not in self.accounts:
            raise AccountNotFound(account_id)
        return True

    def delete_account(self, account_id):
        if account_id not in self.accounts:
            raise AccountNotFound(account_id)
        self.accounts.pop(account_id, None)

    def list_accounts_api(self):
        return [dict(a) for a in self.accounts.values()]

    def update_account_api(self, account_id, body):
        if account_id not in self.accounts:
            raise AccountNotFound(account_id)
        acc = self.accounts[account_id]
        for f in ("name", "cookie", "enabled", "auto_reply"):
            v = getattr(body, f, None)
            if v is not None:
                acc[f] = v
        return acc

    def upload_kb(self, account_id, file):
        from xianyu_cs.kb.doc_loader import UnsupportedFormat
        if account_id not in self.accounts:
            raise AccountNotFound(account_id)
        data = file.file.read()
        if not file.filename.lower().endswith((".txt", ".docx", ".pdf")):
            raise UnsupportedFormat(file.filename)
        if not data:
            raise ValueError("文件内容为空")
        acc = self.accounts[account_id]
        acc["kb_name"] = file.filename
        return {"kb_name": file.filename, "kb_text_len": len(data),
                "preview": data.decode("utf-8", "replace")[:500], "truncated": False}

    def get_kb(self, account_id):
        if account_id not in self.accounts:
            raise AccountNotFound(account_id)
        acc = self.accounts[account_id]
        return {"kb_name": acc.get("kb_name", ""), "preview": ""}

    def delete_kb(self, account_id):
        if account_id not in self.accounts:
            raise AccountNotFound(account_id)
        acc = self.accounts[account_id]
        acc["kb_name"] = ""

    def add_account(self, name, cookie, enabled=True):
        from xianyu_cs.accounts import new_account_id

        acc_id = new_account_id(cookie)
        acc = {
            "account_id": acc_id,
            "name": name,
            "unb": "",
            "enabled": enabled,
            "auto_reply": False,
            "kb_ready": False,
            "kb_name": "",
            "ws_phase": "stopped",
            "reconnect_count": 0,
            "cookie_ready": len(cookie) > 50,
            "captcha_url": "",
            "masked_cookie": (cookie[:12] + "…(长度 %d)" % len(cookie)) if cookie else "",
        }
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
    assert data["account_id"] == "1001"
    lst = c.get("/api/accounts").json()
    assert len(lst) == 1
    assert lst[0]["masked_cookie"].startswith("unb=1001")


def test_update_account(client):
    c, _ = client
    acc = c.post("/api/accounts", json={"name": "A", "cookie": "unb=1; _m_h5_tk=t"}).json()
    r = c.put(f"/api/accounts/{acc['account_id']}", json={"name": "A2", "enabled": False})
    assert r.status_code == 200
    assert r.json()["name"] == "A2"


def test_delete_account(client):
    c, _ = client
    acc = c.post("/api/accounts", json={"name": "A", "cookie": "unb=2; _m_h5_tk=t"}).json()
    assert c.delete(f"/api/accounts/{acc['account_id']}").status_code == 200
    assert c.get("/api/accounts").json() == []


def test_upload_kb(client):
    c, bot = client
    acc = c.post("/api/accounts", json={"name": "A", "cookie": "unb=3; _m_h5_tk=t"}).json()
    files = {"file": ("kb.txt", io.BytesIO("小程序报价 500 元".encode("utf-8")), "text/plain")}
    r = c.post(f"/api/accounts/{acc['account_id']}/kb", files=files)
    assert r.status_code == 200
    body = r.json()
    assert body["kb_name"] == "kb.txt"
    assert "500 元" in body["preview"]
    g = c.get(f"/api/accounts/{acc['account_id']}/kb")
    assert g.json()["kb_name"] == "kb.txt"


def test_masked_cookie_no_full_secret(client):
    c, _ = client
    acc = c.post("/api/accounts", json={"name": "A", "cookie": "unb=9; _m_h5_tk=SECRETVALUE"}).json()
    assert "SECRETVALUE" not in c.get("/api/accounts").json()[0]["masked_cookie"]


def test_account_not_found_404(client):
    c, _ = client
    assert c.put("/api/accounts/nope", json={"name": "X"}).status_code == 404
    assert c.delete("/api/accounts/nope").status_code == 404
    assert c.get("/api/accounts/nope/kb").status_code == 404
    assert c.delete("/api/accounts/nope/kb").status_code == 404
    assert c.post("/api/accounts/nope/restart").status_code == 404
    files = {"file": ("kb.txt", io.BytesIO(b"x"), "text/plain")}
    assert c.post("/api/accounts/nope/kb", files=files).status_code == 404


def test_upload_kb_rejects_traversal_filename(client):
    c, _ = client
    acc = c.post("/api/accounts", json={"name": "A", "cookie": "unb=7; _m_h5_tk=t"}).json()
    files = {"file": ("..\\..\\pwn.txt", io.BytesIO(b"pwn"), "text/plain")}
    r = c.post(f"/api/accounts/{acc['account_id']}/kb", files=files)
    assert r.status_code == 400


def test_upload_kb_rejects_bad_ext(client):
    c, _ = client
    acc = c.post("/api/accounts", json={"name": "A", "cookie": "unb=8; _m_h5_tk=t"}).json()
    files = {"file": ("kb.exe", io.BytesIO(b"x"), "application/octet-stream")}
    r = c.post(f"/api/accounts/{acc['account_id']}/kb", files=files)
    assert r.status_code == 400
    assert "detail" in r.json()


def test_upload_kb_rejects_empty(client):
    c, _ = client
    acc = c.post("/api/accounts", json={"name": "A", "cookie": "unb=10; _m_h5_tk=t"}).json()
    files = {"file": ("empty.txt", io.BytesIO(b""), "text/plain")}
    assert c.post(f"/api/accounts/{acc['account_id']}/kb", files=files).status_code == 400


def test_delete_kb_and_restart(client):
    c, _ = client
    acc = c.post("/api/accounts", json={"name": "A", "cookie": "unb=11; _m_h5_tk=t"}).json()
    aid = acc["account_id"]
    files = {"file": ("kb.txt", io.BytesIO("内容".encode("utf-8")), "text/plain")}
    assert c.post(f"/api/accounts/{aid}/kb", files=files).status_code == 200
    assert c.delete(f"/api/accounts/{aid}/kb").status_code == 200
    assert c.get(f"/api/accounts/{aid}/kb").json()["kb_name"] == ""
    assert c.post(f"/api/accounts/{aid}/restart").json() == {"ok": True}


def test_auth_403(monkeypatch):
    from xianyu_cs.config import settings

    web = settings._data.setdefault("web", {})
    monkeypatch.setitem(web, "token", "sekrit")
    c = TestClient(create_app(FakeBot()))
    assert c.get("/api/accounts").status_code == 403
    assert c.get("/api/accounts", headers={"Authorization": "bad"}).status_code == 403
    assert c.get("/api/accounts", headers={"Authorization": "sekrit"}).status_code == 200


def test_data_endpoints_pass_account_id(client, monkeypatch):
    """数据端点把 account_id 查询参数透传给存储函数。"""
    from xianyu_cs.web import dashboard as mod

    seen = {}

    def rec_conversations(limit, account_id=""):
        seen["conversations"] = (limit, account_id, None)
        return []

    def rec_orders(limit, role="sold", account_id=""):
        seen["orders"] = (limit, account_id, role)
        return []

    def rec_projects(limit, account_id=""):
        seen["projects"] = (limit, account_id, None)
        return []

    def rec_audit(limit, account_id=""):
        seen["audit"] = (limit, account_id, None)
        return []

    monkeypatch.setattr(mod, "list_conversations", rec_conversations)
    monkeypatch.setattr(mod, "list_orders", rec_orders)
    monkeypatch.setattr(mod, "list_projects", rec_projects)
    monkeypatch.setattr(mod, "recent_audit", rec_audit)

    c, _ = client

    for path, key in (
        ("/api/conversations", "conversations"),
        ("/api/orders", "orders"),
        ("/api/projects", "projects"),
        ("/api/audit", "audit"),
    ):
        seen.clear()
        assert c.get(f"{path}?account_id=a1").status_code == 200
        _limit, account_id, role = seen[key]
        assert account_id == "a1"
        if key == "orders":
            assert role == "sold"
        seen.clear()
        assert c.get(path).status_code == 200
        assert seen[key][1] == ""
