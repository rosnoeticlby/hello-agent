@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo [错误] 未找到虚拟环境 .venv，请先安装依赖后重试。
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0panel.py"