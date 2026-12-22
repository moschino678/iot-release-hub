"""Unit, system, security, and scale tests for Fleet Report and Phase 2 Hub Service."""

from __future__ import annotations

import asyncio
import base64
import datetime as dt
import json
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hub.service.app import create_hub_app
from release_hub._io import atomic_write_json
from release_hub.bundle import build_bundle
from release_hub.datasets import dataset_add
from release_hub.fleet import collect_fleet_overview, write_fleet_report
from release_hub.models import model_add, model_capture
from release_hub.store import publish_bundle, publish_channel
from tests.conftest import git_commit_all


@dataclass
class _AsgiResponse:
    status_code: int
    headers: dict[str, str]
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))


class AsgiClient:
    """Lightweight pure-asyncio ASGI test client (no httpx/httpx2 dependency required)."""

    def __init__(self, app: Any) -> None:
        self.app = app

    def __enter__(self) -> AsgiClient:
        return self

    def __exit__(self, *_args: object) -> None:
        state = getattr(self.app, "hub_state", None)
        if state is not None:
            state.close()

    def get(self, url: str, headers: dict[str, str] | None = None) -> _AsgiResponse:
        return self.request("GET", url, headers=headers)

    def request(
        self,
        method: str,
        url: str,
        body: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> _AsgiResponse:
        parsed = urllib.parse.urlsplit(url)
        raw_headers = [(b"host", b"hub.local")]
        for hk, hv in (headers or {}).items():
            raw_headers.append((hk.lower().encode("latin-1"), hv.encode("latin-1")))
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": parsed.path or "/",
            "raw_path": (parsed.path or "/").encode("ascii"),
            "query_string": parsed.query.encode("ascii"),
            "headers": raw_headers,
            "client": ("127.0.0.1", 50000),
            "server": ("hub.local", 80),
        }
        sent_req = False
        status_code = 500
        resp_headers: dict[str, str] = {}
        chunks: list[bytes] = []

        async def _receive() -> dict[str, Any]:
            nonlocal sent_req
            if not sent_req:
                sent_req = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.disconnect"}

        async def _send(message: dict[str, Any]) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                for k, v in message.get("headers", []):
                    resp_headers[k.decode("latin-1").lower()] = v.decode("latin-1")
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        asyncio.run(self.app(scope, _receive, _send))
        return _AsgiResponse(status_code=status_code, headers=resp_headers, body=b"".join(chunks))


def _make_report(
    *,
    report_id: str,
    app: str = "box-inspect",
    site: str,
    channel: str = "production",
    action: str = "install",
    result: str = "success",
    from_ver: str | None = "0.1.0",
    to_ver: str | None = "0.2.0",
    curr_ver: str | None = "0.2.0",
    restart_required: bool = False,
    finished_at: str = "2026-12-05T10:00:00Z",
) -> dict[str, object]:
    return {
        "schema": 1,
        "report_id": report_id,
        "app": app,
        "site": site,
        "channel": channel,
        "action": action,
        "result": result,
        "from_version": from_ver,
        "to_version": to_ver,
        "current_version": curr_ver,
        "cira_core_build": "1.9.4@260516",
        "source": "store",
        "channel_verified": True,
        "restart_required": restart_required,
        "started_at": finished_at,
        "finished_at": finished_at,
        "windows_user": "PLANT\\op1",
        "failed_step": "health" if result in {"failed", "rolled_back"} else None,
        "error_code": "E-HEALTH" if result in {"failed", "rolled_back"} else None,
        "drift": [],
    }


def test_fleet_status_computation_ordering_and_offline_html_tc_h01_h02_h03(
    tmp_path: Path,
) -> None:
    """TC-H01..H03: Compute all 5 statuses in priority order and generate offline fleet.html."""
    store = tmp_path / "store"
    app_dir = store / "apps" / "box-inspect"
    atomic_write_json(
        app_dir / "sites.json",
        {
            "schema": 1,
            "app": "box-inspect",
            "updated_at": "2026-12-05T12:00:00Z",
            "sites": [
                {"site": "site-current", "channel": "production", "owner": "a"},
                {"site": "site-update", "channel": "production", "owner": "b"},
                {"site": "site-restart", "channel": "production", "owner": "c"},
                {"site": "site-failed", "channel": "production", "owner": "d"},
                {"site": "site-silent", "channel": "production", "owner": "e"},
            ],
        },
    )
    atomic_write_json(
        app_dir / "channels" / "production.json",
        {
            "schema": 1,
            "app": "box-inspect",
            "channel": "production",
            "version": "0.2.0",
            "bundle": "bundles/box-inspect-0.2.0.tar.gz",
            "sha256": "a" * 64,
            "previous": "0.1.0",
            "published_at": "2026-12-05T08:00:00Z",
            "published_by": "approver",
            "rollback": False,
        },
    )

    ref_now = dt.datetime(2026, 12, 6, 0, 0, 0, tzinfo=dt.timezone.utc)
    atomic_write_json(
        store / "reports" / "site-current" / "20261205T100000Z-install.json",
        _make_report(report_id="r1", site="site-current", to_ver="0.2.0", curr_ver="0.2.0"),
    )
    atomic_write_json(
        store / "reports" / "site-update" / "20261205T100000Z-install.json",
        _make_report(report_id="r2", site="site-update", to_ver="0.1.0", curr_ver="0.1.0"),
    )
    atomic_write_json(
        store / "reports" / "site-restart" / "20261205T100000Z-check.json",
        _make_report(
            report_id="r3",
            site="site-restart",
            action="check",
            to_ver="0.2.0",
            curr_ver="0.2.0",
            restart_required=True,
        ),
    )
    atomic_write_json(
        store / "reports" / "site-failed" / "20261205T100000Z-install.json",
        _make_report(
            report_id="r4",
            site="site-failed",
            result="rolled_back",
            to_ver="0.2.0",
            curr_ver="0.1.0",
        ),
    )
    # site-silent has zero reports -> silent

    overview = collect_fleet_overview(store_dir=store, app_name="box-inspect", now=ref_now)
    statuses = [s["status"] for s in overview["sites"]]
    assert statuses == ["failed", "silent", "restart_required", "update_available", "current"]

    fleet_html = tmp_path / "fleet.html"
    write_fleet_report(store_dir=store, app_name="box-inspect", out_file=fleet_html)
    html_text = fleet_html.read_text(encoding="utf-8")
    assert "site-current" in html_text
    assert "site-silent" in html_text
    assert "https://" not in html_text and "http://" not in html_text
    assert "<script" not in html_text


def test_hub_api_readonly_rebuild_fault_tolerance_and_lineage_tc_h04_to_h10_tc_g11(
    sample_app_repo: Path, tmp_path: Path
) -> None:
    """TC-H04..H07, TC-H10, TC-G11: Read-only 405, DB rebuild, bad report tolerance, lineage."""
    store = tmp_path / "store"
    ds_store = tmp_path / "ds-store"
    m_store = tmp_path / "m-store"

    # Register dataset + approved model card in sample_app_repo so release has full AI lineage
    ds_src = tmp_path / "ds_src"
    (ds_src / "images").mkdir(parents=True)
    (ds_src / "labels").mkdir(parents=True)
    (ds_src / "images" / "a.jpg").write_bytes(b"img-bytes-1")
    (ds_src / "labels" / "box.gt").write_text(
        json.dumps(
            [
                {
                    "filename": "a.jpg",
                    "obj_array": [{"bbox": "1,1,9,9", "label": "box", "label_index": 1}],
                }
            ]
        ),
        encoding="utf-8",
    )
    dataset_add(
        app_dir=sample_app_repo,
        source_dir=ds_src,
        dataset_store=ds_store,
        name="box-detect",
        purpose="train",
    )

    data_gen = tmp_path / "dg"
    (data_gen / "img").mkdir(parents=True)
    (data_gen / "img" / "a.jpg").write_bytes(b"img-bytes-1")
    (data_gen / "train.cfg").write_text("[net]\nwidth=416\n", encoding="utf-8")
    (data_gen / "obj.names").write_text("box\n", encoding="utf-8")

    exp_dir = m_store / "shapes-1"
    exp_dir.mkdir(parents=True)
    (exp_dir / "train.weights").write_bytes(b"weights")
    (exp_dir / "obj.names").write_text("box\n", encoding="utf-8")

    card_path = model_capture(
        app_dir=sample_app_repo,
        data_gen_dir=data_gen,
        export_dir=exp_dir,
        dataset_store=ds_store,
        name="shapes",
        version="1",
        dataset_name="box-detect",
        dataset_version="1",
        trained_by="trainer.one",
    )
    card_doc = json.loads(card_path.read_text(encoding="utf-8"))
    card_doc["status"] = "approved"
    card_doc["approved_by"] = "approver.two"
    card_doc["approved_at"] = "2026-12-01"
    atomic_write_json(card_path, card_doc)
    model_add(app_dir=sample_app_repo, model_dir=exp_dir, model_store=m_store)
    git_commit_all(sample_app_repo, "Add model shapes-1 and dataset box-detect@1")

    bundle = build_bundle(
        app_dir=sample_app_repo,
        out_dir=tmp_path / "dist",
        model_store=m_store,
        pipeline_run="https://github.com/org/box-inspect/actions/runs/77",
    )
    publish_bundle(bundle_path=bundle, store_dir=store)
    publish_channel(
        store_dir=store,
        app_name="box-inspect",
        channel="staging",
        version="0.1.0",
        published_by="approver.two",
        pipeline_run="https://github.com/org/box-inspect/actions/runs/77",
    )

    # TC-H04: Write 3 events (2 installs + 1 rollback) AND 1 corrupted non-JSON file (TC-H10)
    # Use timestamps relative to current UTC time so reports stay within silent_after_days=7.
    now_utc = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    ts1 = (now_utc - dt.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    id1 = (now_utc - dt.timedelta(days=3)).strftime("%Y%m%dT%H%M%SZ") + "-install"
    ts2 = (now_utc - dt.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    id2 = (now_utc - dt.timedelta(days=2)).strftime("%Y%m%dT%H%M%SZ") + "-rollback"
    ts3 = (now_utc - dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    id3 = (now_utc - dt.timedelta(days=1)).strftime("%Y%m%dT%H%M%SZ") + "-install"

    rep_dir = store / "reports" / "plant-a-line-1"
    atomic_write_json(
        rep_dir / f"{id1}.json",
        _make_report(
            report_id=id1,
            site="plant-a-line-1",
            channel="staging",
            action="install",
            from_ver=None,
            to_ver="0.0.9",
            curr_ver="0.0.9",
            finished_at=ts1,
        ),
    )
    atomic_write_json(
        rep_dir / f"{id2}.json",
        _make_report(
            report_id=id2,
            site="plant-a-line-1",
            channel="staging",
            action="rollback",
            from_ver="0.0.9",
            to_ver="0.0.8",
            curr_ver="0.0.8",
            finished_at=ts2,
        ),
    )
    atomic_write_json(
        rep_dir / f"{id3}.json",
        _make_report(
            report_id=id3,
            site="plant-a-line-1",
            channel="staging",
            action="install",
            from_ver="0.0.8",
            to_ver="0.1.0",
            curr_ver="0.1.0",
            finished_at=ts3,
        ),
    )
    (rep_dir / "corrupted-broken.json").write_text("{not-valid-json", encoding="utf-8")

    db_file = tmp_path / "hub.sqlite3"
    hub_app = create_hub_app(store_dir=store, db_path=db_file, enable_background_loop=False)

    with AsgiClient(hub_app) as client:
        # TC-H10: Corrupted report recorded in ingest_errors while valid reports succeed
        health = client.get("/api/health").json()
        assert health["status"] == "ok"
        assert health["ingest_errors"] == 1

        apps_res = client.get("/api/apps").json()
        assert apps_res["apps"] == [{"name": "box-inspect", "sites": 1, "latest_version": "0.1.0"}]

        ov_first = client.get("/api/apps/box-inspect/overview").json()
        assert ov_first["counts"]["current"] == 1

        # TC-H04: Site event history returns all 3 events newest-to-oldest
        site_ev = client.get("/api/apps/box-inspect/sites/plant-a-line-1/events").json()
        assert len(site_ev["events"]) == 3
        assert [e["action"] for e in site_ev["events"]] == ["install", "rollback", "install"]

        # TC-H05: Releases list shows sites_using=1 and pipeline_run link
        rels = client.get("/api/apps/box-inspect/releases").json()["releases"]
        assert len(rels) == 1
        assert rels[0]["sites_using"] == 1
        assert "runs/77" in rels[0]["pipeline_run"]

        # TC-G11: Full lineage from active site -> release -> model -> dataset -> trainer/approver
        m_detail = client.get("/api/apps/box-inspect/models/shapes/1").json()
        assert m_detail["training"]["trained_by"] == "trainer.one"
        assert m_detail["approved_by"] == "approver.two"
        assert m_detail["lineage"]["sites"] == ["plant-a-line-1"]
        assert m_detail["lineage"]["releases"] == ["0.1.0"]
        assert m_detail["lineage"]["dataset"]["name"] == "box-detect"
        assert m_detail["lineage"]["dataset"]["images"] == 1

        # TC-H06: Read-only enforcement — POST, PUT, DELETE, PATCH return 405 on every endpoint!
        for method in ("POST", "PUT", "DELETE", "PATCH"):
            for endpoint in ("/api/apps", "/api/apps/box-inspect/overview", "/api/health"):
                r = client.request(method, endpoint)
                assert r.status_code == 405
                assert r.json()["error"]["code"] == "method_not_allowed"

    # TC-H07 (NFR-15): Delete SQLite DB file completely and start new Hub -> identical overview!
    db_file.unlink()
    assert not db_file.exists()
    rebuilt_app = create_hub_app(store_dir=store, db_path=db_file, enable_background_loop=False)
    with AsgiClient(rebuilt_app) as client2:
        ov_rebuilt = client2.get("/api/apps/box-inspect/overview").json()
        assert ov_rebuilt["counts"] == ov_first["counts"]
        assert ov_rebuilt["sites"] == ov_first["sites"]


def test_scale_50_sites_5_applications_tc_n13(tmp_path: Path) -> None:
    """TC-N13 (NFR-16): 50 sites across 5 applications ingest and query in < 3 seconds."""
    store = tmp_path / "scale-store"
    for app_idx in range(1, 6):
        app_name = f"factory-app-{app_idx}"
        app_dir = store / "apps" / app_name
        sites = [
            {"site": f"app{app_idx}-site-{s_idx:02d}", "channel": "production", "owner": "ops"}
            for s_idx in range(1, 11)
        ]
        atomic_write_json(
            app_dir / "sites.json",
            {"schema": 1, "app": app_name, "updated_at": "2026-12-05T00:00:00Z", "sites": sites},
        )
        atomic_write_json(
            app_dir / "channels" / "production.json",
            {
                "schema": 1,
                "app": app_name,
                "channel": "production",
                "version": "1.0.0",
                "bundle": f"bundles/{app_name}-1.0.0.tar.gz",
                "sha256": "b" * 64,
                "previous": None,
                "published_at": "2026-12-05T00:00:00Z",
                "published_by": "approver",
                "rollback": False,
            },
        )
        recent_ts = (
            dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2)
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        recent_id = recent_ts.replace("-", "").replace(":", "") + "-install"
        for s in sites:
            atomic_write_json(
                store / "reports" / s["site"] / f"{recent_id}.json",
                _make_report(
                    report_id=recent_id,
                    app=app_name,
                    site=s["site"],
                    to_ver="1.0.0",
                    curr_ver="1.0.0",
                    finished_at=recent_ts,
                ),
            )

    t0 = time.monotonic()
    hub_app = create_hub_app(
        store_dir=store, db_path=tmp_path / "scale.sqlite3", enable_background_loop=False
    )
    with AsgiClient(hub_app) as client:
        apps = client.get("/api/apps").json()["apps"]
        assert len(apps) == 5
        for a in apps:
            ov = client.get(f"/api/apps/{a['name']}/overview").json()
            assert ov["counts"]["total"] == 10
    elapsed = time.monotonic() - t0
    assert elapsed < 3.0


def test_hub_basic_auth_and_config_roundtrip(tmp_path: Path) -> None:
    """Hub config persistence, PBKDF2-SHA256 verification, and HTTP Basic Auth guard."""
    from hub.service.config import HubConfig, hash_password, load_config, save_config

    store = tmp_path / "auth-store"
    store.mkdir()
    cfg_path = tmp_path / "hub-config.json"
    cfg = HubConfig(
        store=store,
        db=tmp_path / "hub.sqlite3",
        port=8088,
        users={"supervisor": hash_password("s3cr3t-pass")},
    )
    save_config(cfg, cfg_path)
    loaded = load_config(cfg_path)
    assert loaded.port == 8088
    assert loaded.auth_enabled is True

    hub_app = create_hub_app(
        store_dir=loaded.store,
        db_path=loaded.db,
        enable_background_loop=False,
        auth_users=loaded.users,
    )
    with AsgiClient(hub_app) as client:
        # /api/health stays open for monitoring probes
        assert client.get("/api/health").status_code == 200
        # Protected endpoints require valid Basic Auth
        r_no_auth = client.get("/api/apps")
        assert r_no_auth.status_code == 401
        assert "Basic" in r_no_auth.headers.get("www-authenticate", "")

        bad_tok = base64.b64encode(b"supervisor:wrong").decode("ascii")
        r_bad = client.get("/api/apps", headers={"Authorization": f"Basic {bad_tok}"})
        assert r_bad.status_code == 401

        good_tok = base64.b64encode(b"supervisor:s3cr3t-pass").decode("ascii")
        r_good = client.get("/api/apps", headers={"Authorization": f"Basic {good_tok}"})
        assert r_good.status_code == 200
        me = client.get("/api/me", headers={"Authorization": f"Basic {good_tok}"}).json()
        assert me["username"] == "supervisor"
        assert me["role"] == "admin"


def test_hub_rbac_roles_and_site_scoping(tmp_path: Path) -> None:
    """RBAC enforces per-role API access and site_owner/operator site scoping."""
    from hub.service.config import hash_password

    store = tmp_path / "rbac-store"
    app_dir = store / "apps" / "box-inspect"
    atomic_write_json(
        app_dir / "sites.json",
        {
            "schema": 1,
            "app": "box-inspect",
            "updated_at": "2026-12-20T00:00:00Z",
            "sites": [
                {"site": "plant-a-line-1", "channel": "pilot", "owner": "owner-a"},
                {"site": "plant-b-line-1", "channel": "production", "owner": "owner-b"},
            ],
        },
    )
    users = {
        "owner_a": {
            "password": hash_password("pw-a"),
            "role": "site_owner",
            "sites": ["plant-a-line-1"],
        },
        "op_1": {
            "password": hash_password("pw-op"),
            "role": "operator",
            "sites": ["plant-a-line-1"],
        },
    }
    hub_app = create_hub_app(
        store_dir=store,
        db_path=tmp_path / "rbac.sqlite3",
        enable_background_loop=False,
        auth_users=users,
    )
    tok_owner = base64.b64encode(b"owner_a:pw-a").decode("ascii")
    tok_op = base64.b64encode(b"op_1:pw-op").decode("ascii")
    h_owner = {"Authorization": f"Basic {tok_owner}"}
    h_op = {"Authorization": f"Basic {tok_op}"}

    with AsgiClient(hub_app) as client:
        ov_owner = client.get("/api/apps/box-inspect/overview", headers=h_owner).json()
        assert [s["site"] for s in ov_owner["sites"]] == ["plant-a-line-1"]
        assert ov_owner["counts"]["total"] == 1
        r_other = client.get("/api/apps/box-inspect/sites/plant-b-line-1", headers=h_owner)
        assert r_other.status_code == 403
        assert client.get("/api/apps/box-inspect/models", headers=h_owner).status_code == 403
        assert client.get("/api/apps/box-inspect/releases", headers=h_owner).status_code == 403
        assert client.get("/api/apps/box-inspect/events", headers=h_owner).status_code == 200

        assert client.get("/api/apps/box-inspect/events", headers=h_op).status_code == 403
        r_own = client.get("/api/apps/box-inspect/sites/plant-a-line-1", headers=h_op)
        assert r_own.status_code == 200


