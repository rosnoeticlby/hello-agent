# -*- coding: utf-8 -*-
from xianyu_cs.tools import (
    cookie_join,
    load_captcha_url,
    read_cookie_from_config,
    save_captcha_url,
    write_cookie_to_config,
)


def test_cookie_join_override_and_order():
    joined = cookie_join("a=1; b=2", "b=3; c=4")
    assert joined == "a=1; b=3; c=4"


def test_cookie_join_with_empty_extra():
    assert cookie_join("a=1; b=2", "") == "a=1; b=2"


def test_write_config_keeps_comments(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "# 注释行\n"
        "account:\n"
        '  cookie: "old=1; t=2"   # 保留注释\n'
        "  poll_interval: 5\n",
        encoding="utf-8",
    )
    ok = write_cookie_to_config("new=1; unb=9", cfg)
    assert ok
    text = cfg.read_text(encoding="utf-8")
    assert "# 注释行" in text
    assert "# 保留注释" in text
    assert 'cookie: "new=1; unb=9"' in text
    assert "poll_interval: 5" in text
    assert read_cookie_from_config(cfg) == "new=1; unb=9"


def test_captcha_url_roundtrip(tmp_path, monkeypatch):
    import xianyu_cs.tools as tools
    monkeypatch.setattr(tools, "PROJECT_ROOT", tmp_path)
    save_captcha_url("https://h5api.m.goofish.com/xxx/punish?x5secdata=abc")
    assert load_captcha_url().startswith("https://h5api.m.goofish.com/")
    assert "punish" in load_captcha_url()
