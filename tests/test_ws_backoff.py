# -*- coding: utf-8 -*-
from xianyu_cs.channel.ws_client import TOKEN_FAIL_RETRY


def test_token_fail_backoff_is_long():
    # 风控退避应达到分钟级，避免持续轰炸接口
    assert TOKEN_FAIL_RETRY >= 60
