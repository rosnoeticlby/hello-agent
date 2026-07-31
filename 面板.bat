@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\pythonw.exe" goto :missing
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0panel.py"
exit /b 0

:missing
echo [错误] 未找到虚拟环境 .venv，请先安装依赖后重试。
pause
exit /b 1
