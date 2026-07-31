# -*- coding: utf-8 -*-
from xianyu_cs.kb.loader import KnowledgeBase, validate_knowledge


def test_load(kb):
    assert len(kb.project_types) >= 5
    assert kb.complexity_levels["简单"]["multiplier"] == 1.0
    assert kb.get_template("greeting")


def test_match_project_type(kb):
    hit = kb.match_project_type("帮我做一个商城网站，带后台管理")
    assert hit is not None
    assert hit["id"] == "web_app"

    hit2 = kb.match_project_type("写个python爬虫抓取天气数据")
    assert hit2 is not None
    assert hit2["id"] == "python_script"


def test_judge_complexity(kb):
    assert kb.judge_complexity("就一个静态页面，很简单") == "简单"
    assert kb.judge_complexity("带登录注册和数据库的管理系统") == "中等"
    assert kb.judge_complexity("多模块高并发分布式系统，需要论文实验对比") == "复杂"


def test_validate():
    bad = {"project_types": [], "complexity_levels": {}, "reply_templates": {}}
    try:
        validate_knowledge(bad)
        assert False, "应当抛出断言"
    except AssertionError:
        pass
