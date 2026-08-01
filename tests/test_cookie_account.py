# -*- coding: utf-8 -*-
from xianyu_cs.channel.auth import CookieManager
from xianyu_cs.tools import load_captcha_url, save_captcha_url


def _use_tmp_accounts(tmp_path, monkeypatch):
    import xianyu_cs.accounts as accounts_mod

    target = tmp_path / "accounts.json"
    monkeypatch.setattr(accounts_mod, "ACCOUNTS_FILE", target)
    monkeypatch.setattr(accounts_mod, "_cache", None)
    return accounts_mod


def test_update_persists_to_accounts(tmp_path, monkeypatch):
    accounts_mod = _use_tmp_accounts(tmp_path, monkeypatch)
    accounts_mod.upsert_account(
        {
            "id": "a1",
            "name": "A",
            "cookie": "unb=a1; _m_h5_tk=old_1",
            "enabled": True,
        }
    )
    assert CookieManager(account_id="a1").update("unb=a1; _m_h5_tk=new_2") is True
    accounts_mod._cache = None  # 强制从磁盘重读
    assert "_m_h5_tk=new_2" in accounts_mod.get_account("a1")["cookie"]


def test_update_same_or_empty_returns_false(tmp_path, monkeypatch):
    accounts_mod = _use_tmp_accounts(tmp_path, monkeypatch)
    accounts_mod.upsert_account(
        {"id": "a1", "name": "A", "cookie": "unb=a1; _m_h5_tk=old_1", "enabled": True}
    )
    cm = CookieManager(cookie="unb=a1; _m_h5_tk=old_1", account_id="a1")
    assert cm.update("unb=a1; _m_h5_tk=old_1") is False
    assert cm.update("") is False
    accounts_mod._cache = None
    assert accounts_mod.get_account("a1")["cookie"] == "unb=a1; _m_h5_tk=old_1"


def test_update_missing_account_warns_but_keeps_cookie(tmp_path, monkeypatch, caplog):
    _use_tmp_accounts(tmp_path, monkeypatch)
    cm = CookieManager(account_id="nope")
    assert cm.update("unb=z; _m_h5_tk=n") is True
    assert cm.cookie == "unb=z; _m_h5_tk=n"
    assert any("持久化失败" in r.message for r in caplog.records)


def test_unbound_manager_keeps_old_behavior():
    manager = CookieManager(cookie="unb=9; _m_h5_tk=t")
    assert manager.unb() == "9"


def test_captcha_per_account(tmp_path, monkeypatch):
    import xianyu_cs.tools as tools

    monkeypatch.setattr(tools, "PROJECT_ROOT", tmp_path)
    save_captcha_url("http://captcha/1", account_id="a1")
    save_captcha_url("http://captcha/2", account_id="a2")
    assert load_captcha_url(account_id="a1") == "http://captcha/1"
    assert load_captcha_url(account_id="a2") == "http://captcha/2"
    assert load_captcha_url() == ""


def test_h5api_captcha_scoped_by_account(tmp_path, monkeypatch):
    from xianyu_cs.channel.h5_api import H5Api

    monkeypatch.setattr("xianyu_cs.tools.PROJECT_ROOT", tmp_path)
    api = H5Api("unb=1", account_id="a1")
    api._save_captcha_url(
        {
            "data": {
                "url": "https://h5api.m.goofish.com/h5/mtop.taobao.idlemessage.pc.login.token/1.0/_____tmd_____/punish?x5secdata=abc"
            }
        }
    )
    assert (tmp_path / "data" / "captcha_a1.txt").exists()
    assert (tmp_path / "data" / "captcha_url.txt").exists() is False
