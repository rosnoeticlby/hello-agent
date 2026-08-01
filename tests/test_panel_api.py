"""PanelApi 客户端测试（monkeypatch requests 层）。"""
from __future__ import annotations

import pytest

import xianyu_cs.desktop.api as api_mod
from xianyu_cs.desktop.api import PanelApi, PanelApiError


class FakeResp:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = text or "err-body"

    def json(self):
        return self._payload


@pytest.fixture
def fake_requests(monkeypatch):
    calls = []

    def make(method):
        def handler(url, **kwargs):
            calls.append((method, url, kwargs))
            return FakeResp()

        return handler

    monkeypatch.setattr(api_mod.requests, "get", make("get"))
    monkeypatch.setattr(api_mod.requests, "post", make("post"))
    monkeypatch.setattr(api_mod.requests, "put", make("put"))
    monkeypatch.setattr(api_mod.requests, "delete", make("delete"))
    return calls


def test_fetch_all_carries_account_id(fake_requests):
    api = PanelApi(base_url="http://t", token="tok")
    api.fetch_all(account_id="a1")
    assert fake_requests[0][1].endswith("/api/status")
    assert "account_id" not in (fake_requests[0][2].get("params") or {})
    for _, url, kwargs in fake_requests[1:]:
        assert kwargs["params"]["account_id"] == "a1"


def test_fetch_all_omits_account_id_when_none(fake_requests):
    api = PanelApi(base_url="http://t")
    api.fetch_all()
    for _, _, kwargs in fake_requests:
        assert "account_id" not in (kwargs.get("params") or {})


def test_update_account_uses_put(fake_requests):
    api = PanelApi(base_url="http://t")
    api.update_account("a1", name="X", enabled=False)
    method, url, kwargs = fake_requests[0]
    assert method == "put"
    assert url.endswith("/api/accounts/a1")
    assert kwargs["json"] == {"name": "X", "enabled": False}


def test_upload_kb_sends_file_field(fake_requests):
    api = PanelApi(base_url="http://t")
    api.upload_kb("a1", "kb.txt", b"hello")
    method, url, kwargs = fake_requests[0]
    assert method == "post"
    assert url.endswith("/api/accounts/a1/kb")
    assert kwargs["files"]["file"][0] == "kb.txt"


def test_non_200_raises_with_detail(monkeypatch):
    resp = FakeResp(404, {"detail": "账号不存在"})
    monkeypatch.setattr(api_mod.requests, "get", lambda url, **kw: resp)
    api = PanelApi(base_url="http://t")
    with pytest.raises(PanelApiError) as ei:
        api.get_kb("nope")
    assert "账号不存在" in str(ei.value)


def test_service_alive_ok(monkeypatch):
    def ok(url, **kwargs):
        return FakeResp()

    monkeypatch.setattr(api_mod.requests, "get", ok)
    assert api_mod.service_alive() is True


def test_service_alive_down(monkeypatch):
    def down(url, **kwargs):
        raise api_mod.requests.RequestException("connection refused")

    monkeypatch.setattr(api_mod.requests, "get", down)
    assert api_mod.service_alive() is False
