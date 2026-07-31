# 注册开机自启计划任务（右键管理员运行）
$taskName = "XianyuBishiCS"
$py = "E:\codex\xianyu-bishi-cs\.venv\Scripts\pythonw.exe"
$script = "E:\codex\xianyu-bishi-cs\watchdog.py"
$action = New-ScheduledTaskAction -Execute $py -Argument "`"$script`""
$trigger = New-ScheduledTaskTrigger -AtStartup
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -RunLevel Highest -Force
Write-Host "已注册开机自启任务: $taskName"
