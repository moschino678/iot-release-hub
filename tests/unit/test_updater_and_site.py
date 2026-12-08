"""Unit, resilience, and security tests for Site Updater, Installer, and Runtime."""

from __future__ import annotations

import io
import json
import sys
import tarfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SITE_DIR = REPO_ROOT / "site"
if str(SITE_DIR) not in sys.path:
    sys.path.insert(0, str(SITE_DIR))

from install import SiteError, install_bundle, load_state, set_in_progress  # noqa: E402
from site_setup import setup_site  # noqa: E402
from update import CiraCallbacks, UpdaterController, UpdaterHttpServer  # noqa: E402

from release_hub._io import atomic_write_json, sha256_file  # noqa: E402
from release_hub.bundle import build_bundle  # noqa: E402
from release_hub.schema import validate_file  # noqa: E402
from release_hub.signing import generate_keypair, sign_artifact  # noqa: E402
from release_hub.store import publish_bundle, publish_channel  # noqa: E402
from release_hub_runtime import heartbeat  # noqa: E402
from tests.conftest import bump_app_version  # noqa: E402


class FakeCiraEnvironment:
    """Deterministic simulator of CiRA CORE process lifecycle and flow heartbeat."""

    def __init__(self, root: Path, build_id: str = "1.9.4@260516") -> None:
        self.root = root
        self.build_id = build_id
        self.running = True
        self.stop_calls = 0
        self.start_calls = 0
        self.fail_start = False
        self.fail_health = False
        self.stop_mode = "graceful"
        self.installed_wheels: list[str] = []

    def callbacks(self) -> CiraCallbacks:
        def _get_build(_cira_dir: Path) -> str | None:
            return self.build_id

        def _is_running() -> bool:
            return self.running

        def _start_roscore(_cira_dir: Path, _timeout: float = 5.0) -> None:
            return None

        def _start(_cira_dir: Path, flow: Path, _env: dict[str, str] | None = None) -> None:
            self.start_calls += 1
            if self.fail_start or not flow.is_file():
                raise SiteError("E-START", "Simulated CiRA CORE launch failure")
            self.running = True
            if not self.fail_health:
                manifest = json.loads(
                    (self.root / "current" / "manifest.json").read_text(encoding="utf-8")
                )
                heartbeat.write(
                    package_version=manifest["version"],
                    app_name=manifest["app"],
                    root=self.root,
                )

        def _stop(_timeout: float = 5.0, _allow_force: bool = True) -> str:
            self.stop_calls += 1
            if self.stop_mode != "needs_user":
                self.running = False
            return self.stop_mode

        def _wait_healthy(
            root: Path,
            version: str,
            _timeout: float = 2.0,
            _started_after: str | None = None,
        ) -> dict[str, Any]:
            if self.fail_health:
                raise SiteError("E-HEALTH", "Simulated heartbeat timeout")
            hb_file = root / "heartbeat.json"
            if hb_file.is_file():
                doc = json.loads(hb_file.read_text(encoding="utf-8"))
                if doc.get("release") == version and not doc.get("restart_required"):
                    return doc
            return heartbeat.write(package_version=version, root=root)

        def _wheel_installer(_py: Path, wheels_dir: Path) -> None:
            for w in sorted(wheels_dir.glob("*.whl")):
                self.installed_wheels.append(w.name)

        return CiraCallbacks(
            get_build=_get_build,
            is_running=_is_running,
            start_roscore=_start_roscore,
            start=_start,
            stop=_stop,
            wait_healthy=_wait_healthy,
            wheel_installer=_wheel_installer,
        )


def _provision_store_and_site(
    sample_app_repo: Path, tmp_path: Path
) -> tuple[Path, Path, FakeCiraEnvironment]:
    store_dir = tmp_path / "release-store"
    cira_dir = tmp_path / "CiRA-CORE"
    cira_dir.mkdir()
    (cira_dir / "release_notes.txt").write_text("CiRA CORE 1.9.4@260516\n", encoding="utf-8")

    site_root = tmp_path / "site-root"
    py_exe = Path(sys.executable)

    b010 = build_bundle(app_dir=sample_app_repo, out_dir=tmp_path / "dist010")
    publish_bundle(bundle_path=b010, store_dir=store_dir)
    publish_channel(
        store_dir=store_dir,
        app_name="box-inspect",
        channel="staging",
        version="0.1.0",
        published_by="approver.a",
        notes="รุ่นเริ่มต้น",
    )

    fake_cira = FakeCiraEnvironment(site_root)
    setup_site(
        app_name="box-inspect",
        site_name="plant-a-line-1",
        channel="staging",
        store_path=store_dir,
        python_path=py_exe,
        cira_dir=cira_dir,
        root=site_root,
        desktop_dir=tmp_path / "Desktop",
        wheel_installer=fake_cira.callbacks().wheel_installer,
        skip_os_hooks=True,
    )
    return store_dir, site_root, fake_cira


def test_updater_upgrade_rollback_reports_and_drift_tc_u02_u03_u07_u14_u19_s03_s04_s05(
    sample_app_repo: Path, tmp_path: Path
) -> None:
    """End-to-end upgrade, check report, heartbeat schema, idempotent setup, drift, rollback."""
    store_dir, site_root, fake_cira = _provision_store_and_site(sample_app_repo, tmp_path)

    # TC-S04: Re-running site_setup is idempotent and preserves current version
    setup_again = setup_site(
        app_name="box-inspect",
        site_name="plant-a-line-1",
        channel="staging",
        store_path=store_dir,
        python_path=Path(sys.executable),
        cira_dir=tmp_path / "CiRA-CORE",
        root=site_root,
        desktop_dir=tmp_path / "Desktop",
        wheel_installer=fake_cira.callbacks().wheel_installer,
        skip_os_hooks=True,
    )
    assert setup_again["installed_version"] == "0.1.0"

    # TC-U15: Freshly installed machine has no previous version -> rollback rejected!
    ctrl = UpdaterController(site_root, callbacks=fake_cira.callbacks())
    with pytest.raises(SiteError) as exc_info:
        ctrl.execute_rollback()
    assert exc_info.value.code == "E-ROLLBACK"

    # TC-U03: Already on latest 0.1.0 -> up_to_date and writes check report
    st = ctrl.check_status(emit_check_report=True)
    assert st["state"] == "up_to_date"
    reports = list((store_dir / "reports" / "plant-a-line-1").glob("*.json"))
    assert len(reports) == 1
    validate_file(reports[0], "report")

    # Publish 0.2.0 -> TC-U02 & TC-U07: available -> install succeeds across all 6 steps
    bump_app_version(sample_app_repo, "box-inspect", "0.2.0")
    b020 = build_bundle(app_dir=sample_app_repo, out_dir=tmp_path / "dist020")
    publish_bundle(bundle_path=b020, store_dir=store_dir)
    publish_channel(
        store_dir=store_dir,
        app_name="box-inspect",
        channel="staging",
        version="0.2.0",
        published_by="approver.b",
        notes="เพิ่มความแม่นยำ",
    )

    st_avail = ctrl.check_status(emit_check_report=False)
    assert st_avail["state"] == "available"
    assert st_avail["direction"] == "upgrade"
    assert st_avail["current"] == "0.1.0"
    assert st_avail["target"] == "0.2.0"

    res_install = ctrl.execute_install()
    assert res_install["state"] == "success"
    assert res_install["current"] == "0.2.0"
    assert all(step["state"] == "done" for step in res_install["steps"])

    # TC-S03: Heartbeat file passes schema and restart_required is False
    hb_doc = validate_file(site_root / "heartbeat.json", "heartbeat")
    assert hb_doc["release"] == "0.2.0"
    assert hb_doc["restart_required"] is False

    # TC-S05: Installer-rewritten main.npj is NOT flagged as drift until tampered at site!
    ctrl.check_status(emit_check_report=True)
    latest_rep = sorted((store_dir / "reports" / "plant-a-line-1").glob("*-check*.json"))[-1]
    assert json.loads(latest_rep.read_text(encoding="utf-8"))["drift"] == []

    flow_in_current = site_root / "current" / "flows" / "main.npj"
    flow_in_current.write_text(flow_in_current.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    ctrl.check_status(emit_check_report=True)
    drift_rep = sorted((store_dir / "reports" / "plant-a-line-1").glob("*-check*.json"))[-1]
    assert "flows/main.npj" in json.loads(drift_rep.read_text(encoding="utf-8"))["drift"]

    # TC-U22: Channel rolled back to 0.1.0 -> Updater shows downgrade direction
    publish_channel(
        store_dir=store_dir,
        app_name="box-inspect",
        channel="staging",
        version="0.1.0",
        published_by="approver.b",
        rollback=True,
    )
    st_down = ctrl.check_status(emit_check_report=False)
    assert st_down["state"] == "available"
    assert st_down["direction"] == "downgrade"

    # TC-U14: Manual rollback back to 0.1.0
    rb_res = ctrl.execute_rollback()
    assert rb_res["state"] == "success"
    assert rb_res["current"] == "0.1.0"


def test_updater_failure_paths_and_auto_rollback_tc_u08_to_u12_tc_n14(
    sample_app_repo: Path, tmp_path: Path
) -> None:
    """TC-U08..U12 & TC-N14: Every failure mode preserves or restores old release safely."""
    store_dir, site_root, fake_cira = _provision_store_and_site(sample_app_repo, tmp_path)

    bump_app_version(sample_app_repo, "box-inspect", "0.2.0")
    b020 = build_bundle(app_dir=sample_app_repo, out_dir=tmp_path / "dist020")
    publish_bundle(bundle_path=b020, store_dir=store_dir)
    publish_channel(
        store_dir=store_dir,
        app_name="box-inspect",
        channel="staging",
        version="0.2.0",
        published_by="approver",
    )

    # 1. TC-U09: E-BUILD mismatch detected in precheck BEFORE stopping CiRA CORE!
    fake_cira.build_id = "1.9.4@999999"
    fake_cira.stop_calls = 0
    ctrl = UpdaterController(site_root, callbacks=fake_cira.callbacks())
    ctrl.check_status(emit_check_report=False)
    res_build = ctrl.execute_install()
    assert res_build["state"] == "failed"
    assert res_build["error"]["code"] == "E-BUILD"
    assert fake_cira.stop_calls == 0
    assert res_build["current"] == "0.1.0"
    fake_cira.build_id = "1.9.4@260516"

    # 2. TC-U10: E-SITE missing site configuration detected BEFORE stopping CiRA CORE!
    cfg_path = site_root / "site-config.json"
    cfg_doc = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg_doc["site"] = "unknown-line-99"
    atomic_write_json(cfg_path, cfg_doc)
    ctrl_bad_site = UpdaterController(site_root, callbacks=fake_cira.callbacks())
    ctrl_bad_site.check_status(emit_check_report=False)
    res_site = ctrl_bad_site.execute_install()
    assert res_site["error"]["code"] == "E-SITE"
    assert fake_cira.stop_calls == 0
    cfg_doc["site"] = "plant-a-line-1"
    atomic_write_json(cfg_path, cfg_doc)

    # 3. TC-U11: E-START failure AFTER switching current -> auto-rollbacks to 0.1.0!
    call_counter = {"n": 0}
    orig_cb = fake_cira.callbacks()

    def _fail_first_start(cira_dir: Path, flow: Path, env: dict[str, str] | None = None) -> None:
        call_counter["n"] += 1
        if call_counter["n"] == 1:
            raise SiteError("E-START", "Broken flow in 0.2.0")
        orig_cb.start(cira_dir, flow, env)

    cb_fail_start = CiraCallbacks(
        get_build=orig_cb.get_build,
        is_running=orig_cb.is_running,
        start_roscore=orig_cb.start_roscore,
        start=_fail_first_start,
        stop=orig_cb.stop,
        wait_healthy=orig_cb.wait_healthy,
        wheel_installer=orig_cb.wheel_installer,
    )
    ctrl_start = UpdaterController(site_root, callbacks=cb_fail_start)
    ctrl_start.check_status(emit_check_report=False)
    res_start = ctrl_start.execute_install()
    assert res_start["state"] == "rolled_back"
    assert res_start["error"]["code"] == "E-START"
    assert res_start["current"] == "0.1.0"

    # 4. TC-U12: E-HEALTH timeout -> auto-rollbacks to 0.1.0!
    fake_cira.fail_health = True
    ctrl_health = UpdaterController(site_root, callbacks=fake_cira.callbacks(), health_timeout=0.5)
    ctrl_health.check_status(emit_check_report=False)
    res_health = ctrl_health.execute_install()
    assert res_health["state"] == "rolled_back"
    assert res_health["error"]["code"] == "E-HEALTH"
    assert res_health["current"] == "0.1.0"
    fake_cira.fail_health = False

    # 5. TC-U08: E-HASH tampered bundle in store -> aborted before stop, stays on 0.1.0
    stored_b020 = store_dir / "apps" / "box-inspect" / "bundles" / "box-inspect-0.2.0.tar.gz"
    tampered = bytearray(stored_b020.read_bytes())
    tampered[-2] ^= 0xAA
    stored_b020.write_bytes(bytes(tampered))
    ctrl_hash = UpdaterController(site_root, callbacks=fake_cira.callbacks())
    ctrl_hash.check_status(emit_check_report=False)
    res_hash = ctrl_hash.execute_install()
    assert res_hash["state"] == "failed"
    assert res_hash["error"]["code"] == "E-HASH"
    assert res_hash["current"] == "0.1.0"


def test_offline_file_install_pending_reports_and_crash_recovery_tc_u16_to_u24(
    sample_app_repo: Path, tmp_path: Path
) -> None:
    """TC-U16..U18, TC-U20, TC-U23: Offline file install, pending queue flush, crash recovery."""
    store_dir, site_root, fake_cira = _provision_store_and_site(sample_app_repo, tmp_path)

    bump_app_version(sample_app_repo, "box-inspect", "0.2.0")
    usb_bundle = build_bundle(app_dir=sample_app_repo, out_dir=tmp_path / "usb")

    # TC-U17: Bundle without .sha256 companion is rejected (422)
    bare_bundle = tmp_path / "bare.tar.gz"
    bare_bundle.write_bytes(usb_bundle.read_bytes())
    ctrl = UpdaterController(site_root, callbacks=fake_cira.callbacks())
    code_no_sha, _ = ctrl.validate_file_candidate(bare_bundle)
    assert code_no_sha == 422

    # Disconnect store -> TC-U04 & TC-U18: offline requires double confirmation (428 -> 202)
    cfg_path = site_root / "site-config.json"
    cfg_doc = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg_doc["store"] = str(tmp_path / "nonexistent-offline-store")
    atomic_write_json(cfg_path, cfg_doc)

    ctrl_offline = UpdaterController(site_root, callbacks=fake_cira.callbacks())
    st_off = ctrl_offline.check_status(emit_check_report=False)
    assert st_off["state"] == "offline"

    code_unconfirmed, _ = ctrl_offline.validate_file_candidate(usb_bundle, confirm_unverified=False)
    assert code_unconfirmed == 428

    code_confirmed, info = ctrl_offline.validate_file_candidate(usb_bundle, confirm_unverified=True)
    assert code_confirmed == 202
    assert info["channel_verified"] is False

    res_usb = ctrl_offline.execute_install(from_file=usb_bundle, channel_verified=False)
    assert res_usb["state"] == "success"
    assert res_usb["current"] == "0.2.0"

    # TC-U20: Report queued in reports-pending/ while offline, flushed on next online check!
    pending_files = list((site_root / "reports-pending").glob("*.json"))
    assert len(pending_files) >= 1
    rep_usb = json.loads(pending_files[-1].read_text(encoding="utf-8"))
    assert rep_usb["source"] == "file"
    assert rep_usb["channel_verified"] is False

    cfg_doc["store"] = str(store_dir)
    atomic_write_json(cfg_path, cfg_doc)
    ctrl_online = UpdaterController(site_root, callbacks=fake_cira.callbacks())
    ctrl_online.check_status(emit_check_report=True)
    assert list((site_root / "reports-pending").glob("*.json")) == []

    # TC-U23: Simulate power loss / process kill at pre-install, pre-switch, and post-switch!
    for interrupted_step in ("download", "install"):
        set_in_progress(site_root, "box-inspect", "install", "0.2.0", "0.3.0", interrupted_step)
        rec = ctrl_online.resume_interrupted()
        assert rec is not None
        assert load_state(site_root)["in_progress"] is None
        assert load_state(site_root)["current"] == "0.2.0"

    # Post-switch interruption where current == 0.2.0 and healthy -> marks completed!
    set_in_progress(site_root, "box-inspect", "install", "0.1.0", "0.2.0", "health")
    rec_post = ctrl_online.resume_interrupted()
    assert rec_post is not None and rec_post["recovered"] == "completed_healthy"
    assert load_state(site_root)["in_progress"] is None


def test_release_retention_and_security_defenses_tc_n05_n09_n11_n12_u05_p18(
    sample_app_repo: Path, tmp_path: Path
) -> None:
    """TC-N05 (keep >=3 releases), TC-N09 (403 auth), TC-N11 (zip-slip), TC-N12 (schema), TC-P18."""
    store_dir, site_root, fake_cira = _provision_store_and_site(sample_app_repo, tmp_path)

    # TC-N05: Install 5 releases total -> keeps >= 3 releases including current & previous
    for ver in ("0.2.0", "0.3.0", "0.4.0", "0.5.0"):
        bump_app_version(sample_app_repo, "box-inspect", ver)
        b_ver = build_bundle(app_dir=sample_app_repo, out_dir=tmp_path / f"d-{ver}")
        install_bundle(
            bundle_path=b_ver,
            root=site_root,
            site_name="plant-a-line-1",
            python_path=Path(sys.executable),
            cira_build="1.9.4@260516",
            wheel_installer=fake_cira.callbacks().wheel_installer,
        )

    remaining = sorted([p.name for p in (site_root / "releases").iterdir() if p.is_dir()])
    assert len(remaining) == 3
    assert "0.5.0" in remaining and "0.4.0" in remaining

    # TC-N11: Malicious tar.gz with '../escaped.txt' and symlink MUST be rejected!
    for bad_kind in ("traversal", "symlink"):
        evil_tar = tmp_path / f"evil-{bad_kind}.tar.gz"
        buf = io.BytesIO()
        with tarfile.open(mode="w:gz", fileobj=buf) as tf:
            if bad_kind == "traversal":
                data = b"pwned"
                ti = tarfile.TarInfo(name="../escaped.txt")
                ti.size = len(data)
                tf.addfile(ti, io.BytesIO(data))
            else:
                ti = tarfile.TarInfo(name="box-inspect-0.6.0/evil_link")
                ti.type = tarfile.SYMTYPE
                ti.linkname = "/etc/passwd"
                tf.addfile(ti)
        evil_tar.write_bytes(buf.getvalue())
        Path(f"{evil_tar}.sha256").write_text(f"{sha256_file(evil_tar)}  {evil_tar.name}\n")

        with pytest.raises(SiteError) as exc_info:
            install_bundle(
                bundle_path=evil_tar,
                root=site_root,
                site_name="plant-a-line-1",
                python_path=Path(sys.executable),
                cira_build="1.9.4@260516",
                wheel_installer=fake_cira.callbacks().wheel_installer,
            )
        assert exc_info.value.code == "E-HASH"
        assert not (site_root / "releases" / "escaped.txt").exists()

    # TC-N12: Forward compatibility — extra field in channel JSON succeeds; schema=2 stops cleanly
    ch_path = store_dir / "apps" / "box-inspect" / "channels" / "staging.json"
    ch_doc = json.loads(ch_path.read_text(encoding="utf-8"))
    ch_doc["future_optional_hint"] = "tolerated"
    atomic_write_json(ch_path, ch_doc)

    ctrl = UpdaterController(site_root, callbacks=fake_cira.callbacks())
    st_extra = ctrl.check_status(emit_check_report=False)
    assert st_extra["store_reachable"] is True

    ch_doc["schema"] = 2
    atomic_write_json(ch_path, ch_doc)
    st_new_schema = ctrl.check_status(emit_check_report=False)
    assert st_new_schema["state"] == "failed"
    assert st_new_schema["error"]["code"] == "E-SCHEMA"

    ch_doc["schema"] = 1
    atomic_write_json(ch_path, ch_doc)

    # TC-P18 (Updater E-SIGN): Enable signature requirement -> unsigned channel returns E-SIGN
    priv_hex, pub_hex = generate_keypair()
    keys_file = tmp_path / "trusted_keys.json"
    atomic_write_json(keys_file, {"schema": 1, "require_signature": True, "keys": {"k1": pub_hex}})
    ctrl_sig = UpdaterController(
        site_root, callbacks=fake_cira.callbacks(), trusted_keys_path=keys_file
    )
    st_unsig = ctrl_sig.check_status(emit_check_report=False)
    assert st_unsig["state"] == "failed"
    assert st_unsig["error"]["code"] == "E-SIGN"

    sign_artifact(ch_path, priv_hex, key_id="k1")
    st_signed = ctrl_sig.check_status(emit_check_report=False)
    assert st_signed["error"] is None

    # TC-N09 & TC-U05: Loopback HTTP Server rejects missing token, foreign Origin/Host,
    # and any payload body on /api/install
    server = UpdaterHttpServer(ctrl, port=0)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    base_url = f"http://127.0.0.1:{server.bound_port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        # 1) Missing token -> 403
        req_no_tok = urllib.request.Request(f"{base_url}/api/status")
        with pytest.raises(urllib.error.HTTPError) as http_err:
            opener.open(req_no_tok, timeout=3)
        assert http_err.value.code == 403

        # 2) Foreign Origin -> 403
        req_bad_origin = urllib.request.Request(
            f"{base_url}/api/status",
            headers={"X-Updater-Token": server.token, "Origin": "http://evil.example"},
        )
        with pytest.raises(urllib.error.HTTPError) as http_err2:
            opener.open(req_bad_origin, timeout=3)
        assert http_err2.value.code == 403

        # 3) Foreign Host -> 403
        req_bad_host = urllib.request.Request(
            f"{base_url}/api/status",
            headers={"X-Updater-Token": server.token, "Host": "evil.rebind.local"},
        )
        with pytest.raises(urllib.error.HTTPError) as http_err3:
            opener.open(req_bad_host, timeout=3)
        assert http_err3.value.code == 403

        # 4) Valid token & Host -> 200 with Cache-Control: no-store
        req_valid = urllib.request.Request(
            f"{base_url}/api/status",
            headers={"X-Updater-Token": server.token},
        )
        with opener.open(req_valid, timeout=3) as resp:
            assert resp.status == 200
            assert resp.headers.get("Cache-Control") == "no-store"

        # 5) TC-U05: POST /api/install with version payload rejected (400)
        req_version_body = urllib.request.Request(
            f"{base_url}/api/install",
            data=b'{"version":"0.1.0"}',
            headers={"X-Updater-Token": server.token, "Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as http_err4:
            opener.open(req_version_body, timeout=3)
        assert http_err4.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
