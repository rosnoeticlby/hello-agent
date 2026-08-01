"""账号管理 API 测试。"""
from __future__ import annotations

import io

import pytest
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
