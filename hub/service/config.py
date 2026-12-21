"""Hub runtime configuration, password hashing, and logging setup (stdlib only)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import logging.handlers
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = Path(r"C:\ProgramData\ReleaseHub\hub-config.json")
PBKDF2_ITERATIONS = 200_000


@dataclass
class HubConfig:
    store: Path = Path(r"D:\ReleaseStore")
    db: Path = Path(r"C:\ProgramData\ReleaseHub\hub-cache.sqlite3")
    host: str = "127.0.0.1"
    port: int = 8080
    ingest_interval_sec: float = 60.0
    silent_after_days: int = 7
    log_dir: Path = Path(r"C:\ProgramData\ReleaseHub\logs")
    users: dict[str, str] = field(default_factory=dict)

    @property
    def auth_enabled(self) -> bool:
        return bool(self.users)


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    """Return `pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>`."""
    if not password:
        raise ValueError("password must not be empty")
    salt_bytes = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, PBKDF2_ITERATIONS)
    return "pbkdf2_sha256${}${}${}".format(
        PBKDF2_ITERATIONS,
        base64.b64encode(salt_bytes).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        algo, iters_raw, salt_b64, hash_b64 = encoded.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        salt_bytes = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt_bytes, int(iters_raw)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def load_config(path: Path | None) -> HubConfig:
    """Load JSON config file; missing file returns defaults (no authentication)."""
    cfg = HubConfig()
    if path is None or not path.is_file():
        return cfg
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8-sig"))
    if "store" in raw:
        cfg.store = Path(raw["store"])
    if "db" in raw:
        cfg.db = Path(raw["db"])
    cfg.host = str(raw.get("host", cfg.host))
    cfg.port = int(raw.get("port", cfg.port))
    cfg.ingest_interval_sec = float(raw.get("ingest_interval_sec", cfg.ingest_interval_sec))
    cfg.silent_after_days = int(raw.get("silent_after_days", cfg.silent_after_days))
    if "log_dir" in raw:
        cfg.log_dir = Path(raw["log_dir"])
    cfg.users = {str(k): str(v) for k, v in (raw.get("users") or {}).items()}
    return cfg


def save_config(cfg: HubConfig, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "store": str(cfg.store),
        "db": str(cfg.db),
        "host": cfg.host,
        "port": cfg.port,
        "ingest_interval_sec": cfg.ingest_interval_sec,
        "silent_after_days": cfg.silent_after_days,
        "log_dir": str(cfg.log_dir),
        "users": cfg.users,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def setup_logging(log_dir: Path) -> logging.Logger:
    """Rotating file log (5 files x 5 MB) plus console output."""
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("release_hub.hub")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        file_h = logging.handlers.RotatingFileHandler(
            log_dir / "hub.log", maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
        )
        file_h.setFormatter(fmt)
        console_h = logging.StreamHandler()
        console_h.setFormatter(fmt)
        logger.addHandler(file_h)
        logger.addHandler(console_h)
    return logger
