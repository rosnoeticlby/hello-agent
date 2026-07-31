# -*- coding: utf-8 -*-
import httpx

from xianyu_cs.tools.relogin import _find_user_id_in_json, collect_cookie


def test_find_user_id_in_json():
    assert _find_user_id_in_json('{"userId": 9998887776665}') == "9998887776665"
    assert _find_user_id_in_json('{"userId": "9998887776665"}') == "9998887776665"
    assert _find_user_id_in_json({"a": {"userIdStr": "9998887776665"}}) == "9998887776665"
    assert _find_user_id_in_json('{"x": 1}') is None


def test_collect_cookie():
    client = httpx.AsyncClient()
    client.cookies.set("cookie2", "abc")
    client.cookies.set("unb", "123")
    header = collect_cookie(client)
    assert "cookie2=abc" in header
    assert "unb=123" in header
