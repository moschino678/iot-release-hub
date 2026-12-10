"""Site Updater state machine, crash recovery, CLI, and loopback Web UI server (stdlib only)."""

from __future__ import annotations

import argparse
import datetime as dt
import getpass
import http.server
import json
import os
import secrets
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.parse
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SITE_DIR = Path(__file__).resolve().parent
if str(_SITE_DIR) not in sys.path:
    sys.path.insert(0, str(_SITE_DIR))

import cira_control  # noqa: E402
from install import (  # noqa: E402
    SiteError,
    check_disk_space,
    clear_in_progress,
    default_wheel_installer,
    detect_drift,
    install_bundle,
    load_state,
    parse_semver,
    set_in_progress,
    utc_now_iso,
    verify_bundle_hash,
)
from rollback import rollback_release  # noqa: E402
from store import (  # noqa: E402
    download_bundle,
    load_trusted_keys,
    read_channel,
    verify_signature_field,
    write_report,
)

MAX_LOG_BYTES = 5 * 1024 * 1024
MAX_LOG_FILES = 5
IDLE_TIMEOUT_SEC = 30.0

UI_STEP_IDS = ("download", "verify", "stop", "install", "start", "health")


@dataclass
class CiraCallbacks:
    """Injectable hooks for CiRA CORE process control (enables deterministic unit testing)."""

    get_build: Any = cira_control.cira_core_build
    is_running: Any = cira_control.is_running
    start_roscore: Any = cira_control.start_roscore
    start: Any = cira_control.start
    stop: Any = cira_control.stop
    wait_healthy: Any = cira_control.wait_healthy
    wheel_installer: Any = default_wheel_installer


def _current_windows_user() -> str:
    domain = os.environ.get("USERDOMAIN", "").strip()
    try:
        user = getpass.getuser()
    except Exception:
        user = os.environ.get("USERNAME") or os.environ.get("USER") or "unknown"
    return f"{domain}\\{user}" if domain else user


def _compact_utc_id(action: str) -> str:
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{ts}-{action}"


def _peek_bundle_precheck(
    bundle_path: Path,
    site_name: str,
    machine_cira_build: str | None,
) -> dict[str, Any]:
    """Inspect manifest.json and config/sites/<site>.json inside bundle BEFORE stopping CiRA."""
    manifest: dict[str, Any] | None = None
    has_site_cfg = False
    target_site_suffix = f"config/sites/{site_name}.json"

    try:
        with tarfile.open(bundle_path, "r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                norm = member.name.replace("\\", "/").strip("/")
                rel = "/".join(norm.split("/")[1:]) if "/" in norm else norm
                if rel == "manifest.json":
                    extracted = tf.extractfile(member)
                    if extracted is not None:
                        manifest = json.loads(extracted.read().decode("utf-8"))
                elif rel == target_site_suffix:
                    has_site_cfg = True
    except (tarfile.TarError, OSError, json.JSONDecodeError) as exc:
        raise SiteError("E-HASH", f"Cannot read bundle during precheck: {exc}") from exc

    if manifest is None:
        raise SiteError("E-HASH", "Bundle missing manifest.json")

    schema_ver = int(manifest.get("schema", 0))
    if schema_ver > 1:
        raise SiteError("E-SCHEMA", f"Unsupported manifest schema {schema_ver}")

    supported_builds = list(manifest.get("cira_core_builds") or [])
    if machine_cira_build is None or machine_cira_build not in supported_builds:
        raise SiteError(
            "E-BUILD",
            f"CiRA CORE build '{machine_cira_build}' not in {supported_builds}",
        )

    if not has_site_cfg:
        raise SiteError(
            "E-SITE",
            f"Bundle has no configuration for site '{site_name}'",
        )

    return manifest


class RotatingJsonLogger:
    """5 MB x 5 rotating JSON-lines logger writing to <root>/logs/updater.log."""

    def __init__(self, log_file: Path) -> None:
        self._file = log_file
        self._lock = threading.Lock()

    def log(self, step: str, result: str, message: str, **extra: Any) -> None:
        record = {
            "at": utc_now_iso(),
            "step": step,
            "result": result,
            "message": message,
            **extra,
        }
        line = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
        with self._lock:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            if self._file.is_file() and self._file.stat().st_size + len(line) > MAX_LOG_BYTES:
                self._rotate()
            with self._file.open("ab") as handle:
                handle.write(line)

    def _rotate(self) -> None:
        oldest = self._file.with_name(f"{self._file.name}.{MAX_LOG_FILES}")
        if oldest.exists():
            oldest.unlink()
        for idx in range(MAX_LOG_FILES - 1, 0, -1):
            src = self._file.with_name(f"{self._file.name}.{idx}")
            dst = self._file.with_name(f"{self._file.name}.{idx + 1}")
            if src.exists():
                os.replace(src, dst)
        if self._file.exists():
            os.replace(self._file, self._file.with_name(f"{self._file.name}.1"))


class UpdaterController:
    """Thread-safe controller coordinating status checks, updates, rollbacks, and recovery."""

    def __init__(
        self,
        root: Path,
        *,
        callbacks: CiraCallbacks | None = None,
        trusted_keys_path: Path | None = None,
        health_timeout: float | None = None,
    ) -> None:
        self.root = root
        self.cb = callbacks or CiraCallbacks()
        env_timeout = float(os.environ.get("RELEASE_HUB_HEALTH_TIMEOUT", "240.0"))
        self.health_timeout = health_timeout if health_timeout is not None else env_timeout
        self._lock = threading.RLock()
        self._busy = False
        self.logger = RotatingJsonLogger(root / "logs" / "updater.log")

        cfg_path = root / "site-config.json"
        if not cfg_path.is_file():
            raise SiteError("E-INSTALL", f"Missing site-config.json in {root}")
        self.site_cfg: dict[str, Any] = json.loads(cfg_path.read_text(encoding="utf-8"))

        messages_path = _SITE_DIR / "ui" / "messages.json"
        self.messages: dict[str, Any] = json.loads(messages_path.read_text(encoding="utf-8"))
        self.require_signature, self.trusted_keys = load_trusted_keys(trusted_keys_path)

        self.state_name = "checking"
        self.store_reachable = False
        self.channel_doc: dict[str, Any] | None = None
        self.error_info: dict[str, str] | None = None
        self.last_report_id: str | None = None
        self.steps: list[dict[str, str]] = self._initial_steps()
        self._pending_bundle: Path | None = None
        self._pending_source: str = "store"
        self._pending_verified: bool = True

    def _initial_steps(self) -> list[dict[str, str]]:
        step_labels = self.messages.get("steps", {})
        return [
            {"id": sid, "label": step_labels.get(sid, sid), "state": "pending"}
            for sid in UI_STEP_IDS
        ]

    def _set_step(self, step_id: str, step_state: str) -> None:
        with self._lock:
            for item in self.steps:
                if item["id"] == step_id:
                    item["state"] = step_state
                    break

    def format_error(self, code: str, current_ver: str | None) -> dict[str, str]:
        table = self.messages.get("errors", {})
        entry = table.get(code) or table["E-INSTALL"]
        ver_label = current_ver or "เริ่มต้น"
        return {
            "code": code,
            "message": entry["message"].format(current=ver_label),
            "machine_state": entry["machine_state"].format(current=ver_label),
            "next_action": entry["next_action"].format(current=ver_label),
        }

    def is_busy(self) -> bool:
        with self._lock:
            return self._busy

    def _machine_build(self) -> str | None:
        return self.cb.get_build(Path(self.site_cfg["cira_dir"]))

    def _heartbeat_restart_required(self, current_ver: str | None) -> bool:
        hb_file = self.root / "heartbeat.json"
        if not hb_file.is_file():
            return False
        try:
            hb = json.loads(hb_file.read_text(encoding="utf-8"))
            if bool(hb.get("restart_required", False)):
                return True
            if current_ver and hb.get("package") and hb.get("package") != current_ver:
                return True
        except (OSError, json.JSONDecodeError):
            pass
        return False

    def _emit_report(
        self,
        *,
        action: str,
        result: str,
        from_version: str | None,
        to_version: str | None,
        current_version: str | None,
        started_at: str,
        source: str = "store",
        channel_verified: bool = True,
        failed_step: str | None = None,
        error_code: str | None = None,
        drift: list[str] | None = None,
    ) -> str:
        report_id = _compact_utc_id(action)
        report_doc: dict[str, Any] = {
            "schema": 1,
            "report_id": report_id,
            "app": self.site_cfg["app"],
            "site": self.site_cfg["site"],
            "channel": self.site_cfg["channel"],
            "action": action,
            "result": result,
            "from_version": from_version,
            "to_version": to_version,
            "current_version": current_version,
            "cira_core_build": self._machine_build(),
            "source": source,
            "channel_verified": channel_verified,
            "restart_required": self._heartbeat_restart_required(current_version),
            "started_at": started_at,
            "finished_at": utc_now_iso(),
            "windows_user": _current_windows_user(),
            "failed_step": failed_step,
            "error_code": error_code,
            "drift": drift if drift is not None else [],
        }
        write_report(self.site_cfg.get("store"), self.root, report_doc)
        with self._lock:
            self.last_report_id = report_id
        self.logger.log(
            step=failed_step or action,
            result=result,
            message=f"Report {report_id} recorded",
            error_code=error_code,
        )
        return report_id

    def _start_current_flow(self) -> None:
        manifest_path = self.root / "current" / "manifest.json"
        if not manifest_path.is_file():
            raise SiteError("E-START", "current/manifest.json missing")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        cira_dir = Path(self.site_cfg["cira_dir"])
        flow_file = self.root / "current" / manifest["main_flow"]
        self.cb.start_roscore(cira_dir)
        self.cb.start(cira_dir, flow_file, {"RELEASE_HUB_ROOT": str(self.root)})

    def resume_interrupted(self) -> dict[str, Any] | None:
        """Recover from an interrupted operation recorded in state.json `in_progress`."""
        local_state = load_state(self.root, default_app=self.site_cfg["app"])
        in_prog = local_state.get("in_progress")
        if not isinstance(in_prog, dict):
            return None

        step = str(in_prog.get("step") or "")
        from_ver = in_prog.get("from_version")
        to_ver = str(in_prog.get("to_version") or "")
        started_at = str(in_prog.get("started_at") or utc_now_iso())
        current_ver = local_state.get("current")

        self.logger.log("resume", "running", f"Recovering interrupted step '{step}'")
        shutil.rmtree(self.root / "downloads", ignore_errors=True)
        (self.root / "downloads").mkdir(parents=True, exist_ok=True)

        # Case A: Interrupted at steps 1..4 before install
        if step in {"download", "verify", "precheck", "stop"}:
            if step == "stop" and current_ver and not self.cb.is_running():
                try:
                    self._start_current_flow()
                except SiteError:
                    pass
            clear_in_progress(self.root)
            rep_id = self._emit_report(
                action=in_prog.get("action", "install"),
                result="interrupted",
                from_version=from_ver,
                to_version=to_ver,
                current_version=current_ver,
                started_at=started_at,
                failed_step=step,
            )
            with self._lock:
                self.state_name = "interrupted"
            return {"recovered": "pre_install", "report_id": rep_id, "current": current_ver}

        # Case B: Interrupted at step 5 (install) BEFORE current junction switched
        if current_ver != to_ver:
            if current_ver:
                old_wheels = self.root / "releases" / current_ver / "wheels"
                if old_wheels.is_dir():
                    try:
                        self.cb.wheel_installer(Path(self.site_cfg["python_path"]), old_wheels)
                    except Exception:
                        pass
                if not self.cb.is_running():
                    try:
                        self._start_current_flow()
                    except SiteError:
                        pass
            clear_in_progress(self.root)
            rep_id = self._emit_report(
                action=in_prog.get("action", "install"),
                result="interrupted",
                from_version=from_ver,
                to_version=to_ver,
                current_version=current_ver,
                started_at=started_at,
                failed_step="install",
            )
            with self._lock:
                self.state_name = "interrupted"
            return {
                "recovered": "reinstalled_old_wheels",
                "report_id": rep_id,
                "current": current_ver,
            }

        # Case C: Interrupted AFTER current switched to to_ver (steps 5 post-switch, 6, 7)
        check_started = utc_now_iso()
        try:
            if not self.cb.is_running():
                self._start_current_flow()
            self.cb.wait_healthy(self.root, to_ver, self.health_timeout, check_started)
            clear_in_progress(self.root)
            rep_id = self._emit_report(
                action=in_prog.get("action", "install"),
                result="success",
                from_version=from_ver,
                to_version=to_ver,
                current_version=to_ver,
                started_at=started_at,
            )
            with self._lock:
                self.state_name = "success"
            return {"recovered": "completed_healthy", "report_id": rep_id, "current": to_ver}
        except SiteError as exc:
            # Unhealthy -> auto-rollback to from_ver if available
            if from_ver:
                self.cb.stop(10.0, True)
                rollback_release(
                    root=self.root,
                    python_path=Path(self.site_cfg["python_path"]),
                    target_version=from_ver,
                    wheel_installer=self.cb.wheel_installer,
                )
                try:
                    self._start_current_flow()
                except SiteError:
                    pass
                clear_in_progress(self.root)
                rep_id = self._emit_report(
                    action=in_prog.get("action", "install"),
                    result="interrupted",
                    from_version=from_ver,
                    to_version=to_ver,
                    current_version=from_ver,
                    started_at=started_at,
                    failed_step="health",
                    error_code=exc.code,
                )
                with self._lock:
                    self.state_name = "interrupted"
                return {"recovered": "rolled_back", "report_id": rep_id, "current": from_ver}

            clear_in_progress(self.root)
            with self._lock:
                self.state_name = "failed"
                self.error_info = self.format_error(exc.code, to_ver)
            return {"recovered": "failed", "current": to_ver}

    def check_status(self, emit_check_report: bool = True) -> dict[str, Any]:
        """Inspect local state, drift, and Release Store channel pointer."""
        started_at = utc_now_iso()
        if load_state(self.root, default_app=self.site_cfg["app"]).get("in_progress"):
            self.resume_interrupted()

        local_state = load_state(self.root, default_app=self.site_cfg["app"])
        current_ver = local_state.get("current")
        drifted_files = detect_drift(self.root) if current_ver else []

        try:
            ch_doc = read_channel(
                self.site_cfg["store"],
                self.site_cfg["app"],
                self.site_cfg["channel"],
                trusted_keys=self.trusted_keys
                if (self.trusted_keys or self.require_signature)
                else None,
                require_signature=self.require_signature,
            )
            with self._lock:
                self.channel_doc = ch_doc
                self.store_reachable = True
                self.error_info = None
                target_ver = ch_doc["version"]
                if current_ver == target_ver:
                    self.state_name = "up_to_date"
                else:
                    self.state_name = "available"
        except SiteError as exc:
            with self._lock:
                self.channel_doc = None
                if exc.code == "E-STORE":
                    self.store_reachable = False
                    self.state_name = "offline"
                    self.error_info = None
                else:
                    self.store_reachable = True
                    self.state_name = "failed"
                    self.error_info = self.format_error(exc.code, current_ver)

        if emit_check_report:
            self._emit_report(
                action="check",
                result="success",
                from_version=current_ver,
                to_version=current_ver,
                current_version=current_ver,
                started_at=started_at,
                source="local",
                channel_verified=self.store_reachable,
                drift=drifted_files,
            )
        return self.status_payload()

    def status_payload(self) -> dict[str, Any]:
        """Return API response payload matching RH-DES-006 GET /api/status."""
        with self._lock:
            local_state = load_state(self.root, default_app=self.site_cfg["app"])
            current_ver = local_state.get("current")
            prev_ver = local_state.get("previous")
            ch = self.channel_doc or {}
            target_ver = ch.get("version")

            direction = "none"
            if target_ver and current_ver and target_ver != current_ver:
                direction = (
                    "upgrade"
                    if parse_semver(target_ver) > parse_semver(current_ver)
                    else "downgrade"
                )
            elif target_ver and not current_ver:
                direction = "upgrade"

            last_updated: str | None = None
            if local_state.get("history"):
                last_updated = local_state["history"][-1].get("at")

            return {
                "state": self.state_name,
                "app": self.site_cfg["app"],
                "site": self.site_cfg["site"],
                "channel": self.site_cfg["channel"],
                "cira_core_build": self._machine_build(),
                "store_reachable": self.store_reachable,
                "current": current_ver,
                "target": target_ver,
                "previous": prev_ver,
                "direction": direction,
                "notes": ch.get("notes") or "",
                "published_by": ch.get("published_by"),
                "published_at": ch.get("published_at"),
                "golden_passed": True,
                "last_updated_at": last_updated,
                "steps": [dict(s) for s in self.steps],
                "error": dict(self.error_info) if self.error_info else None,
                "report_id": self.last_report_id,
            }

    def validate_file_candidate(
        self,
        bundle_file: Path,
        confirm_unverified: bool = False,
    ) -> tuple[int, dict[str, Any]]:
        """Pre-validate an offline bundle file for POST /api/install-file.

        Returns (http_status_code, info_dict):
          202 -> ready to launch installation
          422 -> invalid file / missing .sha256 / hash mismatch / wrong channel version
          428 -> store unreachable and confirm_unverified is False
        """
        try:
            actual_sha = verify_bundle_hash(bundle_file)
        except SiteError as exc:
            return 422, {"error": self.format_error(exc.code, load_state(self.root).get("current"))}

        if self.trusted_keys or self.require_signature:
            sig_file = Path(f"{bundle_file}.sig")
            raw_sig = sig_file.read_text(encoding="utf-8").strip() if sig_file.is_file() else None
            try:
                verify_signature_field(
                    actual_sha.encode("ascii"),
                    raw_sig,
                    self.trusted_keys,
                    require_signature=self.require_signature,
                )
            except SiteError as exc:
                return 422, {
                    "error": self.format_error(exc.code, load_state(self.root).get("current"))
                }

        try:
            manifest = _peek_bundle_precheck(
                bundle_file, self.site_cfg["site"], self._machine_build()
            )
        except SiteError as exc:
            return 422, {"error": self.format_error(exc.code, load_state(self.root).get("current"))}

        # Check against channel if store is reachable
        try:
            ch_doc = read_channel(
                self.site_cfg["store"],
                self.site_cfg["app"],
                self.site_cfg["channel"],
                trusted_keys=self.trusted_keys
                if (self.trusted_keys or self.require_signature)
                else None,
                require_signature=self.require_signature,
            )
            if manifest["version"] != ch_doc["version"] or actual_sha != ch_doc["sha256"]:
                return 422, {
                    "error": self.format_error("E-HASH", load_state(self.root).get("current"))
                }
            return 202, {"channel_verified": True, "manifest": manifest, "sha256": actual_sha}
        except SiteError as exc:
            if exc.code != "E-STORE":
                return 422, {
                    "error": self.format_error(exc.code, load_state(self.root).get("current"))
                }
            # Offline: if valid signature verified above, allow without warning (US-A6);
            # otherwise require explicit confirm_unverified=True (TC-U18).
            sig_verified = bool(self.trusted_keys and Path(f"{bundle_file}.sig").is_file())
            if not sig_verified and not confirm_unverified:
                return 428, {
                    "confirmation_required": True,
                    "message": "ติดต่อที่เก็บรุ่นไม่ได้ กรุณายืนยันอีกครั้งเพื่อติดตั้งจากไฟล์โดยไม่ตรวจกับส่วนกลาง",
                }
            return 202, {
                "channel_verified": sig_verified,
                "manifest": manifest,
                "sha256": actual_sha,
            }

    def execute_install(
        self,
        *,
        from_file: Path | None = None,
        channel_verified: bool = True,
    ) -> dict[str, Any]:
        """Run the full 6-step update transaction synchronously (call in worker thread for UI)."""
        with self._lock:
            if self._busy:
                raise SiteError("E-INSTALL", "Another operation is already running")
            self._busy = True
            self.steps = self._initial_steps()
            self.error_info = None
            self.state_name = "installing"

        started_at = utc_now_iso()
        local_state = load_state(self.root, default_app=self.site_cfg["app"])
        prior_version = local_state.get("current")
        app_name = self.site_cfg["app"]
        source_kind = "file" if from_file is not None else "store"
        target_version = (
            self.channel_doc["version"] if (self.channel_doc and from_file is None) else "unknown"
        )
        current_step = "download"
        switched_current = False

        try:
            # Step 1: download
            self._set_step("download", "running")
            if from_file is not None:
                downloads_dir = self.root / "downloads"
                downloads_dir.mkdir(parents=True, exist_ok=True)
                local_bundle = downloads_dir / from_file.name
                shutil.copy2(from_file, local_bundle)
                sha_src = Path(f"{from_file}.sha256")
                if not sha_src.is_file():
                    raise SiteError("E-HASH", "Missing .sha256 companion file")
                shutil.copy2(sha_src, Path(f"{local_bundle}.sha256"))
                sig_src = Path(f"{from_file}.sig")
                if sig_src.is_file():
                    shutil.copy2(sig_src, Path(f"{local_bundle}.sig"))
                expected_sha = None
            else:
                ch_doc = self.channel_doc or read_channel(
                    self.site_cfg["store"],
                    app_name,
                    self.site_cfg["channel"],
                    trusted_keys=self.trusted_keys
                    if (self.trusted_keys or self.require_signature)
                    else None,
                    require_signature=self.require_signature,
                )
                target_version = ch_doc["version"]
                set_in_progress(
                    self.root, app_name, "install", prior_version, target_version, "download"
                )
                local_bundle = download_bundle(
                    self.site_cfg["store"],
                    app_name,
                    ch_doc["bundle"],
                    self.root / "downloads",
                    trusted_keys=self.trusted_keys
                    if (self.trusted_keys or self.require_signature)
                    else None,
                    require_signature=self.require_signature,
                )
                expected_sha = ch_doc["sha256"]
            self._set_step("download", "done")

            # Step 2 + 3: verify & precheck (runs BEFORE stopping CiRA CORE!)
            current_step = "verify"
            self._set_step("verify", "running")
            actual_sha = verify_bundle_hash(local_bundle, expected_sha256=expected_sha)
            if self.trusted_keys or self.require_signature:
                sig_p = Path(f"{local_bundle}.sig")
                raw_sig = sig_p.read_text(encoding="utf-8").strip() if sig_p.is_file() else None
                verify_signature_field(
                    actual_sha.encode("ascii"),
                    raw_sig,
                    self.trusted_keys,
                    require_signature=self.require_signature,
                )
            check_disk_space(self.root, local_bundle)
            peeked_manifest = _peek_bundle_precheck(
                local_bundle, self.site_cfg["site"], self._machine_build()
            )
            target_version = str(peeked_manifest["version"])
            set_in_progress(self.root, app_name, "install", prior_version, target_version, "verify")
            self._set_step("verify", "done")

            # Step 4: stop CiRA CORE
            current_step = "stop"
            self._set_step("stop", "running")
            set_in_progress(self.root, app_name, "install", prior_version, target_version, "stop")
            stop_outcome = self.cb.stop(20.0, True)
            if stop_outcome == "needs_user":
                with self._lock:
                    self.state_name = "needs_user_close"
                raise SiteError("E-STOP", "User confirmation required to close CiRA CORE")
            self._set_step("stop", "done")

            # Step 5: install & switch current junction
            current_step = "install"
            self._set_step("install", "running")
            set_in_progress(
                self.root, app_name, "install", prior_version, target_version, "install"
            )
            install_bundle(
                bundle_path=local_bundle,
                root=self.root,
                site_name=self.site_cfg["site"],
                python_path=Path(self.site_cfg["python_path"]),
                cira_build=self._machine_build(),
                expected_sha256=expected_sha,
                wheel_installer=self.cb.wheel_installer,
                manage_in_progress=False,
            )
            switched_current = True
            self._set_step("install", "done")

            # Step 6: start CiRA CORE with new flow
            current_step = "start"
            self._set_step("start", "running")
            set_in_progress(self.root, app_name, "install", prior_version, target_version, "start")
            launch_ts = utc_now_iso()
            self._start_current_flow()
            self._set_step("start", "done")

            # Step 7: wait for fresh heartbeat matching target_version
            current_step = "health"
            self._set_step("health", "running")
            set_in_progress(self.root, app_name, "install", prior_version, target_version, "health")
            self.cb.wait_healthy(self.root, target_version, self.health_timeout, launch_ts)
            self._set_step("health", "done")

            # Step 8: clear in_progress & write report
            clear_in_progress(self.root)
            shutil.rmtree(self.root / "downloads", ignore_errors=True)
            (self.root / "downloads").mkdir(parents=True, exist_ok=True)
            self._emit_report(
                action="install",
                result="success",
                from_version=prior_version,
                to_version=target_version,
                current_version=target_version,
                started_at=started_at,
                source=source_kind,
                channel_verified=channel_verified,
            )
            with self._lock:
                self.state_name = "success"
            return self.status_payload()

        except SiteError as exc:
            self._set_step(current_step, "failed")
            shutil.rmtree(self.root / "downloads", ignore_errors=True)
            (self.root / "downloads").mkdir(parents=True, exist_ok=True)

            if switched_current and prior_version:
                # Failed after switching current (E-START or E-HEALTH) -> auto-rollback!
                try:
                    self.cb.stop(10.0, True)
                    rollback_release(
                        root=self.root,
                        python_path=Path(self.site_cfg["python_path"]),
                        target_version=prior_version,
                        wheel_installer=self.cb.wheel_installer,
                        manage_in_progress=False,
                    )
                    self._start_current_flow()
                    clear_in_progress(self.root)
                    self._emit_report(
                        action="install",
                        result="rolled_back",
                        from_version=prior_version,
                        to_version=target_version,
                        current_version=prior_version,
                        started_at=started_at,
                        source=source_kind,
                        channel_verified=channel_verified,
                        failed_step=current_step,
                        error_code=exc.code,
                    )
                    with self._lock:
                        self.state_name = "rolled_back"
                        self.error_info = self.format_error(exc.code, prior_version)
                except SiteError as rb_exc:
                    clear_in_progress(self.root)
                    final_ver = load_state(self.root).get("current")
                    self._emit_report(
                        action="install",
                        result="failed",
                        from_version=prior_version,
                        to_version=target_version,
                        current_version=final_ver,
                        started_at=started_at,
                        source=source_kind,
                        channel_verified=channel_verified,
                        failed_step="rollback",
                        error_code=rb_exc.code,
                    )
                    with self._lock:
                        self.state_name = "failed"
                        self.error_info = self.format_error("E-ROLLBACK", final_ver)
            else:
                # Failed before switching current -> old release still intact
                if current_step == "install" and prior_version:
                    # Re-ensure old wheels & restart if we had already stopped CiRA CORE
                    old_wheels = self.root / "releases" / prior_version / "wheels"
                    if old_wheels.is_dir():
                        try:
                            self.cb.wheel_installer(Path(self.site_cfg["python_path"]), old_wheels)
                        except Exception:
                            pass
                    try:
                        self._start_current_flow()
                    except SiteError:
                        pass
                clear_in_progress(self.root)
                final_ver = load_state(self.root).get("current")
                self._emit_report(
                    action="install",
                    result="failed",
                    from_version=prior_version,
                    to_version=target_version if target_version != "unknown" else None,
                    current_version=final_ver,
                    started_at=started_at,
                    source=source_kind,
                    channel_verified=channel_verified,
                    failed_step=current_step,
                    error_code=exc.code,
                )
                with self._lock:
                    if self.state_name != "needs_user_close":
                        self.state_name = "failed"
                    self.error_info = self.format_error(exc.code, final_ver)
            return self.status_payload()

        finally:
            with self._lock:
                self._busy = False

    def execute_rollback(self) -> dict[str, Any]:
        """Manually roll back to the previous release stored on this machine (FR-U8)."""
        with self._lock:
            if self._busy:
                raise SiteError("E-ROLLBACK", "Updater is currently busy")
            local_state = load_state(self.root, default_app=self.site_cfg["app"])
            current_ver = local_state.get("current")
            prev_ver = local_state.get("previous")
            if not prev_ver:
                raise SiteError("E-ROLLBACK", "No previous release available")
            self._busy = True
            self.error_info = None
            self.state_name = "installing"

        started_at = utc_now_iso()
        try:
            set_in_progress(
                self.root, self.site_cfg["app"], "rollback", current_ver, prev_ver, "stop"
            )
            stop_res = self.cb.stop(20.0, True)
            if stop_res == "needs_user":
                raise SiteError("E-STOP", "User confirmation required to close CiRA CORE")

            set_in_progress(
                self.root, self.site_cfg["app"], "rollback", current_ver, prev_ver, "install"
            )
            rollback_release(
                root=self.root,
                python_path=Path(self.site_cfg["python_path"]),
                target_version=prev_ver,
                wheel_installer=self.cb.wheel_installer,
                manage_in_progress=False,
            )

            set_in_progress(
                self.root, self.site_cfg["app"], "rollback", current_ver, prev_ver, "start"
            )
            launch_ts = utc_now_iso()
            self._start_current_flow()

            set_in_progress(
                self.root, self.site_cfg["app"], "rollback", current_ver, prev_ver, "health"
            )
            self.cb.wait_healthy(self.root, prev_ver, self.health_timeout, launch_ts)

            clear_in_progress(self.root)
            self._emit_report(
                action="rollback",
                result="success",
                from_version=current_ver,
                to_version=prev_ver,
                current_version=prev_ver,
                started_at=started_at,
                source="local",
                channel_verified=self.store_reachable,
            )
            with self._lock:
                self.state_name = "success"
            return self.status_payload()

        except SiteError as exc:
            clear_in_progress(self.root)
            final_ver = load_state(self.root).get("current")
            self._emit_report(
                action="rollback",
                result="failed",
                from_version=current_ver,
                to_version=prev_ver,
                current_version=final_ver,
                started_at=started_at,
                source="local",
                channel_verified=self.store_reachable,
                failed_step="rollback",
                error_code=exc.code,
            )
            with self._lock:
                self.state_name = "failed"
                self.error_info = self.format_error(exc.code, final_ver)
            return self.status_payload()
        finally:
            with self._lock:
                self._busy = False


class UpdaterHttpServer(http.server.ThreadingHTTPServer):
    """Loopback-only HTTP server enforcing per-session token, Host, and Origin checks."""

    def __init__(
        self,
        controller: UpdaterController,
        port: int = 0,
        idle_timeout: float = IDLE_TIMEOUT_SEC,
    ) -> None:
        self.controller = controller
        self.token = secrets.token_hex(32)
        self.ui_dir = (_SITE_DIR / "ui").resolve()
        self.idle_timeout = idle_timeout
        self.last_request_at = time.monotonic()
        self.quit_requested = False
        super().__init__(("127.0.0.1", port), _UpdaterRequestHandler)

    @property
    def bound_port(self) -> int:
        return int(self.server_address[1])


class _UpdaterRequestHandler(http.server.BaseHTTPRequestHandler):
    server: UpdaterHttpServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, status: int, content_type: str, data: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _verify_host_and_origin(self) -> bool:
        expected_host = f"127.0.0.1:{self.server.bound_port}"
        host_hdr = (self.headers.get("Host") or "").strip()
        if host_hdr != expected_host:
            return False
        origin_hdr = self.headers.get("Origin")
        if origin_hdr is not None and origin_hdr.strip() != f"http://{expected_host}":
            return False
        return True

    def _verify_api_auth(self) -> bool:
        if not self._verify_host_and_origin():
            return False
        tok = (self.headers.get("X-Updater-Token") or "").strip()
        return secrets.compare_digest(tok, self.server.token)

    def do_GET(self) -> None:  # noqa: N802
        self.server.last_request_at = time.monotonic()
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        if not self._verify_host_and_origin():
            self._send_json(403, {"error": "forbidden_host_or_origin"})
            return

        if path == "/":
            index_file = self.server.ui_dir / "index.html"
            raw_html = index_file.read_text(encoding="utf-8")
            injected = raw_html.replace("__UPDATER_TOKEN__", self.server.token)
            self._send_bytes(200, "text/html; charset=utf-8", injected.encode("utf-8"))
            return

        if path.startswith("/ui/"):
            rel = path[len("/ui/") :]
            candidate = (self.server.ui_dir / rel).resolve()
            try:
                candidate.relative_to(self.server.ui_dir)
            except ValueError:
                self._send_json(403, {"error": "path_traversal_blocked"})
                return
            if not candidate.is_file():
                self._send_json(404, {"error": "not_found"})
                return
            mime_map = {
                ".css": "text/css; charset=utf-8",
                ".js": "application/javascript; charset=utf-8",
                ".json": "application/json; charset=utf-8",
                ".woff2": "font/woff2",
                ".svg": "image/svg+xml",
            }
            ctype = mime_map.get(candidate.suffix.lower(), "application/octet-stream")
            self._send_bytes(200, ctype, candidate.read_bytes())
            return

        if path == "/api/status":
            if not self._verify_api_auth():
                self._send_json(403, {"error": "invalid_token"})
                return
            self._send_json(200, self.server.controller.status_payload())
            return

        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        self.server.last_request_at = time.monotonic()
        if not self._verify_api_auth():
            self._send_json(403, {"error": "forbidden"})
            return

        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length") or "0")
        raw_body = self.rfile.read(length) if length > 0 else b""

        if path == "/api/install":
            if raw_body.strip():
                # FR-U3 / TC-U05: POST /api/install accepts NO body or version selector!
                self._send_json(400, {"error": "body_not_allowed"})
                return
            ctrl = self.server.controller
            if ctrl.is_busy() or ctrl.state_name != "available":
                self._send_json(409, {"error": "conflict"})
                return
            threading.Thread(target=ctrl.execute_install, daemon=False).start()
            self._send_json(202, {"accepted": True})
            return

        if path == "/api/rollback":
            if raw_body.strip():
                self._send_json(400, {"error": "body_not_allowed"})
                return
            ctrl = self.server.controller
            prev_ver = load_state(ctrl.root, default_app=ctrl.site_cfg["app"]).get("previous")
            if ctrl.is_busy() or not prev_ver:
                self._send_json(409, {"error": "no_previous_or_busy"})
                return
            threading.Thread(target=ctrl.execute_rollback, daemon=False).start()
            self._send_json(202, {"accepted": True})
            return

        if path == "/api/install-file":
            ctrl = self.server.controller
            if ctrl.is_busy():
                self._send_json(409, {"error": "busy"})
                return
            try:
                body = json.loads(raw_body.decode("utf-8"))
                file_path = Path(str(body["path"]))
                confirm_unverified = bool(body.get("confirm_unverified", False))
            except (UnicodeDecodeError, json.JSONDecodeError, KeyError):
                self._send_json(400, {"error": "invalid_json"})
                return

            code, info = ctrl.validate_file_candidate(
                file_path, confirm_unverified=confirm_unverified
            )
            if code != 202:
                self._send_json(code, info)
                return

            verified_flag = bool(info.get("channel_verified", False))
            threading.Thread(
                target=ctrl.execute_install,
                kwargs={"from_file": file_path, "channel_verified": verified_flag},
                daemon=False,
            ).start()
            self._send_json(202, {"accepted": True})
            return

        if path == "/api/retry":
            payload = self.server.controller.check_status(emit_check_report=False)
            self._send_json(200, payload)
            return

        if path == "/api/quit":
            self.server.quit_requested = True
            self._send_json(200, {"quitting": True})
            return

        self._send_json(404, {"error": "not_found"})


def _open_app_window(url: str) -> None:
    """Open Microsoft Edge in 960x720 app-window mode; fall back to default browser."""
    if os.name == "nt":
        edge_candidates = [
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
            / "Microsoft"
            / "Edge"
            / "Application"
            / "msedge.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "Microsoft"
            / "Edge"
            / "Application"
            / "msedge.exe",
        ]
        for exe in edge_candidates:
            if exe.is_file():
                subprocess.Popen(
                    [str(exe), f"--app={url}", "--window-size=960,720"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return
    webbrowser.open(url)


def run_ui_server(
    controller: UpdaterController,
    *,
    open_browser: bool = True,
    idle_timeout: float = IDLE_TIMEOUT_SEC,
) -> None:
    """Run loopback UI server until /api/quit or idle timeout (waits for active install!)."""
    controller.check_status(emit_check_report=True)
    server = UpdaterHttpServer(controller, port=0, idle_timeout=idle_timeout)
    url = f"http://127.0.0.1:{server.bound_port}/?t={server.token}"

    serve_thread = threading.Thread(target=server.serve_forever, daemon=True)
    serve_thread.start()

    if open_browser:
        _open_app_window(url)

    try:
        while True:
            time.sleep(0.25)
            if controller.is_busy():
                server.last_request_at = time.monotonic()
                continue
            if server.quit_requested:
                break
            if time.monotonic() - server.last_request_at > idle_timeout:
                break
    finally:
        server.shutdown()
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CiRA CORE Site Updater")
    parser.add_argument("--root", default=os.environ.get("RELEASE_HUB_ROOT", r"C:\release-hub"))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--ui", action="store_true", help="Launch 960x720 Web UI")
    mode.add_argument("--check", action="store_true", help="Check status without modifying machine")
    mode.add_argument("--install", action="store_true", help="Install version announced on channel")
    mode.add_argument("--rollback", action="store_true", help="Roll back to previous version")
    mode.add_argument("--from-file", default=None, help="Install from offline bundle file")
    mode.add_argument("--resume", action="store_true", help="Recover interrupted installation")

    parser.add_argument("--json", action="store_true", help="Emit JSON output in CLI mode")
    parser.add_argument("--yes", action="store_true", help="Skip interactive CLI confirmation")
    parser.add_argument("--confirm-unverified", action="store_true", help="Confirm offline file")
    parser.add_argument("--no-browser", action="store_true", help="Do not launch browser in --ui")

    args = parser.parse_args(argv)
    try:
        ctrl = UpdaterController(Path(args.root))
        if args.ui:
            run_ui_server(ctrl, open_browser=not args.no_browser)
            return 0

        if args.resume:
            res = ctrl.resume_interrupted()
            if args.json:
                print(json.dumps(res or {"recovered": None}, ensure_ascii=False, indent=2))
            return 0

        if args.check:
            status = ctrl.check_status(emit_check_report=True)
            if args.json:
                print(json.dumps(status, ensure_ascii=False, indent=2))
            else:
                print(
                    f"Site={status['site']} Channel={status['channel']} "
                    f"Current={status['current']} Target={status['target']} State={status['state']}"
                )
            return 0

        if args.install:
            status = ctrl.check_status(emit_check_report=False)
            if status["state"] != "available":
                print(f"No update available (state={status['state']})", file=sys.stderr)
                return 1
            res = ctrl.execute_install()
            if args.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res["state"] == "success" else 1

        if args.rollback:
            res = ctrl.execute_rollback()
            if args.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res["state"] == "success" else 1

        if args.from_file:
            b_file = Path(args.from_file)
            code, info = ctrl.validate_file_candidate(
                b_file, confirm_unverified=bool(args.confirm_unverified)
            )
            if code != 202:
                print(json.dumps(info, ensure_ascii=False), file=sys.stderr)
                return 1
            res = ctrl.execute_install(
                from_file=b_file,
                channel_verified=bool(info.get("channel_verified", False)),
            )
            if args.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res["state"] == "success" else 1

    except SiteError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
