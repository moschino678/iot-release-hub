"""Launch the Unified CiRA CORE IoT Release Hub Enterprise Web Application."""

from __future__ import annotations

import argparse
import os
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

REPO_ROOT = Path(__file__).resolve().parent
SRC_ROOT = REPO_ROOT / "src"
SITE_ROOT = REPO_ROOT / "site"

for _p in (str(REPO_ROOT), str(SRC_ROOT), str(SITE_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ.setdefault("RHUB_PLATFORM_ROOT", str(REPO_ROOT))

from portal.server import create_unified_portal_app  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Start Unified CiRA CORE Release Hub Enterprise Web Application"
    )
    parser.add_argument("--store", default=r"D:\ReleaseStore", help="Release Store path")
    parser.add_argument("--site-root", default=r"C:\release-hub", help="Site root path")
    parser.add_argument("--app-repo", default=r"D:\box-inspect-app", help="Application Git repo")
    parser.add_argument("--dataset-store", default=r"D:\DatasetStore", help="Dataset Store path")
    parser.add_argument("--model-store", default=r"D:\ModelStore", help="Model Store path")
    parser.add_argument("--port", type=int, default=8090, help="Application HTTP port")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args()

    app = create_unified_portal_app(
        store_dir=Path(args.store).resolve(),
        site_root=Path(args.site_root).resolve(),
        app_repo=Path(args.app_repo).resolve(),
        dataset_store=Path(args.dataset_store).resolve(),
        model_store=Path(args.model_store).resolve(),
    )

    url = f"http://127.0.0.1:{args.port}"
    print("=================================================================")
    print(" CiRA CORE Release Hub — Unified Enterprise Web Application")
    print(f" URL: {url}")
    print("=================================================================")
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
