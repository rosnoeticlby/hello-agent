# -*- coding: utf-8 -*-
import asyncio

from run import Bot


class FakeCM:
    def __init__(self):
        self.cookie = "a=1"
        self.calls = 0

    def update(self, new_cookie):
        self.cookie = new_cookie
        self.calls += 1
        return True


class FakeWS:
    def __init__(self):
        self.stopped = False
        self.started = False

    async def stop(self):
        self.stopped = True

    def start(self):
        self.started = True


def test_cookie_hot_reload(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text('account:\n  cookie: "a=1"\n', encoding="utf-8")

    import xianyu_cs.tools as tools
    monkeypatch.setattr(tools, "PROJECT_ROOT", tmp_path)

    bot = object.__new__(Bot)
    bot.cm = FakeCM()
    bot.ws = FakeWS()

    async def scenario():
        task = asyncio.create_task(bot._watch_cookie(poll_interval=0.05))
        await asyncio.sleep(0.15)
        cfg.write_text('account:\n  cookie: "b=2"\n', encoding="utf-8")
        await asyncio.sleep(0.3)
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass

    asyncio.run(scenario())
    assert bot.cm.cookie == "b=2"
    assert bot.ws.stopped is True
    assert bot.ws.started is True
