"""账号配置存储测试。"""
from __future__ import annotations

import pytest

from xianyu_cs.accounts import (
    AccountNotFound,
    delete_account,
    get_account,
    list_accounts,
    load_accounts,
    save_accounts,
    upsert_account,
)


@pytest.fixture
def acct_file(tmp_path, monkeypatch):
    """把 accounts.json 指向临时目录。"""
    import xianyu_cs.accounts as mod

    target = tmp_path / "accounts.json"
    monkeypatch.setattr(mod, "ACCOUNTS_FILE", target)
    monkeypatch.setattr(mod, "_cache", None)
    return target


def test_empty_defaults(acct_file):
    assert list_accounts() == []


def test_upsert_roundtrip(acct_file):
    acc = {
        "id": "10001",
        "name": "账号 A",
        "cookie": "unb=10001; _m_h5_tk=abc_123",
        "enabled": True,
        "auto_reply": False,
    }
    upsert_account(acc)
    assert get_account("10001")["name"] == "账号 A"
    acc2 = dict(acc, name="账号 A2")
    upsert_account(acc2)
    assert len(list_accounts()) == 1
    assert get_account("10001")["name"] == "账号 A2"


def test_delete(acct_file):
    upsert_account({"id": "1", "name": "x", "cookie": "unb=1"})
    delete_account("1")
    assert list_accounts() == []
    with pytest.raises(AccountNotFound):
        get_account("1")


def test_persist_reload(acct_file):
    upsert_account({"id": "9", "name": "持久", "cookie": "unb=9"})
    import xianyu_cs.accounts as mod

    mod._cache = None
    assert get_account("9")["name"] == "持久"


def test_migrate_from_config(tmp_path, monkeypatch):
    """config.yaml 有 cookie 且无 accounts.json 时迁移为账号 1。"""
    import xianyu_cs.accounts as mod

    cfg = tmp_path / "config.yaml"
    # 注意：cookie 长度必须 >= 50 才会迁移（与 ensure_migrated 阈值一致）
    cfg.write_text(
        'account:\n  cookie: "unb=777; _m_h5_tk=t_1; padding=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "ACCOUNTS_FILE", tmp_path / "accounts.json")
    monkeypatch.setattr(mod, "CONFIG_PATH", cfg)
    monkeypatch.setattr(mod, "_cache", None)
    mod.ensure_migrated()
    accs = list_accounts()
    assert len(accs) == 1
    assert accs[0]["name"] == "账号 1"
    assert "unb=777" in accs[0]["cookie"]
    assert accs[0]["enabled"] is True
    assert accs[0]["auto_reply"] is False


def test_migrate_skips_when_file_exists(acct_file):
    upsert_account({"id": "1", "name": "已有", "cookie": "unb=1"})
    import xianyu_cs.accounts as mod

    mod.ensure_migrated()
    assert len(list_accounts()) == 1


def test_corrupted_file_backed_up_and_recovers(tmp_path, monkeypatch):
    """损坏的 accounts.json 备份后降级，后续可正常写入。"""
    import xianyu_cs.accounts as mod

    target = tmp_path / "accounts.json"
    target.write_text("{broken json", encoding="utf-8")
    monkeypatch.setattr(mod, "ACCOUNTS_FILE", target)
    monkeypatch.setattr(mod, "_cache", None)
    assert list_accounts() == []
    assert (tmp_path / "accounts.json.bak").exists()
    mod.upsert_account({"id": "1", "name": "恢复", "cookie": "unb=1"})
    assert get_account("1")["name"] == "恢复"

def test_new_account_id_sanitizes_unb(acct_file):
    from xianyu_cs.accounts import new_account_id

    assert new_account_id("unb=abc123; _m_h5_tk=t") == "abc123"
    bad = new_account_id("unb=..\\..\\pwn; _m_h5_tk=t")
    assert bad != "..\\..\\pwn"
    assert "\\" not in bad and "/" not in bad and ".." not in bad


def test_new_account_id_falls_back_to_uuid(acct_file):
    from xianyu_cs.accounts import new_account_id

    aid = new_account_id("_m_h5_tk=t")
    assert aid and "-" in aid
def test_migrate_when_file_empty(tmp_path, monkeypatch):
    """accounts.json 存在但为空列表，仍需迁移 config cookie。"""
    import xianyu_cs.accounts as mod

    target = tmp_path / "accounts.json"
    target.write_text('{"accounts": []}', encoding="utf-8")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        'account:\n  cookie: "unb=888; _m_h5_tk=t_1; padding=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "ACCOUNTS_FILE", target)
    monkeypatch.setattr(mod, "CONFIG_PATH", cfg)
    monkeypatch.setattr(mod, "_cache", None)
    mod.ensure_migrated()
    accs = list_accounts()
    assert len(accs) == 1
    assert accs[0]["source"] == "config"
    assert accs[0]["enabled"] is True


def test_migrate_mark_prevents_rerun(tmp_path, monkeypatch):
    """迁移成功后写标记；用户删光账号后重启不再自动迁回。"""
    import xianyu_cs.accounts as mod

    target = tmp_path / "accounts.json"
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        'account:\n  cookie: "unb=999; _m_h5_tk=t_1; padding=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "ACCOUNTS_FILE", target)
    monkeypatch.setattr(mod, "CONFIG_PATH", cfg)
    monkeypatch.setattr(mod, "_cache", None)
    assert mod.ensure_migrated() is not None
    assert list_accounts()[0]["source"] == "config"
    # 删光账号后重新启动不再迁移
    delete_account(list_accounts()[0]["id"])
    monkeypatch.setattr(mod, "_cache", None)
    assert mod.ensure_migrated() is None
    assert list_accounts() == []
