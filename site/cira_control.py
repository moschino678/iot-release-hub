"""CiRA CORE and roscore process control + heartbeat health check (stdlib only)."""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

_SITE_DIR = Path(__file__).resolve().parent
if str(_SITE_DIR) not in sys.path:
    sys.path.insert(0, str(_SITE_DIR))

from install import SiteError  # noqa: E402

BUILD_TOKEN_RE = re.compile(r"\b(\d+\.\d+\.\d+@[0-9A-Za-z._-]+)\b")


def cira_core_build(cira_dir: Path) -> str | None:
    """Read full CiRA CORE build identifier (e.g. '1.9.4@260516') from release_notes.txt."""
    notes_file = cira_dir / "release_notes.txt"
    if not notes_file.is_file():
        return None
    text = notes_file.read_text(encoding="utf-8", errors="replace")
    match = BUILD_TOKEN_RE.search(text)
    if match:
        return match.group(1)
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return None


def is_running() -> bool:
    """Return True if a CiRA CORE runtime process is currently active."""
    if os.name == "nt":
        for exe_name in ("cira_core_run.exe", "cira_core_launch.exe", "ciracore_launch.exe"):
            proc = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {exe_name}", "/NH"],
                capture_output=True,
                text=True,
                check=False,
            )
            if exe_name in proc.stdout.lower():
                return True
        return False
    proc = subprocess.run(
        ["pgrep", "-f", "cira_core_"],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode == 0


def roscore_running(host: str = "127.0.0.1", port: int = 11311) -> bool:
    """Return True if ROS Master TCP port (default 11311) accepts connections."""
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


def ros_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """Environment mirroring CiRA's own ciracore.bat: pin ROS master to loopback."""
    merged = dict(base if base is not None else os.environ)
    merged.pop("PYTHONUTF8", None)
    merged["ROS_MASTER_URI"] = "http://127.0.0.1:11311/"
    merged["ROS_IP"] = "127.0.0.1"
    merged["ROS_HOSTNAME"] = "127.0.0.1"
    if os.name == "nt":
        ros_dir = Path(r"C:\opt\ros\melodic\x64")
        if ros_dir.is_dir():
            merged["PYTHONHOME"] = str(ros_dir)
            merged["PYTHONPATH"] = str(ros_dir / "lib" / "site-packages")
            merged["ROS_ROOT"] = str(ros_dir / "share" / "ros")
            merged["ROS_ETC_DIR"] = str(ros_dir / "etc" / "ros")
            merged["ROS_PACKAGE_PATH"] = str(ros_dir / "share")
            ros_paths = ";".join(
                [
                    str(ros_dir),
                    str(ros_dir / "bin"),
                    str(ros_dir / "lib"),
                    str(ros_dir / "tools" / "vcpkg" / "installed" / "x64-windows" / "bin"),
                ]
            )
            merged["PATH"] = f"{ros_paths};{merged.get('PATH', '')}"
    return merged


def _detached_flags() -> int:
    if os.name != "nt":
        return 0
    return subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]


def start_roscore(cira_dir: Path, timeout: float = 30.0) -> None:
    """Start ROS master if not already listening and wait until port 11311 is ready."""
    if roscore_running():
        return
    if os.name == "nt":
        ros_py = Path(r"C:\opt\ros\melodic\x64\python.exe")
        rosmaster_script = Path(r"C:\opt\ros\melodic\x64\bin\rosmaster")
        roscore_bat = cira_dir / "exec" / "roscore.bat"
        if ros_py.is_file() and rosmaster_script.is_file():
            roscore_cmd = [str(ros_py), str(rosmaster_script), "--core", "-p", "11311"]
        elif roscore_bat.is_file():
            roscore_cmd = ["cmd.exe", "/c", str(roscore_bat)]
        else:
            raise SiteError("E-START", f"roscore launcher not found in {cira_dir / 'exec'}")
    else:
        roscore_cmd = ["roscore"]

    try:
        subprocess.Popen(
            roscore_cmd,
            env=ros_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_detached_flags(),
        )
    except OSError as exc:
        raise SiteError("E-START", f"Failed to launch roscore: {exc}") from exc

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if roscore_running():
            return
        time.sleep(0.25)
    raise SiteError("E-START", "roscore did not become ready within timeout")


def start(cira_dir: Path, flow: Path, env: dict[str, str] | None = None) -> None:
    """Launch CiRA CORE in locked run-only mode (`ciracore_launch.exe --file <flow>`)."""
    if not flow.is_file():
        raise SiteError("E-START", f"Flow file does not exist: {flow}")

    merged_env = ros_env()
    if env:
        merged_env.update(env)

    if os.name == "nt":
        launcher = cira_dir / "exec" / "ciracore_launch.exe"
        if not launcher.is_file():
            raise SiteError("E-START", f"CiRA CORE launcher missing: {launcher}")
        cmd = [str(launcher), "--file", str(flow.resolve())]
        work_dir: str | None = str(cira_dir / "exec")
        spawn_flags = 0
    else:
        cmd = ["rosrun", "cira_core", "cira_core_run", f"_file:={flow.resolve()}"]
        work_dir = None
        spawn_flags = _detached_flags()

    try:
        subprocess.Popen(
            cmd,
            cwd=work_dir,
            env=merged_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=spawn_flags,
        )
    except OSError as exc:
        raise SiteError("E-START", f"Failed to start CiRA CORE: {exc}") from exc


def stop(timeout: float = 20.0, allow_force: bool = True) -> str:
    """Request CiRA CORE shutdown; return 'graceful', 'forced', or 'needs_user'."""
    if not is_running():
        return "graceful"

    if os.name == "nt":
        for exe_name in ("cira_core_run.exe", "cira_core_launch.exe", "ciracore_launch.exe"):
            subprocess.run(
                ["taskkill", "/IM", exe_name],
                capture_output=True,
                text=True,
                check=False,
            )
    else:
        subprocess.run(
            ["pkill", "-TERM", "-f", "cira_core_"],
            capture_output=True,
            text=True,
            check=False,
        )

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not is_running():
            return "graceful"
        time.sleep(0.3)

    if allow_force:
        if os.name == "nt":
            for exe_name in ("cira_core_run.exe", "cira_core_launch.exe", "ciracore_launch.exe"):
                subprocess.run(
                    ["taskkill", "/F", "/T", "/IM", exe_name],
                    capture_output=True,
                    text=True,
                    check=False,
                )
        else:
            subprocess.run(
                ["pkill", "-KILL", "-f", "cira_core_"],
                capture_output=True,
                text=True,
                check=False,
            )
        time.sleep(0.5)
        if not is_running():
            return "forced"

    return "needs_user"


def wait_healthy(
    root: Path,
    version: str,
    timeout: float = 120.0,
    started_after: str | None = None,
    poll_interval: float = 0.25,
) -> dict[str, Any]:
    """Wait until <root>/heartbeat.json confirms live flow running `version` cleanly."""
    hb_path = root / "heartbeat.json"
    deadline = time.monotonic() + timeout

    while True:
        if hb_path.is_file():
            try:
                doc = json.loads(hb_path.read_text(encoding="utf-8"))
                updated_at = str(doc.get("updated_at") or "")
                fresh_enough = (started_after is None) or (updated_at >= started_after)
                if (
                    fresh_enough
                    and doc.get("release") == version
                    and doc.get("package") == version
                    and doc.get("restart_required") is False
                ):
                    return doc
            except (OSError, json.JSONDecodeError):
                pass

        if time.monotonic() >= deadline:
            break
        time.sleep(poll_interval)

    raise SiteError(
        "E-HEALTH",
        f"Heartbeat did not confirm active version {version} within {timeout:.1f}s",
    )


def autostart(root: Path) -> None:
    """Task Scheduler `ReleaseHub-Start` handler: start roscore and main flow of `current`."""
    cfg_file = root / "site-config.json"
    if not cfg_file.is_file():
        raise SiteError("E-START", f"Missing site-config.json in {root}")
    cfg = json.loads(cfg_file.read_text(encoding="utf-8"))

    manifest_file = root / "current" / "manifest.json"
    if not manifest_file.is_file():
        raise SiteError("E-START", f"Missing current/manifest.json in {root}")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))

    cira_dir = Path(cfg["cira_dir"])
    flow_path = root / "current" / manifest["main_flow"]
    start_roscore(cira_dir)
    start(cira_dir, flow_path, env={"RELEASE_HUB_ROOT": str(root)})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CiRA CORE Site Runtime Controller")
    parser.add_argument("command", choices=["autostart"])
    parser.add_argument(
        "--root",
        default=os.environ.get("RELEASE_HUB_ROOT", r"C:\release-hub"),
        help="Site Release Hub root folder",
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "autostart":
            autostart(Path(args.root))
        return 0
    except SiteError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
