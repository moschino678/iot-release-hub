"""Deterministic release bundle builder (`rhub bundle build`, FR-P4)."""

from __future__ import annotations

import base64
import datetime as dt
import gzip
import hashlib
import io
import json
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from release_hub._io import (
    ReleaseHubError,
    atomic_write_bytes,
    atomic_write_json,
    atomic_write_text,
    normalize_slashes,
    platform_root,
    read_json,
    sha256_bytes,
    sha256_file,
)
from release_hub.app import load_app_config
from release_hub.schema import validate_data, validate_file


def _git_info(app_dir: Path, allow_dirty: bool) -> tuple[str, bool, int]:
    """Return (commit_sha, is_dirty, commit_unix_timestamp) for app_dir."""
    try:
        status_proc = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(app_dir),
            capture_output=True,
            text=True,
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        raise ReleaseHubError(f"Failed to query git status in {app_dir}: {exc}") from exc

    is_dirty = bool(status_proc.stdout.strip())
    if is_dirty and not allow_dirty:
        raise ReleaseHubError(
            "Refusing to build release bundle from a dirty git working tree (FR-P4). "
            "Commit all changes first."
        )

    try:
        rev_proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(app_dir),
            capture_output=True,
            text=True,
            check=True,
        )
        ts_proc = subprocess.run(
            ["git", "show", "-s", "--format=%ct", "HEAD"],
            cwd=str(app_dir),
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        raise ReleaseHubError(
            f"Application repository in {app_dir} must have at least one git commit"
        ) from exc

    commit_sha = rev_proc.stdout.strip()
    commit_ts = int(ts_proc.stdout.strip())
    return commit_sha, is_dirty, commit_ts


def build_pure_python_wheel(
    pkg_src_dir: Path,
    dist_name: str,
    version: str,
    dest_dir: Path,
    fixed_ts: int = 1700000000,
) -> Path:
    """Build a deterministic PEP 427 pure-Python .whl using stdlib zipfile (no network/pip)."""
    norm_dist = dist_name.replace("-", "_")
    wheel_name = f"{norm_dist}-{version}-py3-none-any.whl"
    dest_dir.mkdir(parents=True, exist_ok=True)
    wheel_path = dest_dir / wheel_name
    dist_info = f"{norm_dist}-{version}.dist-info"

    dt_tuple = dt.datetime.fromtimestamp(fixed_ts, tz=dt.timezone.utc).timetuple()[:6]
    if dt_tuple[0] < 1980:
        dt_tuple = (1980, 1, 1, 0, 0, 0)

    entries: list[tuple[str, bytes]] = []
    for py_file in sorted(
        [p for p in pkg_src_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts],
        key=lambda p: normalize_slashes(p.relative_to(pkg_src_dir.parent)),
    ):
        arcname = normalize_slashes(py_file.relative_to(pkg_src_dir.parent))
        entries.append((arcname, py_file.read_bytes()))

    metadata_bytes = (f"Metadata-Version: 2.1\nName: {dist_name}\nVersion: {version}\n\n").encode()
    wheel_meta_bytes = (
        b"Wheel-Version: 1.0\nGenerator: release-hub\nRoot-Is-Purelib: true\nTag: py3-none-any\n\n"
    )
    entries.append((f"{dist_info}/METADATA", metadata_bytes))
    entries.append((f"{dist_info}/WHEEL", wheel_meta_bytes))

    record_lines: list[str] = []
    for arcname, content in entries:
        b64_digest = (
            base64.urlsafe_b64encode(hashlib.sha256(content).digest()).rstrip(b"=").decode("ascii")
        )
        record_lines.append(f"{arcname},sha256={b64_digest},{len(content)}")
    record_lines.append(f"{dist_info}/RECORD,,")
    entries.append((f"{dist_info}/RECORD", ("\n".join(record_lines) + "\n").encode("utf-8")))

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, content in entries:
            zinfo = zipfile.ZipInfo(filename=arcname, date_time=dt_tuple)
            zinfo.compress_type = zipfile.ZIP_DEFLATED
            zinfo.external_attr = 0o644 << 16
            zf.writestr(zinfo, content)

    atomic_write_bytes(wheel_path, buf.getvalue())
    return wheel_path


def _write_deterministic_targz(
    staging_root: Path,
    bundle_prefix: str,
    out_targz: Path,
    mtime: int,
) -> None:
    """Create a reproducible .tar.gz sorted by relative path with fixed mtime & uid/gid=0."""
    all_files = sorted(
        [p for p in staging_root.rglob("*") if p.is_file()],
        key=lambda p: normalize_slashes(p.relative_to(staging_root)),
    )

    raw_buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw_buf, mtime=mtime) as gz_stream:
        with tarfile.open(mode="w", fileobj=gz_stream, format=tarfile.PAX_FORMAT) as tf:
            for file_path in all_files:
                rel = normalize_slashes(file_path.relative_to(staging_root))
                arcname = f"{bundle_prefix}/{rel}"
                data = file_path.read_bytes()
                info = tarfile.TarInfo(name=arcname)
                info.size = len(data)
                info.mtime = mtime
                info.mode = 0o644
                info.type = tarfile.REGTYPE
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                tf.addfile(info, io.BytesIO(data))

    atomic_write_bytes(out_targz, raw_buf.getvalue())


def build_bundle(
    *,
    app_dir: Path,
    out_dir: Path,
    model_store: Path | None = None,
    wheels_dir: Path | None = None,
    golden_result_path: Path | None = None,
    pipeline_run: str | None = None,
    allow_dirty: bool = False,
) -> Path:
    """Build deterministic <app>-<version>.tar.gz and companion .sha256 file."""
    app_cfg = load_app_config(app_dir)
    app_name = app_cfg["name"]
    version = app_cfg["version"]
    commit_sha, is_dirty, commit_ts = _git_info(app_dir, allow_dirty=allow_dirty)
    built_at = dt.datetime.fromtimestamp(commit_ts, tz=dt.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )

    plat_dir = platform_root()
    plat_site_dir = plat_dir / "site"
    if not plat_site_dir.is_dir():
        raise ReleaseHubError(f"Platform site/ directory missing at {plat_site_dir}")

    # Locate or build application wheel(s)
    candidate_wheels: list[Path] = []
    if wheels_dir and wheels_dir.is_dir():
        candidate_wheels.extend(sorted(wheels_dir.glob("*.whl")))
    elif (app_dir / "dist" / "wheels").is_dir():
        candidate_wheels.extend(sorted((app_dir / "dist" / "wheels").glob("*.whl")))
    elif (app_dir / "wheels").is_dir():
        candidate_wheels.extend(sorted((app_dir / "wheels").glob("*.whl")))

    pkg_name = app_name.replace("-", "_")
    app_pkg_src = app_dir / "src" / pkg_name

    with tempfile.TemporaryDirectory(prefix="rhub-bundle-") as tmp_root_str:
        tmp_root = Path(tmp_root_str)
        stage = tmp_root / "stage"
        stage.mkdir(parents=True, exist_ok=True)

        # 1. Flows
        flows_src = app_dir / "flows"
        main_flow_path = app_dir / app_cfg["main_flow"]
        if not main_flow_path.is_file():
            raise ReleaseHubError(f"Main flow '{app_cfg['main_flow']}' does not exist")
        for f_path in sorted([p for p in flows_src.rglob("*") if p.is_file()]):
            rel = normalize_slashes(f_path.relative_to(app_dir))
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f_path, dst)

        # 2. Config/sites
        sites_src = app_dir / "config" / "sites"
        if not sites_src.is_dir():
            raise ReleaseHubError("Application missing config/sites/ directory")
        site_files = sorted(sites_src.glob("*.json"))
        if not site_files:
            raise ReleaseHubError("Application must define at least one site in config/sites/")
        for s_file in site_files:
            validate_file(s_file, "site")
            rel = normalize_slashes(s_file.relative_to(app_dir))
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s_file, dst)

        # 3. requirements.lock
        req_lock = app_dir / "requirements.lock"
        if req_lock.is_file():
            shutil.copy2(req_lock, stage / "requirements.lock")
        else:
            atomic_write_text(stage / "requirements.lock", "")

        # 4. Wheels (application wheel + release_hub_runtime wheel)
        stage_wheels = stage / "wheels"
        stage_wheels.mkdir(parents=True, exist_ok=True)
        if candidate_wheels:
            for whl in candidate_wheels:
                shutil.copy2(whl, stage_wheels / whl.name)
        elif app_pkg_src.is_dir():
            build_pure_python_wheel(
                app_pkg_src, app_name, version, stage_wheels, fixed_ts=commit_ts
            )
        else:
            raise ReleaseHubError(
                "No application wheel found and no src/<package> directory available to build wheel"
            )

        runtime_src = plat_dir / "src" / "release_hub_runtime"
        if runtime_src.is_dir():
            has_runtime_whl = any(
                p.name.startswith("release_hub_runtime-") for p in stage_wheels.glob("*.whl")
            )
            if not has_runtime_whl:
                build_pure_python_wheel(
                    runtime_src,
                    "release-hub-runtime",
                    app_cfg["platform"],
                    stage_wheels,
                    fixed_ts=commit_ts,
                )

        # 5. Platform site/ files
        for s_item in sorted(
            [p for p in plat_site_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
        ):
            rel = normalize_slashes(s_item.relative_to(plat_dir))
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s_item, dst)

        # 6. Models from model_store + model cards
        manifest_models: list[dict[str, Any]] = []
        models_json = app_dir / "models" / "models.json"
        if models_json.is_file():
            m_reg = validate_file(models_json, "models")
            for m_entry in m_reg["models"]:
                if m_entry["files"] and model_store is None:
                    raise ReleaseHubError(
                        f"Model '{m_entry['name']}-{m_entry['version']}' requires --model-store"
                    )
                for f_item in m_entry["files"]:
                    assert model_store is not None
                    src_model_file = model_store / f_item["path"]
                    if not src_model_file.is_file():
                        raise ReleaseHubError(
                            f"Model file missing in model store: {src_model_file}"
                        )
                    actual_sha = sha256_file(src_model_file)
                    if actual_sha != f_item["sha256"]:
                        raise ReleaseHubError(
                            f"Model '{m_entry['name']}-{m_entry['version']}' SHA-256 mismatch for "
                            f"{f_item['path']}: expected {f_item['sha256']}, got {actual_sha}"
                        )
                    dst_model_file = stage / "models" / f_item["path"]
                    dst_model_file.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_model_file, dst_model_file)

                card_rel = m_entry.get("card") or (
                    f"models/cards/{m_entry['name']}-{m_entry['version']}.json"
                )
                card_path = app_dir / card_rel
                card_sha: str | None = None
                card_doc: dict[str, Any] | None = None
                if card_path.is_file():
                    card_doc = validate_file(card_path, "model-card")
                    card_bytes = json.dumps(card_doc, ensure_ascii=False, sort_keys=True).encode(
                        "utf-8"
                    )
                    card_sha = sha256_bytes(card_bytes)
                manifest_models.append(
                    {
                        "name": m_entry["name"],
                        "version": m_entry["version"],
                        "card_sha256": card_sha,
                        "card": card_doc,
                    }
                )
        else:
            (stage / "models").mkdir(parents=True, exist_ok=True)

        # 7. Datasets metadata summary for Hub lineage
        manifest_datasets: list[dict[str, Any]] = []
        datasets_json = app_dir / "datasets" / "datasets.json"
        if datasets_json.is_file():
            ds_reg = validate_file(datasets_json, "datasets")
            manifest_datasets = list(ds_reg["datasets"])

        # 8. Golden evaluation result
        golden_result: dict[str, Any] | None = None
        resolved_golden = golden_result_path or (app_dir / "golden-result.json")
        if resolved_golden.is_file():
            golden_result = read_json(resolved_golden)

        # 9. Compute SHA-256 of every staged file (excluding manifest.json itself)
        staged_files = sorted(
            [p for p in stage.rglob("*") if p.is_file()],
            key=lambda p: normalize_slashes(p.relative_to(stage)),
        )
        file_records = [
            {
                "path": normalize_slashes(p.relative_to(stage)),
                "sha256": sha256_file(p),
                "size": p.stat().st_size,
            }
            for p in staged_files
        ]

        manifest_doc: dict[str, Any] = {
            "schema": 1,
            "app": app_name,
            "version": version,
            "platform": app_cfg["platform"],
            "built_at": built_at,
            "git_commit": commit_sha,
            "git_dirty": is_dirty,
            "cira_core_builds": app_cfg["cira_core_builds"],
            "python": app_cfg["python"],
            "main_flow": normalize_slashes(app_cfg["main_flow"]),
            "pipeline_run": pipeline_run,
            "golden_result": golden_result,
            "models": manifest_models,
            "datasets": manifest_datasets,
            "files": file_records,
        }
        validate_data(manifest_doc, "manifest", source_label="bundle manifest.json")
        atomic_write_json(stage / "manifest.json", manifest_doc)

        out_dir.mkdir(parents=True, exist_ok=True)
        bundle_prefix = f"{app_name}-{version}"
        bundle_path = out_dir / f"{bundle_prefix}.tar.gz"
        _write_deterministic_targz(stage, bundle_prefix, bundle_path, mtime=commit_ts)

        bundle_sha = sha256_file(bundle_path)
        sha_path = Path(f"{bundle_path}.sha256")
        atomic_write_text(sha_path, f"{bundle_sha}  {bundle_path.name}\n")

    return bundle_path
