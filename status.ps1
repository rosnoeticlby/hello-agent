# 咸鱼毕设智能客服 - 运行状态查看
$ErrorActionPreference = "SilentlyContinue"
$base = "E:\codex\xianyu-bishi-cs"
Write-Host ""
Write-Host "===== 咸鱼毕设智能客服 - 运行状态 =====" -ForegroundColor Cyan

# 1. 管理面板
try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:8899/api/status" -TimeoutSec 5 -UseBasicParsing
    $d = $r.Content | ConvertFrom-Json
    $cookie = if ($d.cookie_ready) { "已配置" } else { "未配置" }
    $llm = if ($d.llm_available) { "可用" } else { "未配置" }
    Write-Host "[1] 管理面板: 运行中 -> http://127.0.0.1:8899" -ForegroundColor Green
    Write-Host ("    已运行 {0} 分钟 | Cookie: {1} | LLM: {2}" -f [math]::Round($d.uptime_sec / 60), $cookie, $llm)
} catch {
    Write-Host "[1] 管理面板: 未运行（可能还没启动或已停止）" -ForegroundColor Red
}

# 2. 进程
$procs = Get-CimInstance Win32_Process -Filter "Name like '%python%'" | Where-Object { $_.CommandLine -match 'watchdog\.py|run\.py' }
$watchdog = $procs | Where-Object { $_.CommandLine -match 'watchdog\.py' }
$bot = $procs | Where-Object { $_.CommandLine -match 'run\.py' }
if ($watchdog -and $bot) {
    Write-Host "[2] 守护进程 + 客服服务: 都在运行" -ForegroundColor Green
} elseif ($watchdog) {
    Write-Host "[2] 守护进程在，但客服服务没起来" -ForegroundColor Yellow
} else {
    Write-Host "[2] 服务没有运行 -> 请双击 start.bat 启动" -ForegroundColor Red
}

# 3. 心跳
$hb = Join-Path $base "data\heartbeat.txt"
if (Test-Path $hb) {
    try {
        $ts = [int64](Get-Content $hb -Raw).Trim()
        $age = [int]((Get-Date) - ([DateTimeOffset]::FromUnixTimeSeconds($ts)).LocalDateTime).TotalSeconds
        if ($age -lt 60) {
            Write-Host ("[3] 心跳: 正常（{0} 秒前刚更新）" -f $age) -ForegroundColor Green
        } else {
            Write-Host ("[3] 心跳: 异常（已 {0} 秒没更新）" -f $age) -ForegroundColor Red
        }
    } catch {
        Write-Host "[3] 心跳: 数据异常" -ForegroundColor Red
    }
} else {
    Write-Host "[3] 心跳: 无记录" -ForegroundColor Red
}

# 4. 最近日志
Write-Host ""
Write-Host "----- 最近日志 -----" -ForegroundColor Cyan
$wl = Join-Path $base "logs\watchdog.log"
if (Test-Path $wl) {
    Get-Content $wl -Tail 5 -Encoding UTF8 | ForEach-Object { Write-Host $_ }
}
Write-Host ""
Write-Host ("日志文件: {0}\logs\watchdog.log / xianyu.log" -f $base)
Write-Host ""
