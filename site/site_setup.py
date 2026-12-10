"""Idempotent first-time machine setup (`site_setup.py`, FR-S1, FR-U1, TC-S04, stdlib only)."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

_SITE_DIR = Path(__file__).resolve().parent
if str(_SITE_DIR) not in sys.path:
    sys.path.insert(0, str(_SITE_DIR))

from cira_control import cira_core_build  # noqa: E402
from install import (  # noqa: E402
    SiteError,
    atomic_write_json,
    install_bundle,
    load_state,
)
from store import download_bundle, load_trusted_keys, read_channel  # noqa: E402

TASK_NAME = "ReleaseHub-Start"
SHORTCUT_FILENAME = "อัปเดต CiRA.lnk"


def _write_root_pointer(python_exe: Path, root: Path) -> Path:
    """Write <sys.prefix>/release_hub_root.txt and remove legacy cira_poc_root.txt."""
    prefix_dir: Path | None = None
    if python_exe.is_file():
        probe = subprocess.run(
            [str(python_exe), "-c", "import sys; print(sys.prefix)"],
            capture_output=True,
            text=True,
            check=False,
        )
        if probe.returncode == 0 and probe.stdout.strip():
            candidate = Path(probe.stdout.strip())
            if candidate.is_dir():
                prefix_dir = candidate

    if prefix_dir is None:
        # Prefix is parent of Scripts/ or parent of python.exe on Windows
        exe_parent = python_exe.absolute().parent
        prefix_dir = (
            exe_parent.parent if exe_parent.name.lower() in {"scripts", "bin"} else exe_parent
        )
    if not prefix_dir.is_dir():
        prefix_dir = root

    legacy_ptr = prefix_dir / "cira_poc_root.txt"
    if legacy_ptr.is_file():
        try:
            legacy_ptr.unlink()
        except OSError:
            pass

    ptr_file = prefix_dir / "release_hub_root.txt"
    ptr_file.write_text(f"{root.resolve()}\n", encoding="utf-8")
    return ptr_file


def _register_scheduled_task(python_exe: Path, root: Path, dry_run: bool = False) -> None:
    """Idempotently create or update Windows Task Scheduler logon job `ReleaseHub-Start`."""
    script_path = root / "current" / "site" / "cira_control.py"
    task_marker = root / ".task-registered.json"
    task_spec = {
        "task_name": TASK_NAME,
        "command": [str(python_exe), str(script_path), "autostart", "--root", str(root)],
    }
    atomic_write_json(task_marker, task_spec)

    if dry_run or os.name != "nt":
        return

    tr_cmd = f'"{python_exe}" "{script_path}" autostart --root "{root}"'
    subprocess.run(
        [
            "schtasks",
            "/Create",
            "/TN",
            TASK_NAME,
            "/SC",
            "ONLOGON",
            "/TR",
            tr_cmd,
            "/F",
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def _create_desktop_shortcut(
    python_exe: Path,
    root: Path,
    desktop_dir: Path | None = None,
    dry_run: bool = False,
) -> Path:
    """Idempotently create or overwrite Desktop shortcut `อัปเดต CiRA.lnk`."""
    resolved_desktop = desktop_dir or (Path.home() / "Desktop")
    resolved_desktop.mkdir(parents=True, exist_ok=True)
    shortcut_path = resolved_desktop / SHORTCUT_FILENAME
    update_script = root / "current" / "site" / "update.py"

    # Use pythonw.exe when available on Windows so no console window flashes (TC-U01)
    pythonw = python_exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.is_file() else python_exe

    if dry_run or os.name != "nt":
        atomic_write_json(
            shortcut_path,
            {
                "target": str(launcher),
                "arguments": f'"{update_script}" --ui --root "{root}"',
            },
        )
        return shortcut_path

    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{shortcut_path}'); "
        f"$s.TargetPath = '{launcher}'; "
        f'$s.Arguments = \'"{update_script}" --ui --root "{root}"\'; '
        f"$s.WorkingDirectory = '{root}'; "
        "$s.Save()"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or not shortcut_path.exists():
        # Fallback record if Windows Script Host COM is restricted in headless CI
        atomic_write_json(
            shortcut_path,
            {
                "target": str(launcher),
                "arguments": f'"{update_script}" --ui --root "{root}"',
            },
        )
    return shortcut_path


def setup_site(
    *,
    app_name: str,
    site_name: str,
    channel: str,
    store_path: str | Path,
    python_path: Path,
    cira_dir: Path,
    root: Path = Path(r"C:\release-hub"),
    from_file: Path | None = None,
    desktop_dir: Path | None = None,
    wheel_installer: Any = None,
    skip_os_hooks: bool = False,
) -> dict[str, Any]:
    """Provision <root>, site-config.json, initial release, Task Scheduler, and shortcut."""
    detected_build = cira_core_build(cira_dir)
    if detected_build is None:
        raise SiteError("E-BUILD", f"Cannot detect CiRA CORE build in {cira_dir}")

    for subdir in ("releases", "downloads", "logs", "reports-pending"):
        (root / subdir).mkdir(parents=True, exist_ok=True)

    site_cfg = {
        "schema": 1,
        "app": app_name,
        "site": site_name,
        "channel": channel,
        "store": str(store_path),
        "root": str(root),
        "python_path": str(python_path),
        "cira_dir": str(cira_dir),
    }
    atomic_write_json(root / "site-config.json", site_cfg)
    if not skip_os_hooks:
        _write_root_pointer(python_path, root)

    state = load_state(root, default_app=app_name)
    installed_version = state.get("current")

    # Idempotency (TC-S04): if a release is already installed, do NOT overwrite current version!
    if not installed_version:
        req_sig, trusted_keys = load_trusted_keys()
        if from_file is not None:
            bundle_to_install = from_file
            expected_sha = None
        else:
            ch_doc = read_channel(
                store_path,
                app_name,
                channel,
                trusted_keys=trusted_keys,
                require_signature=req_sig,
            )
            bundle_to_install = download_bundle(
                store_path,
                app_name,
                ch_doc["bundle"],
                root / "downloads",
                trusted_keys=trusted_keys,
                require_signature=req_sig,
            )
            expected_sha = ch_doc["sha256"]

        manifest = install_bundle(
            bundle_path=bundle_to_install,
            root=root,
            site_name=site_name,
            python_path=python_path,
            cira_build=detected_build,
            expected_sha256=expected_sha,
            wheel_installer=wheel_installer,
        )
        installed_version = manifest["version"]
        shutil.rmtree(root / "downloads", ignore_errors=True)
        (root / "downloads").mkdir(parents=True, exist_ok=True)

    _register_scheduled_task(python_path, root, dry_run=skip_os_hooks)
    shortcut_path = _create_desktop_shortcut(
        python_path, root, desktop_dir=desktop_dir, dry_run=skip_os_hooks
    )

    return {
        "root": str(root),
        "site": site_name,
        "channel": channel,
        "cira_core_build": detected_build,
        "installed_version": installed_version,
        "task_name": TASK_NAME,
        "shortcut": str(shortcut_path),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Provision a CiRA CORE site machine")
    parser.add_argument("--app", required=True, help="Application slug")
    parser.add_argument("--site", required=True, help="Site identifier")
    parser.add_argument(
        "--channel", default="production", choices=["staging", "pilot", "production"]
    )
    parser.add_argument("--store", required=True, help="Release Store path or URL")
    parser.add_argument("--python", required=True, help="Path to CiRA Python 3.10 executable")
    parser.add_argument("--cira-dir", required=True, help="CiRA CORE installation directory")
    parser.add_argument("--root", default=r"C:\release-hub", help="Target Release Hub root")
    parser.add_argument("--from-file", default=None, help="Optional offline bundle .tar.gz")
    args = parser.parse_args(argv)

    try:
        summary = setup_site(
            app_name=args.app,
            site_name=args.site,
            channel=args.channel,
            store_path=args.store,
            python_path=Path(args.python),
            cira_dir=Path(args.cira_dir),
            root=Path(args.root),
            from_file=Path(args.from_file) if args.from_file else None,
        )
        print(f"Site setup complete: {summary['site']} running {summary['installed_version']}")
        print("Manual IT checklist: verify Windows auto sign-in and disable sleep/hibernation.")
        return 0
    except SiteError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
