# -*- coding: utf-8 -*-
from xianyu_cs.config import DEFAULTS, Settings, _deep_merge


def test_defaults_present():
    s = Settings(DEFAULTS)
    assert s.get("account.cookie") == ""
    assert s.get("web.port") == 8899
    assert s.cookie_ready is False


def test_deep_merge():
    merged = _deep_merge(DEFAULTS, {"account": {"cookie": "abc"}, "web": {"port": 9900}})
    assert merged["account"]["cookie"] == "abc"
    assert merged["account"]["poll_interval"] == 5
    assert merged["web"]["port"] == 9900


def test_settings_get():
    s = Settings(DEFAULTS)
    assert s.get("orders.auto_confirm_shipment.dry_run") is True
    assert s.get("no.such.key", "fallback") == "fallback"
