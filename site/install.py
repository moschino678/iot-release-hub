"""Zero-dependency release installer for CiRA CORE site machines (stdlib only)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

SUPPORTED_SCHEMA_MAJOR = 1
MIN_KEEP_RELEASES = 3
SEMVER_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")


class SiteError(Exception):
    """Structured error carrying an official RH-DES-003 error code."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"[{code}] {detail}")
        self.code = code
        self.detail = detail


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_forward_slashes(raw: str | Path) -> str:
    """Explicitly convert backslashes to forward slashes across Windows & POSIX."""
    return str(raw).replace("\\", "/")


def parse_semver(version: str) -> tuple[int, int, int]:
    match = SEMVER_RE.match(version.strip())
    if not match:
        raise SiteError("E-INSTALL", f"Invalid version format: {version}")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_json(target: Path, payload: Any) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    rendered = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=str(target.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(rendered)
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


def load_state(root: Path, default_app: str = "unknown") -> dict[str, Any]:
    state_path = root / "state.json"
    if not state_path.is_file():
        return {
            "schema": 1,
            "app": default_app,
            "current": None,
            "previous": None,
            "updated_at": utc_now_iso(),
            "in_progress": None,
            "history": [],
        }
    doc = json.loads(state_path.read_text(encoding="utf-8"))
    # Backward compatibility with POC state.json lacking 'in_progress'
    doc.setdefault("schema", 1)
    doc.setdefault("in_progress", None)
    doc.setdefault("previous", None)
    doc.setdefault("history", [])
    return doc


def save_state(root: Path, state: dict[str, Any]) -> None:
    state["updated_at"] = utc_now_iso()
    atomic_write_json(root / "state.json", state)


def set_in_progress(
    root: Path,
    app_name: str,
    action: str,
    from_version: str | None,
    to_version: str,
    step: str,
) -> None:
    state = load_state(root, default_app=app_name)
    state["app"] = app_name
    existing = state.get("in_progress")
    started_at = (
        existing["started_at"]
        if isinstance(existing, dict) and existing.get("started_at")
        else utc_now_iso()
    )
    state["in_progress"] = {
        "action": action,
        "from_version": from_version,
        "to_version": to_version,
        "step": step,
        "started_at": started_at,
    }
    save_state(root, state)


def clear_in_progress(root: Path) -> None:
    state_path = root / "state.json"
    if not state_path.is_file():
        return
    state = load_state(root)
    state["in_progress"] = None
    save_state(root, state)


def read_sha256_companion(bundle_path: Path) -> str:
    sha_file = Path(f"{bundle_path}.sha256")
    if not sha_file.is_file():
        raise SiteError("E-HASH", f"Missing companion .sha256 file for {bundle_path.name}")
    parts = sha_file.read_text(encoding="utf-8").strip().split()
    if not parts or len(parts[0]) != 64:
        raise SiteError("E-HASH", f"Malformed .sha256 companion file: {sha_file}")
    return parts[0].lower()


def verify_bundle_hash(bundle_path: Path, expected_sha256: str | None = None) -> str:
    if not bundle_path.is_file():
        raise SiteError("E-HASH", f"Archive not found: {bundle_path}")
    companion_sha = read_sha256_companion(bundle_path)
    if expected_sha256 and companion_sha != expected_sha256.lower():
        raise SiteError("E-HASH", "Companion .sha256 does not match channel digest")
    actual = sha256_file(bundle_path)
    target_sha = expected_sha256.lower() if expected_sha256 else companion_sha
    if actual != target_sha:
        raise SiteError("E-HASH", f"SHA-256 mismatch: expected {target_sha}, got {actual}")
    return actual


def check_disk_space(root: Path, bundle_path: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    bundle_size = max(bundle_path.stat().st_size, 1)
    usage = shutil.disk_usage(root)
    if usage.free < bundle_size * 3:
        raise SiteError(
            "E-DISK",
            f"Insufficient free space ({usage.free} bytes < required {bundle_size * 3} bytes)",
        )


def _safe_extract_tar(bundle_path: Path, staging_dir: Path) -> Path:
    """Extract tar.gz into staging_dir rejecting zip-slip, symlinks, hardlinks, and devices."""
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)
    staging_resolved = staging_dir.resolve()

    try:
        with tarfile.open(bundle_path, "r:gz") as tf:
            members = tf.getmembers()
            if not members:
                raise SiteError("E-HASH", "Empty archive")

            for member in members:
                if not (member.isfile() or member.isdir()):
                    raise SiteError(
                        "E-HASH",
                        f"Forbidden non-regular tar entry '{member.name}' (symlink/device blocked)",
                    )
                raw_name = to_forward_slashes(member.name)
                if raw_name.startswith("/") or ":" in raw_name.split("/")[0]:
                    raise SiteError("E-HASH", f"Absolute path in archive rejected: {member.name}")
                segments = [seg for seg in raw_name.split("/") if seg and seg != "."]
                if ".." in segments or not segments:
                    raise SiteError("E-HASH", f"Path traversal in archive rejected: {member.name}")

                dest = (staging_dir / Path(*segments)).resolve()
                try:
                    dest.relative_to(staging_resolved)
                except ValueError as exc:
                    raise SiteError(
                        "E-HASH", f"Archive member escapes staging directory: {member.name}"
                    ) from exc

                if member.isdir():
                    dest.mkdir(parents=True, exist_ok=True)
                else:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    extracted = tf.extractfile(member)
                    if extracted is None:
                        raise SiteError("E-HASH", f"Cannot read archive member {member.name}")
                    with dest.open("wb") as out_f:
                        shutil.copyfileobj(extracted, out_f)
    except tarfile.TarError as exc:
        raise SiteError("E-HASH", f"Corrupted tar.gz archive: {exc}") from exc

    children = [p for p in staging_dir.iterdir()]
    if len(children) == 1 and children[0].is_dir():
        return children[0]
    return staging_dir


def _verify_extracted_manifest(extracted_dir: Path) -> dict[str, Any]:
    manifest_path = extracted_dir / "manifest.json"
    if not manifest_path.is_file():
        raise SiteError("E-HASH", "Extracted release missing manifest.json")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SiteError("E-HASH", f"Invalid manifest.json: {exc}") from exc

    schema_ver = int(manifest.get("schema", 0))
    if schema_ver > SUPPORTED_SCHEMA_MAJOR:
        raise SiteError("E-SCHEMA", f"Unsupported manifest schema {schema_ver}")
    if schema_ver != 1:
        raise SiteError("E-HASH", f"Invalid manifest schema {schema_ver}")

    expected_files: dict[str, dict[str, Any]] = {}
    for entry in manifest.get("files", []):
        expected_files[to_forward_slashes(entry["path"])] = entry

    actual_files = {
        to_forward_slashes(p.relative_to(extracted_dir)): p
        for p in extracted_dir.rglob("*")
        if p.is_file() and p.name != "manifest.json"
    }

    missing = sorted(set(expected_files.keys()) - set(actual_files.keys()))
    extra = sorted(set(actual_files.keys()) - set(expected_files.keys()))
    if missing:
        raise SiteError("E-HASH", f"Missing files in release: {', '.join(missing[:5])}")
    if extra:
        raise SiteError("E-HASH", f"Unexpected extra files in release: {', '.join(extra[:5])}")

    for rel_path, meta in expected_files.items():
        actual_sha = sha256_file(actual_files[rel_path])
        if actual_sha != meta["sha256"]:
            raise SiteError(
                "E-HASH",
                f"File checksum mismatch for '{rel_path}': "
                f"expected {meta['sha256']}, got {actual_sha}",
            )

    return manifest


def rewrite_flow_paths(
    release_dir: Path,
    root: Path,
    python_executable: str | Path,
) -> dict[str, str]:
    """Rewrite Python+ python_path and DeepDetect config_path in flows/*.npj to match machine.

    Returns {relative_path: new_sha256} for local_changes.json.
    """
    py_norm = to_forward_slashes(python_executable)
    current_models_root = to_forward_slashes(root / "current" / "models").rstrip("/")
    local_changes: dict[str, str] = {}

    flows_dir = release_dir / "flows"
    if not flows_dir.is_dir():
        return local_changes

    for flow_path in sorted(flows_dir.rglob("*")):
        if not flow_path.is_file() or flow_path.suffix.lower() not in {".npj", ".flow"}:
            continue
        outer = json.loads(flow_path.read_text(encoding="utf-8"))
        changed = False
        for scene in outer.get("scene_array", []):
            raw_data = scene.get("data")
            was_str = isinstance(raw_data, str)
            graph = json.loads(raw_data) if was_str else raw_data
            if not isinstance(graph, dict):
                continue
            for node in graph.get("nodes", []):
                model = node.get("model") or {}
                btype = model.get("name")
                mdata = model.get("data") or {}
                if btype == "Python+":
                    if mdata.get("python_path") != py_norm:
                        mdata["python_path"] = py_norm
                        changed = True
                elif btype == "DeepDetect":
                    for cfg in mdata.get("map_det_cfgs") or []:
                        if isinstance(cfg, dict) and "config_path" in cfg:
                            old_cfg = to_forward_slashes(cfg["config_path"]).rstrip("/")
                            # Extract trailing model folder name under models/
                            if "/models/" in old_cfg:
                                suffix = old_cfg.split("/models/", 1)[1]
                            elif old_cfg.startswith("models/"):
                                suffix = old_cfg[len("models/") :]
                            else:
                                suffix = old_cfg.rsplit("/", 1)[-1]
                            target_model_dir = release_dir / "models" / suffix
                            if not target_model_dir.is_dir():
                                raise SiteError(
                                    "E-INSTALL",
                                    f"Referenced DeepDetect model directory missing: {suffix}",
                                )
                            new_cfg = f"{current_models_root}/{suffix}"
                            if cfg["config_path"] != new_cfg:
                                cfg["config_path"] = new_cfg
                                changed = True
            if changed:
                scene["data"] = json.dumps(graph, ensure_ascii=False) if was_str else graph

        if changed:
            rendered = (json.dumps(outer, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            flow_path.write_bytes(rendered)
            rel = to_forward_slashes(flow_path.relative_to(release_dir))
            local_changes[rel] = sha256_file(flow_path)

    return local_changes


def default_wheel_installer(python_exe: Path, wheels_dir: Path) -> None:
    """Install all bundled wheels into CiRA's Python using offline pip (--no-index)."""
    wheels = sorted(wheels_dir.glob("*.whl"))
    if not wheels:
        return
    cmd = [
        str(python_exe),
        "-m",
        "pip",
        "install",
        "--no-index",
        "--find-links",
        str(wheels_dir),
        "--force-reinstall",
        "--no-deps",
        *[str(w) for w in wheels],
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise SiteError("E-INSTALL", f"Wheel installation failed: {proc.stderr.strip()}")


def remove_junction_or_link(link_path: Path) -> None:
    """Remove an existing Windows directory junction or POSIX symlink without deleting target."""
    if not link_path.exists() and not link_path.is_symlink():
        return
    if os.name == "nt":
        # On Windows, rmdir removes a directory junction without touching its target contents
        proc = subprocess.run(
            ["cmd", "/c", "rmdir", str(link_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 and link_path.exists():
            os.rmdir(link_path)
    else:
        link_path.unlink()


def switch_current_link(root: Path, target_release_dir: Path) -> None:
    """Point <root>/current to target_release_dir via Windows Junction (or POSIX symlink)."""
    current_link = root / "current"
    tmp_link = root / ".current-next"
    remove_junction_or_link(tmp_link)

    if os.name == "nt":
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(tmp_link), str(target_release_dir.resolve())],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise SiteError("E-INSTALL", f"Failed to create junction: {proc.stderr.strip()}")
        remove_junction_or_link(current_link)
        os.rename(tmp_link, current_link)
    else:
        tmp_link.symlink_to(target_release_dir.resolve(), target_is_directory=True)
        os.replace(tmp_link, current_link)


def prune_old_releases(
    root: Path,
    keep_count: int = MIN_KEEP_RELEASES,
    protected_versions: set[str] | None = None,
) -> list[str]:
    """Keep at least `keep_count` releases (always preserving current & previous, NFR-6)."""
    releases_dir = root / "releases"
    if not releases_dir.is_dir():
        return []

    protected = set(protected_versions or set())
    installed = []
    for child in releases_dir.iterdir():
        if child.is_dir() and not child.name.startswith(".") and SEMVER_RE.match(child.name):
            installed.append(child.name)

    installed.sort(key=parse_semver)
    if len(installed) <= keep_count:
        return []

    removable_budget = len(installed) - keep_count
    removed: list[str] = []
    for ver in installed:
        if removable_budget <= 0:
            break
        if ver in protected:
            continue
        shutil.rmtree(releases_dir / ver, ignore_errors=True)
        removed.append(ver)
        removable_budget -= 1
    return removed


def detect_drift(root: Path) -> list[str]:
    """Compare files in <root>/current against manifest.json + local_changes.json (FR-S4)."""
    current_dir = root / "current"
    manifest_file = current_dir / "manifest.json"
    if not manifest_file.is_file():
        return []

    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    local_overrides: dict[str, str] = {}
    local_changes_file = current_dir / "local_changes.json"
    if local_changes_file.is_file():
        local_overrides = json.loads(local_changes_file.read_text(encoding="utf-8"))

    drifted: list[str] = []
    for entry in manifest.get("files", []):
        rel = to_forward_slashes(entry["path"])
        expected_sha = local_overrides.get(rel, entry["sha256"])
        f_path = current_dir / rel
        if not f_path.is_file():
            drifted.append(rel)
        elif sha256_file(f_path) != expected_sha:
            drifted.append(rel)
    return sorted(drifted)


def install_bundle(
    *,
    bundle_path: Path,
    root: Path,
    site_name: str,
    python_path: Path,
    cira_build: str | None,
    expected_sha256: str | None = None,
    keep_releases: int = MIN_KEEP_RELEASES,
    wheel_installer: Callable[[Path, Path], None] | None = None,
    manage_in_progress: bool = True,
) -> dict[str, Any]:
    """Verify, stage, configure, install wheels, and atomically switch <root>/current."""
    verify_bundle_hash(bundle_path, expected_sha256=expected_sha256)
    check_disk_space(root, bundle_path)

    releases_dir = root / "releases"
    staging_root = releases_dir / ".staging"

    try:
        extracted = _safe_extract_tar(bundle_path, staging_root)
        manifest = _verify_extracted_manifest(extracted)
        app_name = str(manifest["app"])
        target_version = str(manifest["version"])
        parse_semver(target_version)

        supported_builds = list(manifest.get("cira_core_builds") or [])
        if cira_build is None or cira_build not in supported_builds:
            raise SiteError(
                "E-BUILD",
                f"Machine CiRA CORE build '{cira_build}' not in {supported_builds}",
            )

        site_cfg_src = extracted / "config" / "sites" / f"{site_name}.json"
        if not site_cfg_src.is_file():
            raise SiteError(
                "E-SITE",
                f"Release {target_version} has no site configuration for '{site_name}'",
            )

        shutil.copy2(site_cfg_src, extracted / "site.json")
        local_changes = rewrite_flow_paths(extracted, root, python_path)
        local_changes["site.json"] = sha256_file(extracted / "site.json")
        atomic_write_json(extracted / "local_changes.json", local_changes)

        state = load_state(root, default_app=app_name)
        prior_version = state.get("current")

        if manage_in_progress:
            set_in_progress(root, app_name, "install", prior_version, target_version, "install")

        installer_fn = wheel_installer or default_wheel_installer
        installer_fn(python_path, extracted / "wheels")

        final_release_dir = releases_dir / target_version
        if final_release_dir.exists():
            shutil.rmtree(final_release_dir)
        final_release_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(extracted), str(final_release_dir))
    finally:
        if staging_root.exists():
            shutil.rmtree(staging_root, ignore_errors=True)

    # Atomic switch of <root>/current junction
    switch_current_link(root, final_release_dir)

    new_previous = (
        prior_version
        if (prior_version and prior_version != target_version)
        else state.get("previous")
    )
    state["app"] = app_name
    state["current"] = target_version
    state["previous"] = new_previous
    if manage_in_progress:
        state["in_progress"] = None
    state["history"].append({"version": target_version, "action": "install", "at": utc_now_iso()})
    save_state(root, state)

    protected = {v for v in (target_version, new_previous) if v}
    prune_old_releases(root, keep_count=keep_releases, protected_versions=protected)
    return manifest
