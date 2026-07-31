# -*- coding: utf-8 -*-
from xianyu_cs.channel.h5_api import (
    extract_m_h5_tk_from_cookie,
    extract_token,
    make_sign,
)


def test_make_sign_deterministic():
    a = make_sign("tok123", 1700000000000, '{"a":1}')
    b = make_sign("tok123", 1700000000000, '{"a":1}')
    assert a == b
    assert len(a) == 32


def test_extract_token():
    assert extract_token("abc123_1700000000000") == "abc123"
    assert extract_token("plain") == "plain"
    assert extract_token("") is None


def test_extract_mh5tk():
    cookie = "unb=888; _m_h5_tk=token_1699999; cna=xyz"
    assert extract_m_h5_tk_from_cookie(cookie) == "token_1699999"
