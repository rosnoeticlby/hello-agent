# -*- coding: utf-8 -*-
import json
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler

import pytest

from xianyu_cs.tools import cdp_cookie


# ---------- 基础函数 ----------

def test_host_match():
    assert cdp_cookie.host_match("h5api.m.goofish.com")
    assert cdp_cookie.host_match(".taobao.com")
    assert cdp_cookie.host_match("login.alibaba.com")
    assert not cdp_cookie.host_match("example.com")
    assert not cdp_cookie.host_match("")


def test_build_cookie_string_dedupe():
    cookies = [
        {"name": "_m_h5_tk", "domain": ".goofish.com", "path": "/", "expires": -1, "value": "old"},
        {"name": "_m_h5_tk", "domain": "h5api.m.goofish.com", "path": "/h5", "expires": -1, "value": "new"},
        {"name": "unb", "domain": ".goofish.com", "path": "/", "expires": 9999999999, "value": "9998887776665"},
        {"name": "x5sec", "domain": "h5api.m.goofish.com", "path": "/", "expires": -1, "value": "abc"},
        {"name": "irrelevant", "domain": "example.com", "path": "/", "expires": -1, "value": "x"},
    ]
    s, stats = cdp_cookie.build_cookie_string(cdp_cookie.filter_cookies(cookies))
    assert "_m_h5_tk=new" in s
    assert s.count("_m_h5_tk") == 1
    assert "unb=9998887776665" in s
    assert "x5sec=abc" in s
    assert "irrelevant" not in s
    assert stats["count"] == 3
    assert stats["x5sec"] is True
    assert stats["unb"] is True


def test_build_cookie_ignores_empty_names():
    cookies = [
        {"name": "", "domain": "h5api.m.goofish.com", "value": "x"},
        {"name": "a", "domain": "h5api.m.goofish.com", "value": "1"},
    ]
    s, stats = cdp_cookie.build_cookie_string(cookies)
    assert s == "a=1"
    assert stats["count"] == 1


# ---------- Mock CDP HTTP ----------

class _Handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/json/version"):
            self._send({"Browser": "MockBrowser/1.0", "webSocketDebuggerUrl": "ws://mock/browser"})
        elif self.path.startswith("/json/list"):
            self._send([{"type": "page", "id": "1", "webSocketDebuggerUrl": "ws://mock/page/1"}])
        else:
            self._send({"error": "not found"}, 404)

    def do_PUT(self):
        if self.path.startswith("/json/new"):
            self._send({"type": "page", "id": "2", "webSocketDebuggerUrl": "ws://mock/page/2"})
        else:
            self._send({"error": "not found"}, 404)

    def log_message(self, *args):
        pass


class _CdpServer(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.port = None
        self.httpd = None

    def run(self):
        self.httpd = socketserver.TCPServer(("127.0.0.1", 0), _Handler)
        self.port = self.httpd.server_address[1]
        self.httpd.serve_forever()

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()


@pytest.fixture()
def mock_cdp():
    srv = _CdpServer()
    srv.start()
    for _ in range(100):
        if srv.port:
            break
        time.sleep(0.02)
    yield srv.port
    srv.stop()


def test_wait_cdp_and_pick_page(mock_cdp):
    info = cdp_cookie.wait_cdp(mock_cdp, timeout=5)
    assert info["Browser"] == "MockBrowser/1.0"
    assert cdp_cookie.pick_page_ws(mock_cdp) == "ws://mock/page/1"


def test_create_target_uses_put(mock_cdp):
    target = cdp_cookie.create_target(mock_cdp, "https://www.goofish.com/message")
    assert target["webSocketDebuggerUrl"] == "ws://mock/page/2"


# ---------- Mock WebSocket ----------

class FakeWS:
    def __init__(self, replies):
        self._replies = list(replies)
        self.sent = []

    def send(self, data):
        self.sent.append(json.loads(data))

    def recv(self):
        if self._replies:
            return json.dumps(self._replies.pop(0))
        raise TimeoutError("no more replies")

    def close(self):
        pass


def test_ws_json_call_matches_id(monkeypatch):
    import websocket
    replies = [
        {"id": 0, "method": "Network.enable"},
        {"id": 1, "result": {"cookies": [{"name": "a", "domain": "h5api.m.goofish.com", "value": "1"}]}},
    ]
    monkeypatch.setattr(websocket, "create_connection", lambda *a, **k: FakeWS(replies))
    result = cdp_cookie.ws_json_call("ws://x", 1, "Network.getAllCookies")
    assert result["cookies"][0]["name"] == "a"
    cookies = cdp_cookie.fetch_all_cookies("ws://x")
    assert cookies[0]["value"] == "1"


def test_ws_json_call_ignores_events(monkeypatch):
    import websocket
    replies = [
        {"id": 0, "method": "Network.enable"},
        {"id": 0, "method": "Page.frameNavigated"},
        {"id": 7, "result": {}},
    ]
    monkeypatch.setattr(websocket, "create_connection", lambda *a, **k: FakeWS(replies))
    assert cdp_cookie.ws_json_call("ws://x", 7, "Page.navigate", {"url": "u"}) == {}


# ---------- 配置写入 ----------

def test_write_config_preserves_comments(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "# 顶部注释\n"
        "account:\n"
        '  cookie: "old=1"   # 旧值注释\n'
        "llm:\n"
        '  api_key: "sk-test"\n',
        encoding="utf-8",
    )
    import xianyu_cs.tools as tools
    monkeypatch.setattr(tools, "PROJECT_ROOT", tmp_path)

    assert cdp_cookie.write_config("new=2; unb=3") is True
    text = cfg.read_text(encoding="utf-8")
    assert "new=2; unb=3" in text
    assert "old=1" not in text
    assert "# 顶部注释" in text
    assert "# 旧值注释" in text
    assert 'api_key: "sk-test"' in text
    assert cdp_cookie.read_config_cookie() == "new=2; unb=3"
