# -*- coding: utf-8 -*-
"""闲鱼 Cookie 提取（CDP 方案）入口。逻辑见 xianyu_cs.tools.cdp_cookie。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from xianyu_cs.tools.cdp_cookie import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
