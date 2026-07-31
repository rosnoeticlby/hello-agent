@echo off
cd /d %~dp0
echo 正在启动咸鱼毕设智能客服守护进程...
start "" /b "%CD%\.venv\Scripts\pythonw.exe" "%CD%\watchdog.py"
echo 已启动（后台运行）。
echo 日志: logs\watchdog.log / logs\xianyu.log
echo 管理面板: http://127.0.0.1:8899
pause
