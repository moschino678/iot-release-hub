"""QA test suite for Hub Admin Control Center, UI offline compliance, and installer readiness."""

from __future__ import annotations

import base64
import json
from pathlib import Path

from hub.service.app import create_hub_app
from hub.service.config import hash_password, load_config
from release_hub._io import platform_root
from release_hub.bundle import build_bundle
from release_hub.store import publish_bundle, publish_channel
from tests.conftest import bump_app_version
from tests.unit.test_hub_and_fleet import AsgiClient


def _auth_header(username: str, password: str) -> dict[str, str]:
    tok = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
    return {"Authorization": f"Basic {tok}"}


def test_qa_admin_user_crud_settings_and_rbac_guard(tmp_path: Path) -> None:
    """QA-5: Admin can manage users/settings/rescan; non-admin gets 403; self-delete blocked."""
    store = tmp_path / "store"
    store.mkdir()
    cfg_path = tmp_path / "hub-config.json"

    users = {
        "admin": {"password": hash_password("adm-pass"), "role": "admin", "sites": []},
        "sup1": {"password": hash_password("sup-pass"), "role": "supervisor", "sites": []},
    }
    hub_app = create_hub_app(
        store_dir=store,
        db_path=tmp_path / "hub.sqlite3",
        enable_background_loop=False,
        auth_users=users,
        enable_admin_actions=True,
        config_path=cfg_path,
    )

    h_admin = _auth_header("admin", "adm-pass")
    h_sup = _auth_header("sup1", "sup-pass")

    with AsgiClient(hub_app) as client:
        # Non-admin must be blocked with 403 on all /api/admin/* endpoints
        assert client.get("/api/admin/users", headers=h_sup).status_code == 403
        r_sup_post = client.request(
            "POST", "/api/admin/rescan", body=b"{}", headers=h_sup
        )
        assert r_sup_post.status_code == 403
        me_sup = client.get("/api/me", headers=h_sup).json()
        assert me_sup["admin_actions_enabled"] is False

        # Admin sees admin_actions_enabled=True and can create a new site_owner user
        me_adm = client.get("/api/me", headers=h_admin).json()
        assert me_adm["admin_actions_enabled"] is True

        create_body = json.dumps(
            {
                "username": "owner_b",
                "password": "owner-pass",
                "role": "site_owner",
                "sites": "plant-b-line-1",
            }
        ).encode("utf-8")
        r_create = client.request("POST", "/api/admin/users", body=create_body, headers=h_admin)
        assert r_create.status_code == 200
        assert r_create.json()["username"] == "owner_b"

        # New user can immediately authenticate and sees role=site_owner
        me_new = client.get("/api/me", headers=_auth_header("owner_b", "owner-pass")).json()
        assert me_new["role"] == "site_owner"
        assert me_new["allowed_sites"] == ["plant-b-line-1"]

        # Admin cannot delete themselves (400)
        r_self_del = client.request("DELETE", "/api/admin/users/admin", headers=h_admin)
        assert r_self_del.status_code == 400

        # Admin can delete owner_b (200)
        r_del = client.request("DELETE", "/api/admin/users/owner_b", headers=h_admin)
        assert r_del.status_code == 200

        # Admin can update settings and trigger rescan
        set_body = json.dumps({"silent_after_days": 10, "ingest_interval_sec": 30}).encode("utf-8")
        r_set = client.request("POST", "/api/admin/settings", body=set_body, headers=h_admin)
        assert r_set.status_code == 200
        assert r_set.json()["silent_after_days"] == 10

        r_rescan = client.request("POST", "/api/admin/rescan", body=b"{}", headers=h_admin)
        assert r_rescan.status_code == 200
        assert r_rescan.json()["ok"] is True

    # Config persisted to disk
    saved = load_config(cfg_path)
    assert saved.silent_after_days == 10
    assert "owner_b" not in saved.users


def test_qa_admin_channel_promote_and_rollback(sample_app_repo: Path, tmp_path: Path) -> None:
    """QA-5: Admin UI API can promote and rollback channel pointers in Release Store."""
    store = tmp_path / "store"
    b1 = build_bundle(app_dir=sample_app_repo, out_dir=tmp_path / "d1")
    publish_bundle(bundle_path=b1, store_dir=store)
    publish_channel(
        store_dir=store, app_name="box-inspect", channel="pilot", version="0.1.0"
    )

    bump_app_version(sample_app_repo, "box-inspect", "0.2.0")
    b2 = build_bundle(app_dir=sample_app_repo, out_dir=tmp_path / "d2")
    publish_bundle(bundle_path=b2, store_dir=store)

    users = {"admin": {"password": hash_password("p1"), "role": "admin", "sites": []}}
    hub_app = create_hub_app(
        store_dir=store,
        db_path=tmp_path / "hub.sqlite3",
        enable_background_loop=False,
        auth_users=users,
        enable_admin_actions=True,
    )
    h_admin = _auth_header("admin", "p1")

    with AsgiClient(hub_app) as client:
        # Promote pilot -> 0.2.0
        pub_body = json.dumps(
            {
                "app": "box-inspect",
                "channel": "pilot",
                "version": "0.2.0",
                "notes": "QA promote 0.2.0",
                "rollback": False,
            }
        ).encode("utf-8")
        r_pub = client.request(
            "POST", "/api/admin/channels/publish", body=pub_body, headers=h_admin
        )
        assert r_pub.status_code == 200
        assert r_pub.json()["version"] == "0.2.0"

        # Downgrade without rollback=true must be rejected (400)
        bad_down = json.dumps(
            {
                "app": "box-inspect",
                "channel": "pilot",
                "version": "0.1.0",
                "rollback": False,
            }
        ).encode("utf-8")
        r_bad = client.request(
            "POST", "/api/admin/channels/publish", body=bad_down, headers=h_admin
        )
        assert r_bad.status_code == 400

        # Downgrade WITH rollback=true succeeds (200)
        good_rb = json.dumps(
            {
                "app": "box-inspect",
                "channel": "pilot",
                "version": "0.1.0",
                "notes": "QA rollback 0.1.0",
                "rollback": True,
            }
        ).encode("utf-8")
        r_rb = client.request(
            "POST", "/api/admin/channels/publish", body=good_rb, headers=h_admin
        )
        assert r_rb.status_code == 200
        assert r_rb.json()["version"] == "0.1.0"


def test_qa_hub_ui_offline_and_installers_present() -> None:
    """QA-7: Hub UI has zero external CDN URLs and all deployment installers exist."""
    root = platform_root()
    for asset in ("index.html", "app.css", "app.js"):
        text = (root / "hub" / "ui" / asset).read_text(encoding="utf-8")
        assert "fonts.googleapis.com" not in text
        assert "cdn.jsdelivr.net" not in text
        assert "unpkg.com" not in text

    required_scripts = (
        "installers/install_hub_service.ps1",
        "installers/install_site_machine.ps1",
        "installers/install_build_machine.ps1",
        "installers/setup_github_runner.ps1",
        "tools/setup_store_acl.ps1",
        "tools/check_docs.py",
        "tools/release_real_version.py",
    )
    for rel in required_scripts:
        assert (root / rel).is_file(), f"Missing production script: {rel}"
