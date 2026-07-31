"""24/7 守护进程：监控主进程与心跳，异常时自动重启。

用法：
  python watchdog.py          守护模式（默认）
  python watchdog.py --once   只启动一次不守护
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).parent
HEARTBEAT_FILE = BASE / "data" / "heartbeat.txt"
WATCHDOG_LOG = BASE / "logs" / "watchdog.log"
LOCK_FILE = BASE / "data" / "watchdog.lock"
STALE_SECONDS = 180  # 心跳超过 3 分钟视为卡死


def pid_alive(pid: int) -> bool:
    """Windows 安全探测进程是否存在；os.kill(pid, 0) 在 Windows 会直接杀进程，不能用于探测。"""
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        if not ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def acquire_lock() -> bool:
    """单实例锁：已存在且 PID 存活时拒绝启动，防止重复守护进程。"""
    try:
        LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
        if LOCK_FILE.exists():
            old_pid = int(LOCK_FILE.read_text(encoding="utf-8").strip() or "0")
            if old_pid and old_pid != os.getpid():
                if pid_alive(old_pid):
                    log(f"检测到已有守护进程 PID={old_pid}，本实例退出")
                    return False
                log(f"旧守护进程 PID={old_pid} 已不存在，接管锁")
        LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
        return True
    except Exception as exc:
        log(f"单实例锁异常: {exc}")
        return True  # 锁失败不阻止，交给上层容错



def log(msg: str) -> None:
    WATCHDOG_LOG.parent.mkdir(parents=True, exist_ok=True)
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    with open(WATCHDOG_LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    try:
        print(line, flush=True)  # pythonw 下 sys.stdout=None，print 会抛异常
    except Exception:
        pass


def heartbeat_age() -> float:
    try:
        value = HEARTBEAT_FILE.read_text(encoding="utf-8").strip()
        return time.time() - int(value)
    except Exception:
        return float("inf")


def spawn() -> subprocess.Popen:
    python = sys.executable
    log(f"启动主进程: {python} run.py")
    return subprocess.Popen(
        [python, str(BASE / "run.py")],
        cwd=str(BASE),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def watch(restart_delay: int = 10) -> None:
    proc = spawn()
    while True:
        time.sleep(15)
        stale = heartbeat_age()
        if proc.poll() is not None:
            log(f"主进程退出 code={proc.returncode}，{restart_delay}s 后重启")
            time.sleep(restart_delay)
            proc = spawn()
            continue
        if stale > STALE_SECONDS:
            log(f"心跳超时 {stale:.0f}s，判定卡死，强制重启")
            try:
                proc.kill()
            except Exception:
                pass
            try:
                proc.wait(timeout=30)
            except Exception:
                pass
            time.sleep(restart_delay)
            proc = spawn()


def main() -> None:
    parser = argparse.ArgumentParser(description="咸鱼毕设智能客服守护进程")
    parser.add_argument("--once", action="store_true", help="只启动主进程，不守护")
    args = parser.parse_args()
    log(f"守护进程启动 (PID={os.getpid()})")
    if not acquire_lock():
        return
    if args.once:
        proc = spawn()
        try:
            proc.wait()
        except KeyboardInterrupt:
            proc.kill()
        return
    watch()


if __name__ == "__main__":
    main()
