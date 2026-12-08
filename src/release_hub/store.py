"""Release Store bundle and channel publication with file locking (FR-P5, FR-P6, FR-P7)."""

from __future__ import annotations

import json
import os
import shutil
import tarfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from release_hub._io import (
    VALID_CHANNELS,
    ReleaseHubError,
    atomic_write_json,
    atomic_write_text,
    parse_semver,
    read_json,
    sha256_file,
    utc_compact_ts,
    utc_now_iso,
)
from release_hub.schema import validate_data, validate_file
from release_hub.signing import sign_artifact


def parse_sha256_companion(sha_file: Path) -> str:
    """Read 64-char hex digest from a <bundle>.sha256 file."""
    if not sha_file.is_file():
        raise ReleaseHubError(f"Companion SHA-256 file missing: {sha_file}")
    token = sha_file.read_text(encoding="utf-8").strip().split()[0].lower()
    if len(token) != 64 or any(c not in "0123456789abcdef" for c in token):
        raise ReleaseHubError(f"Malformed SHA-256 digest in {sha_file}")
    return token


@contextmanager
def _channel_lock(channels_dir: Path, timeout_sec: float = 10.0) -> Iterator[None]:
    """Exclusive file lock in channels/.lock preventing concurrent pipeline writes."""
    channels_dir.mkdir(parents=True, exist_ok=True)
    lock_file = channels_dir / ".lock"
    deadline = time.monotonic() + timeout_sec
    fd: int | None = None

    while True:
        try:
            fd = os.open(str(lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {utc_now_iso()}\n".encode("ascii"))
            os.close(fd)
            fd = None
            break
        except FileExistsError as exc:
            if time.monotonic() >= deadline:
                raise ReleaseHubError(f"Timed out waiting for channel lock {lock_file}") from exc
            time.sleep(0.1)

    try:
        yield
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            lock_file.unlink()
        except OSError:
            pass


def _extract_bundle_metadata(
    bundle_path: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Read manifest.json and config/sites/*.json directly from a bundle archive."""
    manifest: dict[str, Any] | None = None
    sites: list[dict[str, Any]] = []

    try:
        with tarfile.open(bundle_path, "r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                parts = member.name.strip("/").split("/")
                rel = "/".join(parts[1:]) if len(parts) > 1 else parts[0]
                if rel == "manifest.json":
                    extracted = tf.extractfile(member)
                    if extracted is not None:
                        manifest = json.loads(extracted.read().decode("utf-8"))
                elif rel.startswith("config/sites/") and rel.endswith(".json"):
                    extracted = tf.extractfile(member)
                    if extracted is not None:
                        site_doc = json.loads(extracted.read().decode("utf-8"))
                        validate_data(site_doc, "site", source_label=rel)
                        sites.append(
                            {
                                "site": site_doc["site"],
                                "channel": site_doc["channel"],
                                "owner": site_doc.get("owner"),
                                "description": site_doc.get("description"),
                            }
                        )
    except (tarfile.TarError, OSError, json.JSONDecodeError) as exc:
        raise ReleaseHubError(f"Cannot read bundle archive {bundle_path}: {exc}") from exc

    if manifest is None:
        raise ReleaseHubError(f"Bundle {bundle_path} does not contain manifest.json")
    validate_data(manifest, "manifest", source_label=f"{bundle_path}:manifest.json")
    return manifest, sorted(sites, key=lambda s: s["site"])


def publish_bundle(*, bundle_path: Path, store_dir: Path) -> Path:
    """Publish verified bundle, .sha256, .manifest.json, and sites.json to Release Store."""
    if not bundle_path.is_file():
        raise ReleaseHubError(f"Bundle file does not exist: {bundle_path}")

    sha_companion = Path(f"{bundle_path}.sha256")
    expected_sha = parse_sha256_companion(sha_companion)
    actual_sha = sha256_file(bundle_path)
    if actual_sha != expected_sha:
        raise ReleaseHubError(
            f"Bundle SHA-256 mismatch before publish: expected {expected_sha}, got {actual_sha}"
        )

    manifest, bundle_sites = _extract_bundle_metadata(bundle_path)
    app_name = manifest["app"]
    version = manifest["version"]
    parse_semver(version)

    expected_filename = f"{app_name}-{version}.tar.gz"
    app_store_dir = store_dir / "apps" / app_name
    bundles_dir = app_store_dir / "bundles"
    bundles_dir.mkdir(parents=True, exist_ok=True)

    dest_bundle = bundles_dir / expected_filename
    if dest_bundle.exists():
        raise ReleaseHubError(
            f"Release {app_name} {version} already exists in store ({dest_bundle}); "
            "overwriting is prohibited (FR-P5)"
        )

    tmp_bundle = bundles_dir / f".{expected_filename}.{os.getpid()}.tmp"
    try:
        shutil.copy2(bundle_path, tmp_bundle)
        if sha256_file(tmp_bundle) != expected_sha:
            raise ReleaseHubError("Copied bundle checksum verification failed")
        os.replace(tmp_bundle, dest_bundle)
    finally:
        if tmp_bundle.exists():
            try:
                tmp_bundle.unlink()
            except OSError:
                pass

    atomic_write_text(
        bundles_dir / f"{expected_filename}.sha256",
        f"{expected_sha}  {expected_filename}\n",
    )
    atomic_write_json(bundles_dir / f"{app_name}-{version}.manifest.json", manifest)

    sig_companion = Path(f"{bundle_path}.sig")
    if sig_companion.is_file():
        atomic_write_text(
            bundles_dir / f"{expected_filename}.sig",
            sig_companion.read_text(encoding="utf-8"),
        )

    # Merge or write apps/<app>/sites.json
    sites_json_path = app_store_dir / "sites.json"
    merged_sites: dict[str, dict[str, Any]] = {}
    if sites_json_path.is_file():
        existing_sites_doc = validate_file(sites_json_path, "sites")
        for s in existing_sites_doc["sites"]:
            merged_sites[s["site"]] = s
    for s in bundle_sites:
        merged_sites[s["site"]] = s

    sites_payload = {
        "schema": 1,
        "app": app_name,
        "updated_at": utc_now_iso(),
        "sites": [merged_sites[k] for k in sorted(merged_sites.keys())],
    }
    validate_data(sites_payload, "sites", source_label=str(sites_json_path))
    atomic_write_json(sites_json_path, sites_payload)
    return dest_bundle


def publish_channel(
    *,
    store_dir: Path,
    app_name: str,
    channel: str,
    version: str,
    published_by: str = "pipeline",
    pipeline_run: str | None = None,
    notes: str | None = None,
    rollback: bool = False,
    signing_key_hex: str | None = None,
    key_id: str = "primary",
) -> Path:
    """Atomically publish or roll back a channel pointer with history archiving."""
    if channel not in VALID_CHANNELS:
        raise ReleaseHubError(
            f"Unknown channel '{channel}': must be one of {', '.join(VALID_CHANNELS)}"
        )
    target_semver = parse_semver(version)
    if notes is not None and len(notes) > 500:
        raise ReleaseHubError("Channel notes must not exceed 500 characters")

    app_store_dir = store_dir / "apps" / app_name
    bundle_filename = f"{app_name}-{version}.tar.gz"
    bundle_file = app_store_dir / "bundles" / bundle_filename
    sha_file = app_store_dir / "bundles" / f"{bundle_filename}.sha256"

    if not bundle_file.is_file():
        raise ReleaseHubError(
            f"Cannot publish {channel} -> {version}: bundle not found in store ({bundle_file})"
        )

    expected_sha = parse_sha256_companion(sha_file)
    actual_sha = sha256_file(bundle_file)
    if actual_sha != expected_sha:
        raise ReleaseHubError(
            f"Cannot publish {channel} -> {version}: bundle in store is corrupted "
            f"(expected {expected_sha}, got {actual_sha})"
        )

    channels_dir = app_store_dir / "channels"
    with _channel_lock(channels_dir):
        channel_path = channels_dir / f"{channel}.json"
        previous_version: str | None = None

        if channel_path.is_file():
            current_doc = read_json(channel_path)
            previous_version = current_doc.get("version")
            if previous_version:
                curr_semver = parse_semver(previous_version)
                if target_semver < curr_semver and not rollback:
                    raise ReleaseHubError(
                        f"Refusing to publish older version {version} over {previous_version} "
                        f"on channel '{channel}' without --rollback (FR-P7)"
                    )

        published_at = utc_now_iso()
        payload: dict[str, Any] = {
            "schema": 1,
            "app": app_name,
            "channel": channel,
            "version": version,
            "bundle": f"bundles/{bundle_filename}",
            "sha256": actual_sha,
            "previous": previous_version,
            "published_at": published_at,
            "published_by": published_by,
            "pipeline_run": pipeline_run,
            "notes": notes or "",
            "rollback": bool(rollback),
        }
        validate_data(payload, "channel", source_label=str(channel_path))
        atomic_write_json(channel_path, payload)

        if signing_key_hex:
            sign_artifact(channel_path, signing_key_hex, key_id=key_id)
            payload = read_json(channel_path)

        history_dir = channels_dir / "history" / channel
        history_dir.mkdir(parents=True, exist_ok=True)
        base_ts = utc_compact_ts()
        hist_path = history_dir / f"{base_ts}.json"
        seq = 1
        while hist_path.exists():
            hist_path = history_dir / f"{base_ts}-{seq}.json"
            seq += 1
        atomic_write_json(hist_path, payload)

    return channel_path
