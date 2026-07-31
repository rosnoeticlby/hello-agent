# -*- coding: utf-8 -*-
from xianyu_cs.projects.scaffolder import create_simple_project, sanitize_name


def test_sanitize():
    assert sanitize_name('做一个"商城"网站: 带后台') == "做一个_商城_网站_带后台"
    assert sanitize_name("   ") == "project"


def test_create_project(tmp_path, monkeypatch):
    import xianyu_cs.projects.scaffolder as mod
    monkeypatch.setattr(mod, "project_root", lambda: tmp_path)
    info = create_simple_project("超市管理系统", "Web网站/管理系统", "peer123", "做一个超市管理系统")
    dirs = list(tmp_path.glob(f"*_{info['name']}"))
    assert dirs, "未找到项目目录"
    root = dirs[0]
    assert (root / "SPEC.md").exists()
    spec = (root / "SPEC.md").read_text(encoding="utf-8")
    assert "超市管理系统" in spec
    assert "peer123" in spec
