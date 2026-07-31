# -*- coding: utf-8 -*-
import pathlib
import zipfile

import pytest


class FakeLLM:
    available = True

    async def chat_json(self, messages):
        return {
            "files": {
                "main.py": "print('hello')\n",
                "README.md": "# demo\n",
            }
        }


@pytest.mark.asyncio
async def test_generator(tmp_path, monkeypatch):
    import xianyu_cs.projects.generator as mod
    monkeypatch.setattr(mod, "create_simple_project", lambda *a, **k: {
        "name": "demo", "root_dir": str(tmp_path), "created_at": "x"
    })
    from xianyu_cs.projects.generator import ProjectGenerator
    gen = ProjectGenerator(FakeLLM())
    result = await gen.run("简单爬虫", "Python脚本", "peer1", {"complexity": "简单", "price": 250})
    assert result["project_id"] > 0
    assert set(result["files"]) == {"main.py", "README.md"}
    assert (tmp_path / "main.py").exists()
    zips = list(pathlib.Path(result["deliverable"]).parent.glob("deliverable_*.zip"))
    assert zips and zipfile.is_zipfile(zips[0])
