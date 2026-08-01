# -*- coding: utf-8 -*-
"""_watch_accounts 用例：增删改/开关热更新。"""
import asyncio

from run import Bot

ACC1 = {"id": "acc1", "name": "A", "enabled": True, "cookie": "c1", "kb_text": ""}
ACC2 = {"id": "acc2", "name": "B", "enabled": True, "cookie": "c2", "kb_text": ""}


def test_watch_accounts_dynamic(monkeypatch):
    accounts = []
    created = []

    class FakeSession:
        def __init__(self, account, on_message=None, on_status=None):
            self.account_id = account["id"]
            self.started = 0
            self.stopped = 0
            self.updated = 0
            created.append(self)

        def start(self):
            self.started += 1

        async def stop(self):
            self.stopped += 1

        def update_account(self, account):
            self.updated += 1
            return True

    monkeypatch.setattr(
        "xianyu_cs.accounts.list_accounts", lambda: [dict(a) for a in accounts]
    )
    monkeypatch.setattr("xianyu_cs.runtime.AccountSession", FakeSession)
    real_sleep = asyncio.sleep

    async def instant_sleep(*args, **kwargs):
        await real_sleep(0)

    monkeypatch.setattr(asyncio, "sleep", instant_sleep)

    bot = object.__new__(Bot)
    bot.sessions = {}

    async def scenario():
        task = asyncio.create_task(bot._watch_accounts(poll_interval=0))
        # 先让任务完成初始快照（last={}）
        await real_sleep(0.01)
        assert bot.sessions == {}

        # 第 1 轮：新增 1 个 enabled 账号
        accounts.append(dict(ACC1))
        await real_sleep(0.01)
        assert set(bot.sessions) == {"acc1"}
        s1 = bot.sessions["acc1"]
        assert s1.started == 1

        # 第 2 轮：该账号被禁用
        accounts[:] = [dict(ACC1, enabled=False)]
        await real_sleep(0.01)
        assert "acc1" not in bot.sessions
        assert s1.stopped == 1

        # 第 3 轮：再新增 1 个 enabled 账号
        accounts.append(dict(ACC2))
        await real_sleep(0.01)
        assert set(bot.sessions) == {"acc2"}
        s2 = bot.sessions["acc2"]
        assert s2.started == 1

        # 第 4 轮：cookie/知识库变化 -> 重启会话
        accounts[:] = [dict(ACC1, enabled=False), dict(ACC2, name="B2", cookie="c2-new")]
        await real_sleep(0.01)
        assert s2.updated == 1
        assert s2.stopped == 1
        assert s2.started == 2

        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass

    asyncio.run(scenario())
    assert len(created) == 2
