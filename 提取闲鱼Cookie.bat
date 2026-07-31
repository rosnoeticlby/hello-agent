@echo off
cd /d %~dp0
"%CD%\.venv\Scripts\python.exe" "%CD%\extract_cookie.py"
echo.
pause
