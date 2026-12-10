"""Unified Enterprise Application Backend (`portal/server.py`).

Combines Hub Read-Only Fleet/Lineage queries, Release Store channel promotion/rollback,
AI Governance dataset/model inspection (with real JPEG image serving), Site Operator
UpdaterController actions, and GitHub/Quality verification into one cohesive web app.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
SITE_ROOT = REPO_ROOT / "site"

for _p in (str(REPO_ROOT), str(SRC_ROOT), str(SITE_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ.setdefault("RHUB_PLATFORM_ROOT", str(REPO_ROOT))

from install import detect_drift, load_state  # noqa: E402
from update import UpdaterController  # noqa: E402

from hub.service.app import create_hub_app  # noqa: E402
from release_hub._io import parse_semver  # noqa: E402
from release_hub.datasets import dataset_verify  # noqa: E402
from release_hub.fleet import collect_fleet_overview, write_fleet_report  # noqa: E402
from release_hub.flowcheck import check_flows  # noqa: E402
from release_hub.models import model_check  # noqa: E402
from release_hub.schema import validate_file  # noqa: E402
from release_hub.store import publish_channel  # noqa: E402


def _git_repo_info(repo_dir: Path) -> dict[str, Any]:
    if not (repo_dir / ".git").is_dir():
        return {"exists": False, "path": str(repo_dir)}

    def _run(*args: str) -> str:
        return subprocess.run(
            ["git", *args],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()

    remotes_raw = _run("remote", "-v").splitlines()
    origin_url = ""
    for line in remotes_raw:
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "origin":
            origin_url = parts[1]
            break

    commits = []
    for line in _run("log", "-6", "--pretty=format:%h|%ad|%an|%s", "--date=short").splitlines():
        segs = line.split("|", 3)
        if len(segs) == 4:
            commits.append(
                {"hash": segs[0], "date": segs[1], "author": segs[2], "subject": segs[3]}
            )

    tags = [t for t in _run("tag", "--list").splitlines() if t.strip()]
    return {
        "exists": True,
        "path": str(repo_dir),
        "branch": _run("rev-parse", "--abbrev-ref", "HEAD"),
        "origin": origin_url,
        "tags": tags,
        "dirty": bool(_run("status", "--porcelain")),
        "commits": commits,
    }


def create_unified_portal_app(
    *,
    store_dir: Path,
    site_root: Path,
    app_repo: Path,
    dataset_store: Path,
    model_store: Path,
    app_name: str = "box-inspect",
) -> Starlette:
    """Create the single unified Starlette application serving all 6 native tabs."""
    ui_dir = (Path(__file__).resolve().parent / "ui").resolve()
    tokens_css = (REPO_ROOT / "design" / "tokens.css").resolve()
    db_path = REPO_ROOT / ".hub-live" / "portal-hub.sqlite3"
    fleet_file = store_dir / "fleet.html"
    priv_key_file = store_dir / ".keys" / "pipeline_ed25519.key"

    hub_asgi = create_hub_app(
        store_dir=store_dir,
        db_path=db_path,
        enable_background_loop=False,
    )
    hub_state = hub_asgi.hub_state

    updater_ctrl = UpdaterController(site_root)
    updater_ctrl.resume_interrupted()
    updater_ctrl.check_status(emit_check_report=False)

    bg_lock = threading.Lock()
    bg_job: dict[str, Any] = {"running": False, "action": None, "last_result": None}

    def _signing_hex() -> str | None:
        if priv_key_file.is_file():
            return priv_key_file.read_text(encoding="utf-8").strip()
        return None

    def _sync_store_views() -> None:
        hub_state.refresh()
        if (store_dir / "apps" / app_name).is_dir():
            write_fleet_report(store_dir=store_dir, app_name=app_name, out_file=fleet_file)

    async def serve_index(_request: Request) -> Response:
        return HTMLResponse(
            (ui_dir / "index.html").read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-store"},
        )

    async def serve_tokens(_request: Request) -> Response:
        return FileResponse(str(tokens_css), media_type="text/css")

    async def serve_asset(request: Request) -> Response:
        name = request.path_params["name"]
        target = (ui_dir / name).resolve()
        try:
            target.relative_to(ui_dir)
        except ValueError:
            return JSONResponse({"error": "invalid path"}, status_code=400)
        if not target.is_file():
            return JSONResponse({"error": "not found"}, status_code=404)
        return FileResponse(str(target), headers={"Cache-Control": "no-store"})

    async def serve_fleet_download(_request: Request) -> Response:
        _sync_store_views()
        if not fleet_file.is_file():
            return JSONResponse({"error": "fleet.html not generated yet"}, status_code=404)
        return FileResponse(
            str(fleet_file),
            media_type="text/html; charset=utf-8",
            filename="fleet.html",
        )

    async def serve_dataset_image(request: Request) -> Response:
        ds_name = request.path_params["name"]
        ds_ver = request.path_params["version"]
        img_name = request.path_params["filename"]
        img_dir = (dataset_store / ds_name / ds_ver / "images").resolve()
        candidate = (img_dir / img_name).resolve()
        try:
            candidate.relative_to(img_dir)
        except ValueError:
            return JSONResponse({"error": "invalid image path"}, status_code=400)
        if not candidate.is_file():
            return JSONResponse({"error": "image not found"}, status_code=404)
        return FileResponse(str(candidate))

    async def api_full_state(_request: Request) -> Response:
        """Return consolidated real-time data across all 6 application domains."""
        hub_state.refresh()
        overview = collect_fleet_overview(store_dir=store_dir, app_name=app_name)

        # Releases + channel history
        releases_list: list[dict[str, Any]] = []
        with hub_state.lock:
            rel_rows = hub_state.conn.execute(
                "SELECT version, manifest_sha256, built_at, git_commit, cira_core_builds, "
                "golden_result, pipeline_run, manifest_json "
                "FROM releases WHERE app = ?",
                (app_name,),
            ).fetchall()
            ch_rows = hub_state.conn.execute(
                "SELECT channel, version, previous, published_at, published_by, "
                "pipeline_run, notes FROM channels WHERE app = ?",
                (app_name,),
            ).fetchall()

        site_ver_counts: dict[str, int] = {}
        for s in overview["sites"]:
            cv = s.get("current_version")
            if cv:
                site_ver_counts[cv] = site_ver_counts.get(cv, 0) + 1

        ch_by_ver: dict[str, list[str]] = {}
        channels_detail: dict[str, Any] = {}
        for cr in ch_rows:
            d = dict(cr)
            d["rollback"] = False
            ch_file = store_dir / "apps" / app_name / "channels" / f"{d['channel']}.json"
            if ch_file.is_file():
                raw_ch = json.loads(ch_file.read_text(encoding="utf-8"))
                d["signature"] = raw_ch.get("signature")
                d["rollback"] = bool(raw_ch.get("rollback", False))
            channels_detail[d["channel"]] = d
            ch_by_ver.setdefault(d["version"], []).append(d["channel"])

        for rr in sorted(rel_rows, key=lambda r: parse_semver(r["version"]), reverse=True):
            manifest_obj = json.loads(rr["manifest_json"]) if rr["manifest_json"] else {}
            golden_obj = json.loads(rr["golden_result"]) if rr["golden_result"] else {}
            b_file = (
                store_dir
                / "apps"
                / app_name
                / "bundles"
                / f"{app_name}-{rr['version']}.tar.gz.sig"
            )
            releases_list.append(
                {
                    "version": rr["version"],
                    "sha256": rr["manifest_sha256"],
                    "built_at": rr["built_at"],
                    "git_commit": rr["git_commit"],
                    "cira_core_builds": json.loads(rr["cira_core_builds"] or "[]"),
                    "golden_accuracy": golden_obj.get("accuracy"),
                    "pipeline_run": rr["pipeline_run"],
                    "channels": sorted(ch_by_ver.get(rr["version"], [])),
                    "sites_using": site_ver_counts.get(rr["version"], 0),
                    "models": manifest_obj.get("models", []),
                    "signed": b_file.is_file(),
                }
            )

        # Channel history
        channel_history: list[dict[str, Any]] = []
        hist_root = store_dir / "apps" / app_name / "channels" / "history"
        if hist_root.is_dir():
            for hf in sorted(hist_root.rglob("*.json"), reverse=True)[:20]:
                try:
                    hd = json.loads(hf.read_text(encoding="utf-8"))
                    channel_history.append(
                        {
                            "file": hf.name,
                            "channel": hd.get("channel"),
                            "version": hd.get("version"),
                            "previous": hd.get("previous"),
                            "published_by": hd.get("published_by"),
                            "published_at": hd.get("published_at"),
                            "rollback": bool(hd.get("rollback", False)),
                            "notes": hd.get("notes"),
                        }
                    )
                except Exception:
                    pass

        # Models & full lineage + Datasets with preview image filenames
        models_list: list[dict[str, Any]] = []
        with hub_state.lock:
            m_rows = hub_state.conn.execute(
                "SELECT name, version, card FROM models WHERE app = ? ORDER BY name, version DESC",
                (app_name,),
            ).fetchall()
            for mr in m_rows:
                card = json.loads(mr["card"])
                rm_rows = hub_state.conn.execute(
                    "SELECT version FROM release_models "
                    "WHERE app = ? AND model = ? AND model_version = ?",
                    (app_name, mr["name"], mr["version"]),
                ).fetchall()
                rel_vers = sorted([r["version"] for r in rm_rows], key=parse_semver, reverse=True)
                using_sites = sorted(
                    [
                        s["site"]
                        for s in overview["sites"]
                        if s.get("current_version") in set(rel_vers)
                    ]
                )
                card["lineage"] = {"releases": rel_vers, "sites": using_sites}
                models_list.append(card)

        datasets_list: list[dict[str, Any]] = []
        if dataset_store.is_dir():
            for mf in sorted(dataset_store.rglob("manifest.json")):
                try:
                    m_doc = json.loads(mf.read_text(encoding="utf-8"))
                    imgs_dir = mf.parent / "images"
                    sample_imgs = (
                        sorted([p.name for p in imgs_dir.glob("*.jpg")])[:8]
                        if imgs_dir.is_dir()
                        else []
                    )
                    datasets_list.append(
                        {
                            "name": m_doc.get("name"),
                            "version": str(m_doc.get("version")),
                            "purpose": m_doc.get("purpose"),
                            "created_at": m_doc.get("created_at"),
                            "created_by": m_doc.get("created_by"),
                            "labeled_by": m_doc.get("labeled_by"),
                            "sites": m_doc.get("sites", []),
                            "counts": m_doc.get("counts", {}),
                            "contains_people": m_doc.get("contains_people", False),
                            "sample_images": sample_imgs,
                        }
                    )
                except Exception:
                    pass

        # Reports / Events across all sites
        with hub_state.lock:
            ev_rows = hub_state.conn.execute(
                "SELECT raw FROM events WHERE app = ? "
                "ORDER BY finished_at DESC, path DESC LIMIT 100",
                (app_name,),
            ).fetchall()
        events_list = [json.loads(er["raw"]) for er in ev_rows]

        # Site Operator live status (`C:\release-hub`)
        hb_doc = None
        hb_path = site_root / "heartbeat.json"
        if hb_path.is_file():
            try:
                hb_doc = json.loads(hb_path.read_text(encoding="utf-8"))
            except Exception:
                hb_doc = None

        site_payload = updater_ctrl.status_payload()
        site_state_file = load_state(site_root, default_app=app_name)
        drift_files = detect_drift(site_root)

        return JSONResponse(
            {
                "app": app_name,
                "paths": {
                    "store": str(store_dir),
                    "site_root": str(site_root),
                    "app_repo": str(app_repo),
                    "dataset_store": str(dataset_store),
                    "model_store": str(model_store),
                },
                "overview": overview,
                "channels": channels_detail,
                "channel_history": channel_history,
                "releases": releases_list,
                "models": models_list,
                "datasets": datasets_list,
                "events": events_list,
                "operator": {
                    "status": site_payload,
                    "state_history": site_state_file.get("history", [])[-10:],
                    "heartbeat": hb_doc,
                    "drift": drift_files,
                    "job": dict(bg_job),
                },
                "git": {
                    "platform": _git_repo_info(REPO_ROOT),
                    "application": _git_repo_info(app_repo),
                },
            },
            headers={"Cache-Control": "no-store"},
        )

    async def api_publish_channel(request: Request) -> Response:
        body = await request.json()
        channel = str(body.get("channel", "")).strip()
        version = str(body.get("version", "")).strip()
        published_by = str(body.get("published_by", "")).strip() or "qa.lead.approver"
        notes = str(body.get("notes", "")).strip() or None
        is_rollback = bool(body.get("rollback", False))

        try:
            publish_channel(
                store_dir=store_dir,
                app_name=app_name,
                channel=channel,
                version=version,
                published_by=published_by,
                pipeline_run=f"https://github.com/moschino678/{app_name}/actions",
                notes=notes,
                rollback=is_rollback,
                signing_key_hex=_signing_hex(),
                key_id="cira-pipeline-2026",
            )
            updater_ctrl.check_status(emit_check_report=False)
            _sync_store_views()
            return JSONResponse(
                {
                    "ok": True,
                    "message": (
                        f"ประกาศรุ่น {version} ลงกลุ่ม {channel} พร้อมลายเซ็น Ed25519 สำเร็จ"
                    ),
                }
            )
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def api_operator_action(request: Request) -> Response:
        body = await request.json()
        act = str(body.get("action", "")).strip()

        if act == "check":
            st = updater_ctrl.check_status(emit_check_report=True)
            _sync_store_views()
            return JSONResponse(
                {
                    "ok": True,
                    "message": f"ตรวจสถานะและส่งรายงานเรียบร้อย (สถานะ: {st['state']})",
                    "status": st,
                }
            )

        if act == "install_file_validate":
            file_str = str(body.get("file_path", "")).strip().strip('"')
            confirm = bool(body.get("confirm_unverified", False))
            code, payload = updater_ctrl.validate_file_candidate(
                Path(file_str), confirm_unverified=confirm
            )
            return JSONResponse({"ok": code in {200, 202}, "http_code": code, **payload})

        if act in {"install", "rollback", "install_file"}:
            with bg_lock:
                if bg_job["running"] or updater_ctrl.is_busy():
                    return JSONResponse(
                        {"ok": False, "error": "เครื่องหน้างานกำลังดำเนินการอัปเดตอยู่"},
                        status_code=409,
                    )
                bg_job["running"] = True
                bg_job["action"] = act

            file_arg = (
                Path(str(body.get("file_path", "")).strip().strip('"'))
                if act == "install_file"
                else None
            )

            def _worker() -> None:
                try:
                    if act == "rollback":
                        res = updater_ctrl.execute_rollback()
                    elif act == "install_file" and file_arg is not None:
                        res = updater_ctrl.execute_install(
                            from_file=file_arg,
                            channel_verified=updater_ctrl.store_reachable,
                        )
                    else:
                        updater_ctrl.check_status(emit_check_report=False)
                        res = updater_ctrl.execute_install()
                    _sync_store_views()
                    with bg_lock:
                        bg_job["last_result"] = res
                finally:
                    with bg_lock:
                        bg_job["running"] = False
                        bg_job["action"] = None

            threading.Thread(target=_worker, daemon=True).start()
            return JSONResponse(
                {"ok": True, "started": act, "message": "เริ่มดำเนินการที่เครื่องหน้างานแล้ว"}
            )

        return JSONResponse({"ok": False, "error": f"ไม่รู้จักคำสั่ง {act}"}, status_code=400)

    async def api_verify_suite(request: Request) -> Response:
        body = await request.json()
        kind = str(body.get("kind", "all"))
        results: dict[str, Any] = {}

        if kind in {"all", "ruff"}:
            proc = subprocess.run(
                [sys.executable, "-m", "ruff", "check", "."],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            results["ruff"] = {
                "passed": proc.returncode == 0,
                "output": (proc.stdout + proc.stderr).strip() or "All checks passed!",
            }

        if kind in {"all", "schemas"}:
            validated = []
            for ex in sorted((REPO_ROOT / "schemas" / "examples").glob("*.json")):
                validate_file(ex, ex.stem)
                validated.append(ex.name)
            results["schemas"] = {"passed": True, "count": len(validated), "files": validated}

        if kind in {"all", "governance"}:
            flows_checked = check_flows(app_repo / "flows")
            cards_checked = model_check(
                app_dir=app_repo, model_store=model_store, dataset_store=dataset_store
            )
            ds_checked = dataset_verify(app_dir=app_repo, dataset_store=dataset_store)
            results["governance"] = {
                "passed": True,
                "flows": [p.name for p in flows_checked],
                "model_cards": cards_checked,
                "datasets_verified": ds_checked,
            }

        all_ok = all(v.get("passed", False) for v in results.values())
        return JSONResponse({"ok": all_ok, "results": results})

    async def api_github_push(request: Request) -> Response:
        body = await request.json()
        platform_url = str(body.get("platform_url", "")).strip()
        app_url = str(body.get("app_url", "")).strip()
        if not platform_url:
            return JSONResponse(
                {"ok": False, "error": "กรุณาระบุ Platform GitHub URL"},
                status_code=400,
            )

        cmd = [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(REPO_ROOT / "tools" / "connect_github.ps1"),
            "-PlatformRepoUrl",
            platform_url,
        ]
        if app_url:
            cmd.extend(["-AppRepoUrl", app_url])

        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return JSONResponse(
            {
                "ok": proc.returncode == 0,
                "returncode": proc.returncode,
                "output": (proc.stdout + "\n" + proc.stderr).strip(),
            }
        )

    return Starlette(
        routes=[
            Route("/", serve_index, methods=["GET"]),
            Route("/tokens.css", serve_tokens, methods=["GET"]),
            Route("/assets/{name}", serve_asset, methods=["GET"]),
            Route("/download/fleet.html", serve_fleet_download, methods=["GET"]),
            Route(
                "/dataset-images/{name}/{version}/{filename}",
                serve_dataset_image,
                methods=["GET"],
            ),
            Route("/api/portal/state", api_full_state, methods=["GET"]),
            Route("/api/portal/channels/publish", api_publish_channel, methods=["POST"]),
            Route("/api/portal/operator/action", api_operator_action, methods=["POST"]),
            Route("/api/portal/verify", api_verify_suite, methods=["POST"]),
            Route("/api/portal/github/push", api_github_push, methods=["POST"]),
        ]
    )
