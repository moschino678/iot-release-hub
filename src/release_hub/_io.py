"""Shared file I/O, hashing, semver, and path normalization helpers."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

SEMVER_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
VALID_CHANNELS = ("staging", "pilot", "production")


class ReleaseHubError(Exception):
    """Domain error returned by rhub operations (maps to exit code 1)."""


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted as YYYY-MM-DDTHH:MM:SSZ."""
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_compact_ts() -> str:
    """Return compact UTC timestamp formatted as YYYYMMDDTHHMMSSZ."""
    return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def normalize_slashes(raw_path: str | Path) -> str:
    """Convert backslashes to forward slashes across both Windows and Linux."""
    return str(raw_path).replace("\\", "/")


def parse_semver(version: str) -> tuple[int, int, int]:
    """Parse strict MAJOR.MINOR.PATCH version string into a 3-int tuple."""
    match = SEMVER_RE.match(version.strip())
    if not match:
        raise ReleaseHubError(
            f"Invalid semantic version '{version}': expected MAJOR.MINOR.PATCH without pre-release"
        )
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def validate_slug(value: str, label: str = "identifier") -> str:
    """Ensure name adheres to lowercase alphanumeric + hyphen slug constraint."""
    if not SLUG_RE.match(value):
        raise ReleaseHubError(
            f"Invalid {label} '{value}': must be lowercase letters, digits, or '-' (max 63 chars)"
        )
    return value


def sha256_bytes(data: bytes) -> str:
    """Compute lowercase 64-character hex SHA-256 digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Compute lowercase 64-character hex SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_bytes(target: Path, content: bytes) -> None:
    """Write bytes to a temp file in the same folder and atomically replace target."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=str(target.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def atomic_write_text(target: Path, text: str) -> None:
    """Atomically write UTF-8 text without BOM and with LF line endings."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    atomic_write_bytes(target, normalized.encode("utf-8"))


def atomic_write_json(target: Path, payload: Any) -> None:
    """Atomically write formatted JSON with UTF-8 encoding and trailing LF."""
    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    atomic_write_text(target, rendered)


def read_json(path: Path) -> Any:
    """Read UTF-8 JSON file and raise ReleaseHubError on failure."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ReleaseHubError(f"File not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ReleaseHubError(f"Invalid JSON in {path}: {exc}") from exc


def platform_root() -> Path:
    """Locate the platform repository root directory containing schemas/ and site/."""
    env_override = os.environ.get("RHUB_PLATFORM_ROOT", "").strip()
    if env_override:
        return Path(env_override).resolve()
    here = Path(__file__).resolve()
    for candidate in (here.parents[2], Path.cwd()):
        if (candidate / "schemas").is_dir() and (candidate / "site").is_dir():
            return candidate
    return here.parents[2]
