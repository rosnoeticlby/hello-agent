# -*- coding: utf-8 -*-
"""一键提取闲鱼 Cookie（DPAPI 方案）入口。逻辑见 xianyu_cs.tools.extract。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from xianyu_cs.tools.extract import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
