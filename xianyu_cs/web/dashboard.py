"""FastAPI 管理面板：运行状态、会话、订单、项目、审计、手动回复。"""
from __future__ import annotations

import logging
from typing import Any, Optional

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from ..config import settings
from ..storage import list_conversations, list_projects, recent_audit

logger = logging.getLogger(__name__)

_PAGE = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>咸鱼毕设智能客服 - 管理面板</title>
<meta http-equiv="refresh" content="10">
<style>
body{font-family:system-ui,sans-serif;margin:24px;background:#f6f7f9;color:#222}
h1{font-size:20px}.card{background:#fff;border:1px solid #e3e5e8;border-radius:10px;padding:16px;margin-bottom:16px}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border-bottom:1px solid #eee;padding:6px 8px;text-align:left}
.ok{color:#1a7f37}.warn{color:#b45309}
code{background:#f0f1f3;padding:2px 6px;border-radius:4px}
</style></head><body>
<h1>咸鱼毕设智能客服 - 管理面板</h1>
<div class="card"><h2>运行状态</h2><div id="status">加载中…</div></div>
<div class="card"><h2>最近会话</h2><table id="conv"><thead><tr><th>会话</th><th>对方</th><th>最后消息</th></tr></thead><tbody></tbody></table></div>
<div class="card"><h2>订单</h2><table id="orders"><thead><tr><th>订单号</th><th>状态</th><th>金额</th><th>商品</th><th>买家</th></tr></thead><tbody></tbody></table></div>
<div class="card"><h2>项目</h2><table id="projects"><thead><tr><th>项目名</th><th>类型</th><th>难度</th><th>报价</th><th>状态</th><th>目录</th></tr></thead><tbody></tbody></table></div>
<div class="card"><h2>审计日志</h2><table id="audit"><thead><tr><th>时间</th><th>动作</th><th>详情</th></tr></thead><tbody></tbody></table></div>
<script>
async function j(u){const r=await fetch(u);return r.json()}
(async()=>{
  try{
    const s=await j('/api/status');
    let line='<code>'+s.ws_phase+'</code> 重连次数 '+s.reconnect_count
      +' · 订单同步 '+s.total_synced+' 单· 运行 '+Math.round(s.uptime_sec/60)+' 分钟 · LLM '+(s.llm_available?'<span class=ok>可用</span>':'<span class=warn>未配置</span>')
      +' · Cookie '+(s.cookie_ready?'<span class=ok>已配置</span>':'<span class=warn>未配置</span>');
    if(s.captcha_url){line+=' <br><span class=warn>⚠ 消息通道被风控，需过滑块：</span> <a href="'+s.captcha_url+'" target="_blank" rel="noopener">点击打开滑块页</a> 或运行「过滑块.bat」';
    }
    document.getElementById('status').innerHTML=line;
  }catch(e){document.getElementById('status').textContent='面板不可用';}
  const conv=await j('/api/conversations');
  document.querySelector('#conv tbody').innerHTML=conv.map(c=>'<tr><td>'+c.cid+'</td><td>'+(c.peer_name||c.peer_id||'')+'</td><td>'+c.last_message_at+'</td></tr>').join('');
  const od=await j('/api/orders');
  document.querySelector('#orders tbody').innerHTML=od.map(o=>'<tr><td>'+o.order_id+'</td><td>'+o.order_status_text+'</td><td>'+o.total_amount+'</td><td>'+(o.item_title||'').slice(0,30)+'</td><td>'+(o.buyer_name||'')+'</td></tr>').join('');
  const pj=await j('/api/projects');
  document.querySelector('#projects tbody').innerHTML=pj.map(p=>'<tr><td>'+p.name+'</td><td>'+p.kind+'</td><td>'+p.complexity+'</td><td>'+p.price+'</td><td>'+p.status+'</td><td>'+p.root_dir+'</td></tr>').join('');
  const au=await j('/api/audit');
  document.querySelector('#audit tbody').innerHTML=au.map(a=>'<tr><td>'+a.created_at+'</td><td>'+a.action+'</td><td>'+a.detail.slice(0,80)+'</td></tr>').join('');
})();
</script></body></html>"""


class ReplyBody(BaseModel):
    cid: str
    text: str


def create_app(bot) -> FastAPI:
    app = FastAPI(title="咸鱼毕设智能客服", docs_url="/docs")
    token = str(settings.get("web.token", "") or "")

    def _check(authorization: Optional[str]) -> None:
        if token and authorization != token:
            raise HTTPException(status_code=403, detail="token 错误")

    @app.get("/", response_class=HTMLResponse)
    async def index():
        return _PAGE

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
