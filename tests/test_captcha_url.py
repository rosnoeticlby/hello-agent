# -*- coding: utf-8 -*-
from pathlib import Path

from xianyu_cs.channel.h5_api import H5Api


def test_save_captcha_url_writes_punish_url(tmp_path, monkeypatch):
    import xianyu_cs.channel.h5_api as h5
    monkeypatch.setattr(h5, "PROJECT_ROOT", tmp_path)
    api = H5Api("unb=1")
    api._save_captcha_url({
        "data": {
            "url": "https://h5api.m.goofish.com/h5/mtop.taobao.idlemessage.pc.login.token/1.0/_____tmd_____/punish?x5secdata=abc"
        }
    })
    out = tmp_path / "data" / "captcha_url.txt"
    assert out.exists()
    assert "punish" in out.read_text(encoding="utf-8")


def test_save_captcha_url_ignores_non_punish(tmp_path, monkeypatch):
    import xianyu_cs.channel.h5_api as h5
    monkeypatch.setattr(h5, "PROJECT_ROOT", tmp_path)
    api = H5Api("unb=1")
    api._save_captcha_url({"data": {"url": "https://example.com/other"}})
    out = tmp_path / "data" / "captcha_url.txt"
    assert not out.exists()
