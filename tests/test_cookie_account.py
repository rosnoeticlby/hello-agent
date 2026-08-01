# -*- coding: utf-8 -*-
from xianyu_cs.channel.auth import CookieManager
from xianyu_cs.tools import load_captcha_url, save_captcha_url


def test_update_persists_to_accounts(tmp_path, monkeypatch):
    import xianyu_cs.accounts as accounts_mod

    monkeypatch.setattr(accounts_mod, "ACCOUNTS_FILE", tmp_path / "accounts.json")
    accounts_mod._cache = None
    accounts_mod.upsert_account(
        {
            "id": "a1",
            "name": "A",
            "cookie": "unb=a1; _m_h5_tk=old_1",
            "enabled": True,
        }
    )
    CookieManager(account_id="a1").update("unb=a1; _m_h5_tk=new_2")
    assert "_m_h5_tk=new_2" in accounts_mod.get_account("a1")["cookie"]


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
