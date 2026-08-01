"""FastAPI JSON API：为本地桌面面板提供数据（运行状态、会话、订单、项目、审计、手动回复）。

原网页版管理面板已迁移为桌面版（xianyu_cs/desktop + 面板.bat），
本模块仅保留 JSON 接口供桌面客户端调用。
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..accounts import AccountNotFound
from ..config import settings
from ..kb.doc_loader import UnsupportedFormat
from ..storage import list_conversations, list_orders, list_projects, recent_audit

logger = logging.getLogger(__name__)


class ReplyBody(BaseModel):
    cid: str
    text: str


class AccountBody(BaseModel):
    name: str
    cookie: str
    enabled: Optional[bool] = None


class AccountUpdateBody(BaseModel):
    name: Optional[str] = None
    cookie: Optional[str] = None
    enabled: Optional[bool] = None
    auto_reply: Optional[bool] = None


def create_app(bot) -> FastAPI:
    app = FastAPI(title="咸鱼毕设智能客服", docs_url="/docs")
    token = str(settings.get("web.token", "") or "")

    def _check(authorization: Optional[str]) -> None:
        if token and authorization != token:
            raise HTTPException(status_code=403, detail="token 错误")

    def _guard(fn):
        """把 AccountNotFound 映射为 404。"""
        try:
            return fn()
        except AccountNotFound as exc:
            raise HTTPException(status_code=404, detail="账号不存在") from exc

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
    async def conversations(limit: int = 30, account_id: Optional[str] = None,
                            authorization: Optional[str] = Header(None)):
        _check(authorization)
        return list_conversations(limit, account_id or "")

    @app.get("/api/orders")
    async def orders(limit: int = 30, account_id: Optional[str] = None,
                     authorization: Optional[str] = Header(None)):
        _check(authorization)
        return list_orders(limit, role="sold", account_id=account_id or "")

    @app.get("/api/projects")
    async def projects(limit: int = 30, account_id: Optional[str] = None,
                       authorization: Optional[str] = Header(None)):
        _check(authorization)
        return list_projects(limit, account_id or "")

    @app.get("/api/audit")
    async def audit(limit: int = 100, account_id: Optional[str] = None,
                    authorization: Optional[str] = Header(None)):
        _check(authorization)
        return recent_audit(limit, account_id or "")

    @app.post("/api/reply")
    async def reply(body: ReplyBody, authorization: Optional[str] = Header(None)):
        _check(authorization)
        ok = await bot.manual_reply(body.cid, body.text)
        if not ok:
            raise HTTPException(status_code=503, detail="WS 未连接，无法发送")
        return {"ok": True}

    @app.get("/api/accounts")
    async def list_accounts(authorization: Optional[str] = Header(None)):
        _check(authorization)
        return bot.list_accounts_api()

    @app.post("/api/accounts")
    async def create_account(body: AccountBody, authorization: Optional[str] = Header(None)):
        _check(authorization)
        return bot.add_account(body.name, body.cookie, body.enabled if body.enabled is not None else True)

    @app.put("/api/accounts/{route_id}")
    async def update_account(route_id: str, body: AccountUpdateBody, authorization: Optional[str] = Header(None)):
        _check(authorization)
        return _guard(lambda: bot.update_account_api(route_id, body))

    @app.delete("/api/accounts/{route_id}")
    async def delete_account(route_id: str, authorization: Optional[str] = Header(None)):
        _check(authorization)
        _guard(lambda: bot.delete_account(route_id))
        return {"ok": True}

    @app.post("/api/accounts/{route_id}/kb")
    async def upload_kb(route_id: str, file: UploadFile = File(...),
                        authorization: Optional[str] = Header(None)):
        _check(authorization)
        name = file.filename or ""
        if Path(name).name != name or "/" in name or "\\" in name:
            raise HTTPException(status_code=400, detail="文件名非法")
        try:
            return bot.upload_kb(route_id, file)
        except AccountNotFound as exc:
            raise HTTPException(status_code=404, detail="账号不存在") from exc
        except (UnsupportedFormat, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/accounts/{route_id}/kb")
    async def get_kb(route_id: str, authorization: Optional[str] = Header(None)):
        _check(authorization)
        return _guard(lambda: bot.get_kb(route_id))

    @app.delete("/api/accounts/{route_id}/kb")
    async def delete_kb(route_id: str, authorization: Optional[str] = Header(None)):
        _check(authorization)
        _guard(lambda: bot.delete_kb(route_id))
        return {"ok": True}

    @app.post("/api/accounts/{route_id}/restart")
    async def restart_account(route_id: str, authorization: Optional[str] = Header(None)):
        _check(authorization)
        _guard(lambda: bot.restart_account(route_id))
        return {"ok": True}

    return app