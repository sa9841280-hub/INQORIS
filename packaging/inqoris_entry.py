import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

def _fail(exc):
    try:
        Path("C:/Temp/inqoris-entry-error.txt").write_text(
            traceback.format_exc(), encoding="utf-8")
    except Exception:
        pass
    raise

try:
    if len(sys.argv) >= 2 and sys.argv[1] == "serve-backend":
        from chaosmind.cli import main as cli_main
        raise SystemExit(cli_main(sys.argv[2:]))

    from chaosmind.desktop.launcher import main as desktop_main

    raise SystemExit(desktop_main())
except SystemExit:
    raise
except Exception as exc:  # noqa: BLE001
    _fail(exc)
