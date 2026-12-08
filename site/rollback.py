"""Zero-dependency rollback to a previously installed release on site machine."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

_SITE_DIR = Path(__file__).resolve().parent
if str(_SITE_DIR) not in sys.path:
    sys.path.insert(0, str(_SITE_DIR))

from install import (  # noqa: E402
    SiteError,
    default_wheel_installer,
    load_state,
    save_state,
    switch_current_link,
    utc_now_iso,
)


def rollback_release(
    *,
    root: Path,
    python_path: Path,
    target_version: str | None = None,
    wheel_installer: Callable[[Path, Path], None] | None = None,
    manage_in_progress: bool = True,
) -> dict[str, Any]:
    """Switch <root>/current back to previous (or target_version) and reinstall its wheels."""
    state = load_state(root)
    current_ver = state.get("current")
    dest_ver = target_version or state.get("previous")

    if not dest_ver:
        raise SiteError("E-ROLLBACK", "No previous release available on this machine")

    release_dir = root / "releases" / dest_ver
    manifest_file = release_dir / "manifest.json"
    if not release_dir.is_dir() or not manifest_file.is_file():
        raise SiteError("E-ROLLBACK", f"Target release directory {release_dir} is missing")

    try:
        installer_fn = wheel_installer or default_wheel_installer
        wheels_dir = release_dir / "wheels"
        if wheels_dir.is_dir():
            installer_fn(python_path, wheels_dir)
        switch_current_link(root, release_dir)
    except SiteError as exc:
        raise SiteError("E-ROLLBACK", exc.detail) from exc
    except Exception as exc:
        raise SiteError("E-ROLLBACK", str(exc)) from exc

    state["current"] = dest_ver
    state["previous"] = current_ver if current_ver != dest_ver else None
    if manage_in_progress:
        state["in_progress"] = None
    state["history"].append({"version": dest_ver, "action": "rollback", "at": utc_now_iso()})
    save_state(root, state)
    return state
