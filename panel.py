"""桌面管理面板入口：python panel.py 或双击「面板.bat」。"""
import sys
import traceback


def _main() -> int:
    from xianyu_cs.desktop.app import main
    return main()


if __name__ == "__main__":
    try:
        raise SystemExit(_main())
    except Exception:
        traceback.print_exc()
        try:
            from xianyu_cs.logging_setup import LOG_DIR
            import pathlib
            log_path = pathlib.Path(LOG_DIR) / "panel_error.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text(traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        raise