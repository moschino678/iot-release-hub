"""Launch the real Release Hub Service reading live from Release Store (every 60s).

Supports:
  - JSON config file (`--config`, default `C:\\ProgramData\\ReleaseHub\\hub-config.json` if present)
  - Optional HTTP Basic authentication (`users` map in config, PBKDF2-SHA256 hashed)
  - Rotating file logging (`5 x 5 MB` in `log_dir`)
  - User management helper (`--add-user <name> --password <pwd> --config <path>`)
"""

from __future__ import annotations

import argparse
import getpass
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
from hub.service.config import (  # noqa: E402
    DEFAULT_CONFIG_PATH,
    VALID_ROLES,
    hash_password,
    load_config,
    save_config,
    setup_logging,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start Release Hub Dashboard Service")
    parser.add_argument(
        "--config",
        default=None,
        help=f"Path to hub-config.json (auto-loaded if {DEFAULT_CONFIG_PATH} exists)",
    )
    parser.add_argument("--store", default=None, help="Release Store path (overrides config)")
    parser.add_argument("--db", default=None, help="SQLite cache path (overrides config)")
    parser.add_argument("--host", default=None, help="Bind host (overrides config)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (overrides config)")
    parser.add_argument("--log-dir", default=None, help="Log directory (overrides config)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    parser.add_argument(
        "--init-config",
        action="store_true",
        help="Write default hub-config.json to --config path and exit",
    )
    parser.add_argument(
        "--add-user",
        default=None,
        help="Add or update a Basic Auth user in --config and exit",
    )
    parser.add_argument(
        "--password",
        default=None,
        help="Password for --add-user (prompted securely if omitted)",
    )
    parser.add_argument(
        "--role",
        default="admin",
        choices=list(VALID_ROLES),
        help="RBAC role for --add-user (admin, supervisor, auditor, site_owner, operator)",
    )
    parser.add_argument(
        "--sites",
        default="",
        help="Comma-separated allowed site IDs for site_owner/operator (empty = all sites)",
    )
    args = parser.parse_args(argv)

    cfg_path: Path | None
    if args.config:
        cfg_path = Path(args.config)
    elif DEFAULT_CONFIG_PATH.is_file():
        cfg_path = DEFAULT_CONFIG_PATH
    else:
        cfg_path = None

    cfg = load_config(cfg_path)
    if args.store:
        cfg.store = Path(args.store)
    if args.db:
        cfg.db = Path(args.db)
    elif cfg_path is None:
        cfg.db = cfg.store / "hub-cache.sqlite3"
    if args.host:
        cfg.host = args.host
    if args.port is not None:
        cfg.port = args.port
    if args.log_dir:
        cfg.log_dir = Path(args.log_dir)

    if args.init_config or args.add_user:
        target_cfg = cfg_path or DEFAULT_CONFIG_PATH
        if args.add_user:
            pwd = args.password or getpass.getpass(f"Password for {args.add_user}: ")
            sites_list = [s.strip() for s in args.sites.split(",") if s.strip()]
            cfg.users[args.add_user] = {
                "password": hash_password(pwd),
                "role": args.role,
                "sites": sites_list,
            }
        save_config(cfg, target_cfg)
        if args.add_user:
            print(f"[OK] Saved user '{args.add_user}' (role={args.role}) to {target_cfg}")
        else:
            print(f"[OK] Wrote Hub config to {target_cfg}")
        return 0

    logger = setup_logging(cfg.log_dir)
    logger.info(
        "Starting Release Hub (store=%s, db=%s, host=%s, port=%d, auth=%s)",
        cfg.store,
        cfg.db,
        cfg.host,
        cfg.port,
        "enabled" if cfg.auth_enabled else "disabled",
    )

    hub_app = create_hub_app(
        store_dir=cfg.store,
        db_path=cfg.db,
        silent_after_days=cfg.silent_after_days,
        ingest_interval_sec=cfg.ingest_interval_sec,
        auth_users=cfg.users,
        enable_admin_actions=True,
        config_path=cfg_path or DEFAULT_CONFIG_PATH,
    )
    browser_host = "127.0.0.1" if cfg.host in {"0.0.0.0", "::"} else cfg.host
    url = f"http://{browser_host}:{cfg.port}"
    print(f"Release Hub กำลังอ่านข้อมูลจริงจาก {cfg.store} -> {url} (กด Ctrl+C เพื่อปิด)")
    if not args.no_browser:
        webbrowser.open(url)
    uvicorn.run(hub_app, host=cfg.host, port=cfg.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
