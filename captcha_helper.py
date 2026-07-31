# -*- coding: utf-8 -*-
"""过滑块向导入口。逻辑见 xianyu_cs.tools.captcha。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from xianyu_cs.tools.captcha import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
