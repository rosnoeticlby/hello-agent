# -*- coding: utf-8 -*-
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest


@pytest.fixture()
def kb():
    from xianyu_cs.kb.loader import KnowledgeBase
    return KnowledgeBase.load()


@pytest.fixture()
def tmp_storage(tmp_path, monkeypatch):
    """把存储层切到临时 SQLite。"""
    import xianyu_cs.storage as storage
    default_db = storage.DB_PATH
    storage.DB_PATH = tmp_path / "test.db"
    storage._initialized = False
    storage.init_db()
    yield storage
    storage.DB_PATH = default_db
