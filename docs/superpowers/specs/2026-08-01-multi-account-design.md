# 多账号管理功能设计（2026-08-01）

## 背景与目标

当前系统为单账号架构：`config.yaml` 中一个 cookie，服务端单 WS 消息通道 + 单订单监控 + 单知识库（`xianyu_cs/kb/knowledge.json`），面板只能查看一个账号的数据。

目标：支持多账号管理——
1. 面板可配置多个 cookie，可查看多个账号（会话/订单/项目/审计按账号隔离）。
2. 每个账号对应一份知识库文档（Word / PDF / TXT，用户手动上传）。
3. 保持苹果风 UI，信息一目了然。

## 已确认的需求决策

| 决策点 | 结论 |
| --- | --- |
| 运行模式 | A：按需启用、可多开。每个账号有独立在线开关，开启的账号同时在线（独立接单/知识库/订单监控），关闭的只保存配置 |
| 知识库格式 | Word（.docx）/ PDF / TXT，用户手动上传 |
| 自动回复绑定 | C：严格绑定。账号未上传文档则强制关闭自动回复，只能手动回复；上传后才可开启 |
| 架构方案 | 方案 1：单进程多会话。一个服务进程内 N 个 AccountSession，共享 FastAPI(8899) 与 SQLite |

## 架构总览

```
run.py (Bot)
 └─ AccountSession 字典 {account_id: session}
     ├─ CookieManager（读写 accounts.json 对应条目，_m_h5_tk 刷新写回）
     ├─ H5Api（每账号独立实例）
     ├─ XianyuWsClient（每账号独立消息通道，on_message 回调携带 account_id）
     ├─ OrderMonitor（每账号独立，own_uid 取该账号 unb）
     ├─ DocumentKB（每账号解析后的文档文本）
     └─ Responder（LLM + 文档上下文，无文档时自动回复禁用）
web/dashboard.py：/api/accounts* 管理 + 数据接口 account_id 过滤
storage.py：全部业务表加 account_id 列（自动迁移，旧数据归账号 1）
desktop/app.py：侧边栏账号区 + 账号管理页
```

## 1. 账号配置存储

文件：`data/accounts.json`（被 .gitignore 的 data/ 覆盖，安全）。

```json
{
  "accounts": [
    {
      "id": "<unb 或自动生成 uuid>",
      "name": "账号 1",
      "cookie": "完整 cookie 字符串",
      "kb_file": "data/kbs/<id>/knowledge.docx",
      "kb_name": "knowledge.docx",
      "kb_loaded_at": "2026-08-01 10:00:00",
      "enabled": true,
      "auto_reply": false,
      "created_at": "2026-08-01 09:00:00"
    }
  ]
}
```

- `id`：优先用 cookie 中的 `unb`（账号唯一），cookie 变化导致 unb 变化时保持原 id 不变（首次创建时定 id）。
- 写入口：`xianyu_cs/accounts.py`（新增）：`list_accounts() / get_account(id) / upsert_account(acc) / delete_account(id) / load_accounts() / save_accounts()`，线程安全（复用 storage 的锁模式）。
- 单进程内读写安全；watchdog 重启后重新加载。

### 迁移兼容

- 启动时若 `accounts.json` 不存在且 `config.yaml` 存在 `account.cookie`：自动创建账号 1（name="账号 1"，cookie 迁移，enabled=true，auto_reply=false），写入 accounts.json。
- 环境变量 `XIANYU_COOKIE` 优先作为"账号 1"的 cookie（若未显式配置）。
- 旧 `config.yaml` 的 `account.cookie` 保留不删（回退兼容），但运行时不再写入它；cookie 刷新写回 accounts.json。
- 存储旧数据：`account_id` 为空的记录 UPDATE 归入账号 1 的 id（迁移时执行一次）。

## 2. 运行时 AccountSession

新增 `xianyu_cs/runtime.py`（或扩展 run.py 内）的 `AccountSession` 类：

- `__init__(account, on_message_cb, on_status_cb)`：按账号初始化 cm/api/ws/orders/kb/responder。
- `start() / stop()`：启停 ws 与 orders；`enabled=false` 时停止会话。
- `restart()`：配置（cookie/文档/开关）变化后只重启该会话。
- `status()`：返回 `{account_id, name, unb, ws_phase, reconnect_count, cookie_ready, kb_ready, auto_reply, enabled, captcha_url}`。
- 消息回调 `_on_message(account_id, parsed)`：现有处理逻辑整体搬入，写库时带 account_id。
- 验证码：每账号独立文件 `data/captcha_<id>.txt`（现有 `save_captcha_url` 增加 account 参数或按账号文件）。
- Bot 启动时：加载 accounts → 对 enabled 的账号创建并 start 会话；运行时监听 accounts.json 变化（沿用 _watch_cookie 模式改造为 _watch_accounts）：新增/删除/开关变化 → 动态启停；cookie/文档变化 → 仅重启对应会话。
- 无任何启用账号时：服务照常启动，面板显示"无在线账号"。

## 3. 文档知识库

新增 `xianyu_cs/kb/doc_loader.py`：

- 依赖：`python-docx`（docx）、`pypdf`（pdf）、内置（txt），加入 requirements.txt。
- `extract_text(path) -> str`：按扩展名解析；txt 依次尝试 utf-8 / gbk；docx 用 python-docx 拼接段落与表格文本；pdf 用 pypdf 逐页提取。
- 上传流程（面板 → API multipart）：
  1. 校验扩展名与大小（≤10MB）；
  2. 复制原文件到 `data/kbs/<id>/<原名>`；
  3. 解析提取文本，缓存 `data/kbs/<id>/kb.txt`，总长度上限 200KB（超出截断并记录截断标记）；
  4. 更新账号记录 `kb_file/kb_name/kb_loaded_at`；
  5. 重启该账号会话。
- 检索：`DocumentKB.search(query, top_k=6)` 按关键词/简单分块（每块 ~1500 字符，按段落切分），BM25 不引依赖，用关键词重叠打分；回复时注入 top 块（总长 ≤8K 字符）到 system prompt。
- 未上传文档：`kb_ready=false`，Responder 自动回复直接返回禁用。

## 4. 回复逻辑（文档模式）

- 账号有文档：`Responder` 使用 `DocumentKB` 上下文——报价、FAQ、闲聊全部由 LLM 依据文档回答；文档注入 system prompt 片段 + 保留现有意图框架（报价/砍价/售后/闲聊），但不再使用内置 `knowledge.json` 的结构化报价。
- 内置 `knowledge.json`：仅保留兜底话术模板（如 no_match）与 SELLER_SYSTEM_PROMPT 基础，不作为报价依据。
- 账号无文档：`auto_reply` 强制为 false（启动与每次开关切换时校验），`/api/reply` 手动回复仍可用。

## 5. API 扩展（web/dashboard.py）

| 接口 | 说明 |
| --- | --- |
| `GET /api/accounts` | 账号列表，含状态；cookie 脱敏返回（`masked_cookie`：前 12 字符 + 长度） |
| `POST /api/accounts` | 新增账号（name/cookie）；自动提取 unb 与 id；可选立即启用 |
| `PUT /api/accounts/{id}` | 更新 name/cookie/enabled/auto_reply；变更后重启会话 |
| `DELETE /api/accounts/{id}` | 删除账号（停止会话，删除知识库文件与数据？数据保留但标注 account 已删，文件删除） |
| `POST /api/accounts/{id}/kb` | multipart 上传 docx/pdf/txt，返回解析结果（字符数/截断标记） |
| `GET /api/accounts/{id}/kb` | 预览：kb_name + 文本前 500 字 |
| `DELETE /api/accounts/{id}/kb` | 删除文档，自动回复强制关闭 |
| `POST /api/accounts/{id}/restart` | 重启该账号会话 |
| `GET /api/conversations|orders|projects|audit?account_id=` | 数据接口支持账号过滤；缺省返回全部（面板总是显式传） |
| `GET /api/status` | 返回 `accounts: [session status]` 列表 + 原有字段兼容（取第一个启用账号或账号 1 的字段） |

- DELETE 账号：确认删除账号配置与知识库文件；`data/` 中会话/订单历史保留（面板不再展示该账号），避免误删业务数据。

## 6. 存储层迁移

- `conversations` / `messages` / `orders` / `projects` / `audit` 加 `account_id TEXT DEFAULT ''`（init_db 里 ALTER TABLE，try/except 兼容旧库）。
- 查询函数加 `account_id: Optional[str] = None` 参数：None=不过滤，''=旧数据，具体值=该账号。
- 迁移：首次启动时 `UPDATE ... SET account_id=<账号1 id> WHERE account_id=''`（仅当账号 1 存在）。
- 索引：`CREATE INDEX IF NOT EXISTS idx_<表>_account ON <表>(account_id)`。

## 7. 面板 UI（苹果风）

### 侧边栏账号区（新增，位于导航上方）

- 每账号一行：圆形头像（昵称首字 + 固定色板色）、昵称、在线绿点/离线灰点、知识库文档小角标（📄 或省略）。
- 点击切换"当前账号"；当前账号高亮（苹果蓝药丸，与导航一致）。
- 底部"管理账号"按钮 → 账号管理页。

### 账号管理页

- 账号卡片网格（每卡）：头像、昵称、UID、状态徽章（在线/离线/无文档/风控）、知识库文档名（未上传 → 红色"未上传"警示）、在线开关（macOS switch）、自动回复开关（无文档时置灰 + 提示）、编辑/删除按钮。
- 顶部"添加账号"按钮 → 对话框：粘贴 cookie（多行文本）、命名、可选立即启用。
- 编辑对话框：改名、改 cookie（整串替换）、上传/替换/删除文档、开关。
- 对话框保存后调 `POST /api/accounts/{id}/restart`（或由后端自动执行）。

### 数据页

- 会话/订单/项目/审计页头显示当前账号标识（头像 + 昵称），接口带 `account_id`。
- Hero 状态区显示当前账号的 ws 状态/验证码/重连数。

## 8. 测试计划

新增/更新 pytest：

- `test_accounts.py`：accounts.json 读写、增删改、并发安全、config.yaml 迁移为账号 1、XIANYU_COOKIE 优先。
- `test_doc_loader.py`：txt(utf-8/gbk)/docx/pdf 样例文件解析、截断、非法扩展名。
- `test_storage_account.py`：account_id 过滤查询、旧数据迁移归账号 1、索引创建。
- `test_responder_doc.py`：有文档→LLM 上下文注入（mock LLM）；无文档→自动回复禁用。
- `test_dashboard_accounts.py`：API 增删改查、上传 kb、脱敏、restart 调用。
- UI：离屏渲染截图 + 像素测量验证账号区/管理页布局（沿用现有验证方法）。

## 9. 风险与兼容

- 多账号同时在线 → 风控面增大：每账号独立验证码文件与重连退避；文档中注明建议量力配置。
- 旧单账号行为：迁移后账号 1 默认 enabled=true、auto_reply=false（无文档），用户上传文档后开启自动回复，行为与旧版一致。
- 进程内任一账号 WS 异常不影响其他账号（各会话独立 task/异常捕获）。
- 依赖新增 python-docx/pypdf 需在部署机执行 `pip install -r requirements.txt`。

## 10. 不做的事（YAGNI）

- 不做多进程/多端口部署。
- 不做账号内多商品/店铺管理。
- 不做文档 OCR（扫描版 PDF 不支持，只提取文本层）。
- 不做向量库/RAG 重依赖（关键词分块检索足够）。
- 不做多用户权限体系（本地单用户工具）。
