"""Launch the real Release Hub Service reading live from D:\\ReleaseStore (every 60s)."""

from __future__ import annotations

import argparse
import os
import sys
import webbrowser
from pathlib import Path

import uvicorn

REPO_ROOT = Path(__file__).resolve().parent
SRC_ROOT = REPO_ROOT / "src"

for p in (str(REPO_ROOT), str(SRC_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ["RHUB_PLATFORM_ROOT"] = str(REPO_ROOT)

from hub.service.app import create_hub_app  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Start Release Hub Dashboard Service")
    parser.add_argument("--store", default=r"D:\ReleaseStore", help="Real Release Store path")
    parser.add_argument(
        "--db", default=r"D:\ReleaseStore\hub-cache.sqlite3", help="SQLite cache path"
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host")
    parser.add_argument("--port", type=int, default=8080, help="Bind port (default 8080)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args()

    hub_app = create_hub_app(
        store_dir=Path(args.store),
        db_path=Path(args.db),
        ingest_interval_sec=60.0,
    )
    url = f"http://{args.host}:{args.port}"
    print(f"Release Hub กำลังอ่านข้อมูลจริงจาก {args.store} -> {url} (กด Ctrl+C เพื่อปิด)")
    if not args.no_browser:
        webbrowser.open(url)
    uvicorn.run(hub_app, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
