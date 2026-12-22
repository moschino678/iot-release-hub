"""Hub runtime configuration, RBAC user roles, password hashing, and logging (stdlib only)."""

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

VALID_ROLES = ("admin", "supervisor", "auditor", "site_owner", "operator")

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "admin": frozenset({"overview", "sites", "releases", "models", "events"}),
    "supervisor": frozenset({"overview", "sites", "releases", "models", "events"}),
    "auditor": frozenset({"overview", "sites", "releases", "models", "events"}),
    "site_owner": frozenset({"overview", "sites", "events"}),
    "operator": frozenset({"overview", "sites"}),
}

ROLE_LABELS_TH: dict[str, str] = {
    "admin": "ผู้ดูแลระบบ (Admin)",
    "supervisor": "หัวหน้างาน (Supervisor)",
    "auditor": "ผู้ตรวจสอบคุณภาพ (Auditor)",
    "site_owner": "ผู้ดูแลจุดติดตั้ง (Site Owner)",
    "operator": "พนักงานหน้างาน (Operator)",
}


@dataclass
class UserAccount:
    username: str
    password_hash: str
    role: str = "admin"
    sites: list[str] = field(default_factory=list)

    def has_permission(self, perm: str) -> bool:
        return perm in ROLE_PERMISSIONS.get(self.role, frozenset())

    def can_access_site(self, site_id: str) -> bool:
        return (not self.sites) or (site_id in self.sites)

    def to_public_dict(self, auth_enabled: bool = True) -> dict[str, Any]:
        return {
            "username": self.username,
            "role": self.role,
            "label_th": ROLE_LABELS_TH.get(self.role, self.role),
            "permissions": sorted(ROLE_PERMISSIONS.get(self.role, frozenset())),
            "allowed_sites": list(self.sites),
            "auth_enabled": auth_enabled,
        }


def normalize_users(raw_users: dict[str, Any] | None) -> dict[str, UserAccount]:
    """Normalize legacy {user: hash} and RBAC {user: {password, role, sites}} maps."""
    result: dict[str, UserAccount] = {}
    for uname, entry in (raw_users or {}).items():
        if isinstance(entry, UserAccount):
            result[uname] = entry
        elif isinstance(entry, str):
            result[uname] = UserAccount(username=uname, password_hash=entry, role="admin")
        elif isinstance(entry, dict):
            role = str(entry.get("role", "admin"))
            if role not in VALID_ROLES:
                role = "operator"
            sites = [str(s).strip() for s in (entry.get("sites") or []) if str(s).strip()]
            result[uname] = UserAccount(
                username=uname,
                password_hash=str(entry.get("password", "")),
                role=role,
                sites=sites,
            )
    return result


@dataclass
class HubConfig:
    store: Path = Path(r"D:\ReleaseStore")
    db: Path = Path(r"C:\ProgramData\ReleaseHub\hub-cache.sqlite3")
    host: str = "127.0.0.1"
    port: int = 8080
    ingest_interval_sec: float = 60.0
    silent_after_days: int = 7
    log_dir: Path = Path(r"C:\ProgramData\ReleaseHub\logs")
    users: dict[str, Any] = field(default_factory=dict)

    @property
    def auth_enabled(self) -> bool:
        return bool(self.users)

    def user_accounts(self) -> dict[str, UserAccount]:
        return normalize_users(self.users)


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
    cfg.users = dict(raw.get("users") or {})
    return cfg


def save_config(cfg: HubConfig, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized_users: dict[str, Any] = {}
    for uname, acc in cfg.user_accounts().items():
        serialized_users[uname] = {
            "password": acc.password_hash,
            "role": acc.role,
            "sites": acc.sites,
        }
    payload = {
        "store": str(cfg.store),
        "db": str(cfg.db),
        "host": cfg.host,
        "port": cfg.port,
        "ingest_interval_sec": cfg.ingest_interval_sec,
        "silent_after_days": cfg.silent_after_days,
        "log_dir": str(cfg.log_dir),
        "users": serialized_users,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def setup_logging(log_dir: Path) -> logging.Logger:
    """Rotating file log (5 files x 5 MB) plus console output; falls back gracefully on EACCES."""
    logger = logging.getLogger("release_hub.hub")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            file_h = logging.handlers.RotatingFileHandler(
                log_dir / "hub.log", maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
            )
            file_h.setFormatter(fmt)
            logger.addHandler(file_h)
        except OSError:
            pass
        console_h = logging.StreamHandler()
        console_h.setFormatter(fmt)
        logger.addHandler(console_h)
    return logger
