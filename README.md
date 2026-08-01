# 咸鱼毕设智能客服（xianyu-bishi-cs）

专为「接毕设/课设代做」的闲鱼卖家打造的 24/7 自动化值守系统。

## 功能
- 24/7 不间断运行：WebSocket 实时消息通道 + 守护进程自动重启 + 心跳保活
- 知识库报价：内置毕设类型/难度/价格知识库，自动识别需求并报价（可改 `xianyu_cs/kb/knowledge.json`）
- 自动确认发货：订单轮询 + 策略判断 + 调用闲鱼发货接口（默认 dry-run，安全开关）
- 稳定不断联：token 自动续期、指数退避重连、无入站数据自动重连、日志滚动
- 简单项目自动开工：识别简单需求 → 在 `E:/projects/<项目名>` 自动建目录 → LLM 生成代码 → 打包交付
- 本地管理面板：苹果风极简桌面版（双击「面板.bat」），查看状态/会话/订单/项目/审计日志，支持手动回复

## 快速开始
1. 安装依赖（Python 3.12）：
   ```
   py -3.12 -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```
2. 配置：复制 `config.example.yaml` 为 `config.yaml` 并填写：
   - `account.cookie`：闲鱼登录 Cookie（登录 goofish.com 后 F12 复制），或用环境变量 `XIANYU_COOKIE`
   - `llm.api_key`：DeepSeek（或任意 OpenAI 兼容）API Key，或用环境变量 `LLM_API_KEY`
3. 启动：
   ```
   start.bat            # 后台守护运行（推荐）
   .venv\Scripts\python run.py   # 前台调试
   ```
4. 开启自动发货前，请先做真实订单演练：在 `config.yaml` 中
   将 `orders.auto_confirm_shipment.enabled` 改为 `true`，并先保持
   `dry_run: true` 观察审计日志，确认无误后再把 `dry_run` 改为 `false`。

## 管理面板
- 双击「面板.bat」（或 `python panel.py`）打开桌面版面板：苹果风无边框窗口，自绘交通灯标题栏，
  左侧导航（状态/会话/订单/项目/审计），每 8 秒自动刷新，支持手动回复。
- 服务端保留 JSON API（`http://127.0.0.1:8899/api/*`）供面板调用；原网页版 HTML 已退役。
- 若服务未启动，面板会显示「无法连接本地服务」并提供重试按钮。
## 多账号管理
- 面板“管理账号”可配置多个闲鱼 Cookie，账号按需启用、可多开（各自独立消息通道/订单监控/知识库）。
- 每个账号需上传知识库文档（txt/docx/pdf）后才能开启自动回复；未上传时仅手动回复。
- 账号配置保存在 `data/accounts.json`（不入库 git）；旧 `config.yaml` 的 cookie 首次启动自动迁移为账号 1。
- 依赖新增：`pip install -r requirements.txt`（python-docx、pypdf）。

## 开机自启
右键管理员运行 `install_task.ps1` 注册计划任务；或手动创建任务：
程序 `.venv\Scripts\pythonw.exe`，参数 `watchdog.py`，触发条件「登录时」。

## 目录结构
```
xianyu_cs/
  channel/    闲鱼消息通道（H5 API 签名、WebSocket 客户端、Cookie 管理、WS 协议编解码）
  kb/         毕设知识库（项目类型/报价/FAQ）
  agent/      对话大脑（LLM、意图识别、报价引擎、回复编排）
  orders/     订单监控与自动确认发货
  projects/   简单项目自动开工（脚手架/生成器）
  tools/      运维工具（扫码登录、CDP/DPAPI 提取 Cookie、过滑块、服务重启）
  web/        FastAPI 管理面板
run.py        主入口（服务）
watchdog.py   24/7 守护进程
extract_cookie.py / cdp_cookie.py / captcha_helper.py / relogin_qr.py
              工具入口（薄封装，逻辑在 xianyu_cs/tools/）
```


## 风控处理（消息通道被拦截时）

闲鱼对消息 WebSocket 的登录令牌接口（mtop.taobao.idlemessage.pc.login.token）存在账号级风控，
触发时表现为 FAIL_SYS_USER_VALIDATE / RGV587_ERROR::SM（滑块验证）。这是平台侧限制，与程序无关，需人工处理一次：

- 方式一（最快）：双击 过滑块.bat，完成滑块后关闭浏览器，再双击 提取闲鱼Cookie.bat；系统自动检测 Cookie 更新并重连（约 10 秒）。
- 方式二：双击 重新登录.bat，用手机闲鱼 APP 扫码，自动写入全新 Cookie 到 config.yaml 并提示重启。
- 面板 http://127.0.0.1:8899 在风控期间会显示滑块链接，可点击直接打开验证页。
- 风控期间系统自动退避重试（5 分钟/次），期间订单监控与 LLM 服务不受影响。

## 常用工具

start.bat / 查看状态.bat / 提取闲鱼Cookie.bat / 过滑块.bat / 重新登录.bat

## 安全与合规说明
- 自动发货默认关闭且 dry-run，务必实测后再开启；仅对低金额虚拟商品自动确认。
- 本项目基于闲鱼非官方接口（WebSocket/H5），账号异常波动时平台可能风控，
  建议低频轮询、避免短时间大量操作。
- 部分通道代码改编自 XianYuPilo（Apache-2.0），见 NOTICE。

## 测试
```
.venv\Scripts\python -m pytest tests -v
```
