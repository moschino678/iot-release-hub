"""Atomic heartbeat writer for CiRA CORE Python+ flows (stdlib only)."""

from __future__ import annotations

import datetime as _dt
import importlib.metadata as _metadata
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

_STARTED_AT = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
_LOCK = threading.Lock()
_STOP_EVENT: threading.Event | None = None
_WORKER: threading.Thread | None = None


def _utc_now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_root(root: str | Path | None = None) -> Path:
    """Locate <root> from explicit argument, RELEASE_HUB_ROOT env, or sys.prefix pointer."""
    if root is not None:
        return Path(root)
    env_val = os.environ.get("RELEASE_HUB_ROOT", "").strip()
    if env_val:
        return Path(env_val)
    pointer = Path(sys.prefix) / "release_hub_root.txt"
    if pointer.is_file():
        target = pointer.read_text(encoding="utf-8").strip()
        if target:
            return Path(target)
    raise FileNotFoundError(
        f"Cannot locate Release Hub root: set RELEASE_HUB_ROOT or create {pointer}"
    )


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=str(target.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(serialized)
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


def _read_release_identity(base_root: Path) -> tuple[str, str]:
    manifest_file = base_root / "current" / "manifest.json"
    if manifest_file.is_file():
        data = json.loads(manifest_file.read_text(encoding="utf-8"))
        return str(data["app"]), str(data["version"])

    state_file = base_root / "state.json"
    if state_file.is_file():
        data = json.loads(state_file.read_text(encoding="utf-8"))
        current_ver = data.get("current")
        if current_ver:
            return str(data["app"]), str(current_ver)

    raise FileNotFoundError(f"No manifest.json or state.json found under {base_root}")


def write(
    *,
    package_version: str | None = None,
    app_name: str | None = None,
    root: str | Path | None = None,
) -> dict[str, Any]:
    """Write <root>/heartbeat.json atomically and return the payload written."""
    base_root = resolve_root(root)
    detected_app, release_ver = _read_release_identity(base_root)
    final_app = app_name or detected_app

    if package_version is None:
        try:
            package_version = _metadata.version(final_app)
        except _metadata.PackageNotFoundError:
            package_version = release_ver

    payload: dict[str, Any] = {
        "schema": 1,
        "app": final_app,
        "release": release_ver,
        "package": package_version,
        "restart_required": release_ver != package_version,
        "started_at": _STARTED_AT,
        "updated_at": _utc_now_iso(),
        "pid": os.getpid(),
    }
    _atomic_write_json(base_root / "heartbeat.json", payload)
    return payload


def start_periodic(
    *,
    package_version: str | None = None,
    app_name: str | None = None,
    root: str | Path | None = None,
    interval_sec: float = 60.0,
) -> None:
    """Write heartbeat immediately and start a daemon thread updating every interval_sec."""
    global _STOP_EVENT, _WORKER
    write(package_version=package_version, app_name=app_name, root=root)
    with _LOCK:
        if _WORKER is not None and _WORKER.is_alive():
            return
        stop_evt = threading.Event()
        _STOP_EVENT = stop_evt

        def _loop() -> None:
            while not stop_evt.wait(interval_sec):
                try:
                    write(
                        package_version=package_version,
                        app_name=app_name,
                        root=root,
                    )
                except Exception:
                    pass

        worker = threading.Thread(
            target=_loop,
            name="release-hub-heartbeat",
            daemon=True,
        )
        _WORKER = worker
        worker.start()


def stop_periodic(timeout: float = 2.0) -> None:
    """Stop the periodic heartbeat background thread if active."""
    global _STOP_EVENT, _WORKER
    with _LOCK:
        stop_evt = _STOP_EVENT
        worker = _WORKER
        _STOP_EVENT = None
        _WORKER = None
    if stop_evt is not None:
        stop_evt.set()
    if worker is not None and worker.is_alive():
        worker.join(timeout=timeout)
