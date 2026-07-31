"""FastAPI JSON API：为本地桌面面板提供数据（运行状态、会话、订单、项目、审计、手动回复）。

原网页版管理面板已迁移为桌面版（xianyu_cs/desktop + 面板.bat），
本模块仅保留 JSON 接口供桌面客户端调用。
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..config import settings
from ..storage import list_conversations, list_projects, recent_audit

logger = logging.getLogger(__name__)


class ReplyBody(BaseModel):
    cid: str
    text: str


def create_app(bot) -> FastAPI:
    app = FastAPI(title="咸鱼毕设智能客服", docs_url="/docs")
    token = str(settings.get("web.token", "") or "")

    def _check(authorization: Optional[str]) -> None:
        if token and authorization != token:
            raise HTTPException(status_code=403, detail="token 错误")

    @app.get("/")
    async def index():
        return JSONResponse(
            {
                "message": "管理面板已迁移为本地桌面版，请运行「面板.bat」（或 python panel.py）",
                "api": "JSON 接口：/api/status /api/conversations /api/orders /api/projects /api/audit /api/reply",
            }
        )

    @app.get("/api/status")
    async def status(authorization: Optional[str] = Header(None)):
        _check(authorization)
        return bot.status()

    @app.get("/api/conversations")
    async def conversations(limit: int = 30, authorization: Optional[str] = Header(None)):
        _check(authorization)
        return list_conversations(limit)

    @app.get("/api/orders")
    async def orders(limit: int = 30, authorization: Optional[str] = Header(None)):
        _check(authorization)
        import sqlite3
        from ..storage import DB_PATH
        conn = sqlite3.connect(str(DB_PATH))
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM orders ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    @app.get("/api/projects")
    async def projects(limit: int = 30, authorization: Optional[str] = Header(None)):
        _check(authorization)
        return list_projects(limit)

    @app.get("/api/audit")
    async def audit(limit: int = 100, authorization: Optional[str] = Header(None)):
        _check(authorization)
        return recent_audit(limit)

    @app.post("/api/reply")
    async def reply(body: ReplyBody, authorization: Optional[str] = Header(None)):
        _check(authorization)
        ok = await bot.manual_reply(body.cid, body.text)
        if not ok:
            raise HTTPException(status_code=503, detail="WS 未连接，无法发送")
        return {"ok": True}

    return app