from pathlib import Path
import sys


APP = Path(__file__).resolve().parent
if (APP / ".vendor").is_dir():
    sys.path.insert(0, str(APP / ".vendor"))

from src.interface import ApplicationInterface


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(ApplicationInterface(APP).run())
