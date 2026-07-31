@echo off
chcp 65001 >nul
cd /d %~dp0
echo ==========================================
echo    闲鱼扫码重新登录（获取全新 Cookie）
echo ==========================================
echo 请用手机闲鱼 APP 扫描弹出的二维码并确认。
echo.
"%CD%\.venv\Scripts\python.exe" "%CD%\relogin_qr.py"
echo.
pause
