# -*- coding: utf-8 -*-
"""闲鱼扫码重新登录工具（双击 重新登录.bat 或 python relogin_qr.py）。"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from xianyu_cs.tools.relogin import run  # noqa: E402

if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
