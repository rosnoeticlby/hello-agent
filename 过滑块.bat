@echo off
chcp 65001 >nul
cd /d %~dp0
echo ==========================================
echo    闲鱼过滑块向导（解除消息风控）
echo ==========================================
echo 将打开滑块验证页与闲鱼网页版消息页。
echo 完成后请完全关闭浏览器，再运行「提取闲鱼Cookie.bat」。
echo.
"%CD%\.venv\Scripts\python.exe" "%CD%\captcha_helper.py"
echo.
pause
