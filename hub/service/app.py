"""Read-only ASGI / Starlette service for Release Hub Phase 2 (RH-DES-004, RH-DES-006)."""

from __future__ import annotations

import asyncio
import base64
import datetime as dt
import json
import os
import sqlite3
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from hub.service.config import (
    ROLE_LABELS_TH,
    VALID_ROLES,
    HubConfig,
    UserAccount,
    hash_password,
    load_config,
    normalize_users,
    save_config,
    verify_password,
)
from hub.service.db import connect_db
from hub.service.ingest import ingest_store
from release_hub._io import (
    VALID_CHANNELS,
    ReleaseHubError,
    atomic_write_json,
    parse_semver,
    utc_now_iso,
)
from release_hub.fleet import STATUS_SORT_ORDER, compute_site_status
from release_hub.store import publish_channel


class HubState:
    """Thread-safe holder for SQLite connection, store path, and background ingest loop."""

    def __init__(
        self,
        store_dir: Path,
        db_path: Path,
        *,
        silent_after_days: int = 7,
        stale_after_days: int = 14,
        ingest_interval_sec: float = 60.0,
    ) -> None:
        self.store_dir = store_dir
        self.db_path = db_path
        self.silent_after_days = silent_after_days
        self.stale_after_days = stale_after_days
        self.ingest_interval_sec = ingest_interval_sec
        self.lock = threading.RLock()
        self.conn: sqlite3.Connection = connect_db(db_path)
        self.ui_dir = (Path(__file__).resolve().parents[1] / "ui").resolve()

    def refresh(self) -> dict[str, Any]:
        with self.lock:
            return ingest_store(self.conn, self.store_dir)

    def close(self) -> None:
        with self.lock:
            self.conn.close()


def _error_response(status: int, code: str, message: str, stale: bool = False) -> JSONResponse:
    headers = {"Cache-Control": "no-store"}
    if stale:
        headers["X-Data-Stale"] = "true"
    return JSONResponse(
        {"error": {"code": code, "message": message}},
        status_code=status,
        headers=headers,
    )


def _json_ok(payload: Any, stale: bool = False) -> JSONResponse:
    headers = {"Cache-Control": "no-store"}
    if stale:
        headers["X-Data-Stale"] = "true"
    return JSONResponse(payload, status_code=200, headers=headers)


def _parse_pagination(request: Request) -> tuple[int, int] | JSONResponse:
    raw_limit = request.query_params.get("limit", "50")
    raw_cursor = request.query_params.get("cursor", "0")
    try:
        limit = int(raw_limit)
        offset = int(raw_cursor) if raw_cursor else 0
    except ValueError:
        return _error_response(400, "bad_request", "limit and cursor must be integers")
    if limit < 1 or limit > 500 or offset < 0:
        return _error_response(400, "bad_request", "limit must be 1..500 and cursor >= 0")
    return limit, offset


def _is_store_reachable(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT value FROM meta WHERE key = 'store_reachable'").fetchone()
    return bool(row and row["value"] == "true")


def _compute_app_overview_from_db(
    conn: sqlite3.Connection,
    app_name: str,
    silent_after_days: int,
    now: dt.datetime | None = None,
) -> dict[str, Any] | None:
    app_row = conn.execute("SELECT name FROM apps WHERE name = ?", (app_name,)).fetchone()
    if app_row is None:
        return None

    site_rows_db = conn.execute(
        "SELECT site, channel, owner, description FROM sites WHERE app = ? ORDER BY site",
        (app_name,),
    ).fetchall()

    ch_rows_db = conn.execute(
        "SELECT channel, version, previous, published_at, published_by, pipeline_run, notes "
        "FROM channels WHERE app = ?",
        (app_name,),
    ).fetchall()
    channels_map = {r["channel"]: dict(r) for r in ch_rows_db}

    counts = {
        "total": len(site_rows_db),
        "current": 0,
        "update_available": 0,
        "restart_required": 0,
        "failed": 0,
        "silent": 0,
    }
    ch_site_counts: dict[str, int] = {c: 0 for c in VALID_CHANNELS}
    computed_sites: list[dict[str, Any]] = []

    for s_row in site_rows_db:
        site_id = s_row["site"]
        ch_name = s_row["channel"]
        ch_site_counts[ch_name] = ch_site_counts.get(ch_name, 0) + 1
        target_ver = channels_map.get(ch_name, {}).get("version")

        ev_rows = conn.execute(
            "SELECT raw FROM events WHERE app = ? AND site = ? ORDER BY finished_at ASC",
            (app_name, site_id),
        ).fetchall()
        reports = [json.loads(r["raw"]) for r in ev_rows]

        st_info = compute_site_status(
            reports=reports,
            target_version=target_ver,
            silent_after_days=silent_after_days,
            now=now,
        )
        status = st_info["status"]
        counts[status] += 1

        computed_sites.append(
            {
                "site": site_id,
                "channel": ch_name,
                "current_version": st_info["current_version"],
                "target_version": target_ver,
                "status": status,
                "last_report_at": st_info["last_report_at"],
                "owner": s_row["owner"],
                "description": s_row["description"],
                "cira_core_build": st_info["cira_core_build"],
                "drift": st_info["drift"],
            }
        )

    computed_sites.sort(key=lambda r: (STATUS_SORT_ORDER.get(r["status"], 99), r["site"]))

    channels_out: list[dict[str, Any]] = []
    for ch_name in VALID_CHANNELS:
        ch_doc = channels_map.get(ch_name)
        if ch_doc:
            channels_out.append(
                {
                    "channel": ch_name,
                    "version": ch_doc["version"],
                    "sites": ch_site_counts.get(ch_name, 0),
                    "published_at": ch_doc["published_at"],
                    "published_by": ch_doc["published_by"],
                }
            )
        elif ch_site_counts.get(ch_name, 0) > 0:
            channels_out.append(
                {
                    "channel": ch_name,
                    "version": None,
                    "sites": ch_site_counts[ch_name],
                    "published_at": None,
                    "published_by": None,
                }
            )

    return {
        "generated_at": utc_now_iso(),
        "counts": counts,
        "channels": channels_out,
        "sites": computed_sites,
    }


def create_hub_app(
    store_dir: Path | None = None,
    db_path: Path | None = None,
    *,
    silent_after_days: int = 7,
    ingest_interval_sec: float = 60.0,
    enable_background_loop: bool = True,
    auth_users: dict[str, Any] | None = None,
    enable_admin_actions: bool = False,
    config_path: Path | None = None,
) -> Starlette:
    """Create the read-only Hub ASGI application."""
    resolved_store = store_dir or Path(os.environ.get("RHUB_STORE", "./store"))
    resolved_db = db_path or Path(os.environ.get("RHUB_HUB_DB", "./hub-cache.sqlite3"))

    state = HubState(
        store_dir=resolved_store,
        db_path=resolved_db,
        silent_after_days=silent_after_days,
        ingest_interval_sec=ingest_interval_sec,
    )
    state.refresh()

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        task: asyncio.Task[None] | None = None
        if enable_background_loop and ingest_interval_sec > 0:

            async def _periodic() -> None:
                while True:
                    await asyncio.sleep(ingest_interval_sec)
                    state.refresh()

            task = asyncio.create_task(_periodic())
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
            state.close()

    users_map = normalize_users(auth_users)
    anon_admin = UserAccount(username="guest", password_hash="", role="admin")

    def _current_user(request: Request) -> UserAccount:
        return request.scope.get("hub_user") or anon_admin

    def _forbid(msg: str) -> JSONResponse:
        return _error_response(403, "forbidden", msg)

    async def api_me(request: Request) -> Response:
        user = _current_user(request)
        payload = user.to_public_dict(auth_enabled=bool(users_map))
        payload["admin_actions_enabled"] = bool(enable_admin_actions and user.role == "admin")
        return _json_ok(payload)

    async def api_me_profile(request: Request) -> Response:
        if not enable_admin_actions:
            return _error_response(405, "method_not_allowed", "Profile updates are disabled")
        user = _current_user(request)
        try:
            body = await request.json()
        except Exception:
            return _error_response(400, "bad_request", "Invalid JSON payload")
        new_pwd = str(body.get("new_password", "")).strip()
        if not new_pwd or len(new_pwd) < 4:
            return _error_response(400, "bad_request", "รหัสผ่านใหม่ต้องมีอย่างน้อย 4 ตัวอักษร")
        if user.username in users_map:
            users_map[user.username].password_hash = hash_password(new_pwd)
            if config_path is not None:
                cfg_obj = (
                    load_config(config_path)
                    if config_path.is_file()
                    else HubConfig(store=state.store_dir, db=state.db_path)
                )
                cfg_obj.users = dict(users_map)
                try:
                    save_config(cfg_obj, config_path)
                except OSError:
                    pass
        return _json_ok({"ok": True, "username": user.username})

    async def api_admin_sites_upsert(request: Request) -> Response:
        _, err = _require_admin(request)
        if err is not None:
            return err
        try:
            body = await request.json()
        except Exception:
            return _error_response(400, "bad_request", "Invalid JSON payload")
        app_name = str(body.get("app", "")).strip()
        site_id = str(body.get("site", "")).strip()
        channel = str(body.get("channel", "production")).strip()
        owner = str(body.get("owner", "")).strip()
        desc = str(body.get("description", "")).strip()
        if not app_name or not site_id or channel not in VALID_CHANNELS:
            return _error_response(400, "bad_request", "กรุณาระบุ app, site และ channel ให้ครบถ้วน")

        sites_file = state.store_dir / "apps" / app_name / "sites.json"
        if sites_file.is_file():
            doc = json.loads(sites_file.read_text(encoding="utf-8-sig"))
        else:
            doc = {"schema": 1, "app": app_name, "updated_at": utc_now_iso(), "sites": []}

        sites_list = [s for s in (doc.get("sites") or []) if s.get("site") != site_id]
        sites_list.append(
            {
                "site": site_id,
                "channel": channel,
                "owner": owner,
                "description": desc,
            }
        )
        sites_list.sort(key=lambda x: str(x.get("site", "")))
        doc["sites"] = sites_list
        doc["updated_at"] = utc_now_iso()
        atomic_write_json(sites_file, doc)
        state.refresh()
        return _json_ok({"ok": True, "site": site_id, "channel": channel})

    async def api_admin_sites_delete(request: Request) -> Response:
        _, err = _require_admin(request)
        if err is not None:
            return err
        app_name = request.path_params["app"]
        site_id = request.path_params["site"]
        sites_file = state.store_dir / "apps" / app_name / "sites.json"
        if not sites_file.is_file():
            return _error_response(404, "not_found", "ไม่พบไฟล์ sites.json")
        doc = json.loads(sites_file.read_text(encoding="utf-8-sig"))
        doc["sites"] = [s for s in (doc.get("sites") or []) if s.get("site") != site_id]
        doc["updated_at"] = utc_now_iso()
        atomic_write_json(sites_file, doc)
        with state.lock:
            state.conn.execute("DELETE FROM sites WHERE app = ? AND site = ?", (app_name, site_id))
            state.conn.commit()
        state.refresh()
        return _json_ok({"ok": True, "deleted": site_id})

    def _require_admin(request: Request) -> tuple[UserAccount | None, JSONResponse | None]:
        if not enable_admin_actions:
            return None, _error_response(405, "method_not_allowed", "Admin actions are disabled")
        user = _current_user(request)
        if user.role != "admin":
            return None, _forbid("เฉพาะผู้ดูแลระบบ (Admin) เท่านั้นที่สามารถแก้ไขการตั้งค่าได้")
        return user, None

    async def api_admin_users_list(request: Request) -> Response:
        _, err = _require_admin(request)
        if err is not None:
            return err
        items = [
            {
                "username": acc.username,
                "role": acc.role,
                "label_th": ROLE_LABELS_TH.get(acc.role, acc.role),
                "sites": acc.sites,
            }
            for acc in sorted(users_map.values(), key=lambda a: a.username)
        ]
        return _json_ok({"users": items, "roles": list(VALID_ROLES)})

    async def api_admin_users_upsert(request: Request) -> Response:
        _, err = _require_admin(request)
        if err is not None:
            return err
        try:
            body = await request.json()
        except Exception:
            return _error_response(400, "bad_request", "Invalid JSON payload")
        uname = str(body.get("username", "")).strip()
        role = str(body.get("role", "operator")).strip()
        raw_pwd = str(body.get("password", "")).strip()
        raw_sites = body.get("sites") or []
        if isinstance(raw_sites, str):
            sites = [s.strip() for s in raw_sites.split(",") if s.strip()]
        else:
            sites = [str(s).strip() for s in raw_sites if str(s).strip()]

        if not uname:
            return _error_response(400, "bad_request", "กรุณาระบุชื่อผู้ใช้ (username)")
        if role not in VALID_ROLES:
            return _error_response(400, "bad_request", f"Invalid role '{role}'")

        existing = users_map.get(uname)
        if raw_pwd:
            pwd_hash = hash_password(raw_pwd)
        elif existing is not None:
            pwd_hash = existing.password_hash
        else:
            return _error_response(400, "bad_request", "กรุณาระบุรหัสผ่านสำหรับผู้ใช้ใหม่")

        users_map[uname] = UserAccount(
            username=uname, password_hash=pwd_hash, role=role, sites=sites
        )
        if config_path is not None:
            cfg_obj = load_config(config_path) if config_path.is_file() else HubConfig(
                store=state.store_dir, db=state.db_path
            )
            cfg_obj.users = dict(users_map)
            try:
                save_config(cfg_obj, config_path)
            except OSError:
                pass
        return _json_ok({"ok": True, "username": uname, "role": role, "sites": sites})

    async def api_admin_users_delete(request: Request) -> Response:
        actor, err = _require_admin(request)
        if err is not None or actor is None:
            return err or _forbid("Forbidden")
        target_user = request.path_params["username"]
        if target_user == actor.username:
            return _error_response(400, "bad_request", "ไม่สามารถลบบัญชีของตัวเองที่กำลังใช้งานอยู่ได้")
        if target_user not in users_map:
            return _error_response(404, "not_found", f"ไม่พบผู้ใช้ '{target_user}'")
        del users_map[target_user]
        if config_path is not None and config_path.is_file():
            cfg_obj = load_config(config_path)
            cfg_obj.users = dict(users_map)
            try:
                save_config(cfg_obj, config_path)
            except OSError:
                pass
        return _json_ok({"ok": True, "deleted": target_user})

    async def api_admin_publish_channel(request: Request) -> Response:
        actor, err = _require_admin(request)
        if err is not None or actor is None:
            return err or _forbid("Forbidden")
        try:
            body = await request.json()
        except Exception:
            return _error_response(400, "bad_request", "Invalid JSON payload")
        app_name = str(body.get("app", "")).strip()
        channel = str(body.get("channel", "")).strip()
        version = str(body.get("version", "")).strip()
        notes = str(body.get("notes", "")).strip()
        rollback = bool(body.get("rollback", False))
        if not app_name or channel not in VALID_CHANNELS or not version:
            return _error_response(400, "bad_request", "กรุณาระบุ app, channel และ version ให้ครบถ้วน")

        key_file = state.store_dir / ".keys" / "pipeline_ed25519.key"
        priv_hex = key_file.read_text(encoding="utf-8").strip() if key_file.is_file() else None
        try:
            ch_file = publish_channel(
                store_dir=state.store_dir,
                app_name=app_name,
                channel=channel,
                version=version,
                published_by=actor.username,
                notes=notes or f"ประกาศผ่าน Hub Admin โดย {actor.username}",
                rollback=rollback,
                signing_key_hex=priv_hex,
                key_id="cira-pipeline-2026",
            )
            state.refresh()
        except ReleaseHubError as exc:
            return _error_response(400, "publish_failed", str(exc))
        return _json_ok({"ok": True, "channel": channel, "version": version, "file": str(ch_file)})

    async def api_admin_settings(request: Request) -> Response:
        _, err = _require_admin(request)
        if err is not None:
            return err
        if request.method == "GET":
            return _json_ok(
                {
                    "silent_after_days": state.silent_after_days,
                    "ingest_interval_sec": state.ingest_interval_sec,
                    "store": str(state.store_dir),
                }
            )
        try:
            body = await request.json()
        except Exception:
            return _error_response(400, "bad_request", "Invalid JSON payload")
        if "silent_after_days" in body:
            state.silent_after_days = max(1, int(body["silent_after_days"]))
        if "ingest_interval_sec" in body:
            state.ingest_interval_sec = max(5.0, float(body["ingest_interval_sec"]))
        if config_path is not None and config_path.is_file():
            cfg_obj = load_config(config_path)
            cfg_obj.silent_after_days = state.silent_after_days
            cfg_obj.ingest_interval_sec = state.ingest_interval_sec
            try:
                save_config(cfg_obj, config_path)
            except OSError:
                pass
        return _json_ok(
            {
                "ok": True,
                "silent_after_days": state.silent_after_days,
                "ingest_interval_sec": state.ingest_interval_sec,
            }
        )

    async def api_admin_rescan(request: Request) -> Response:
        _, err = _require_admin(request)
        if err is not None:
            return err
        summary = state.refresh()
        return _json_ok({"ok": True, "summary": summary})

    async def api_health(_request: Request) -> Response:
        with state.lock:
            reachable = state.store_dir.is_dir()
            if reachable != _is_store_reachable(state.conn):
                state.refresh()
            last_row = state.conn.execute(
                "SELECT value FROM meta WHERE key = 'last_ingest_at'"
            ).fetchone()
            err_cnt = int(
                state.conn.execute("SELECT COUNT(*) AS cnt FROM ingest_errors").fetchone()["cnt"]
            )
            return _json_ok(
                {
                    "status": "ok" if reachable else "degraded",
                    "last_ingest_at": last_row["value"] if last_row else None,
                    "ingest_errors": err_cnt,
                    "store_reachable": reachable,
                },
                stale=not reachable,
            )

    async def api_apps(_request: Request) -> Response:
        with state.lock:
            state.refresh()
            reachable = _is_store_reachable(state.conn)
            app_rows = state.conn.execute("SELECT name FROM apps ORDER BY name").fetchall()
            if not reachable and not app_rows:
                return _error_response(
                    503, "store_unreachable", "Release Store is unreachable", stale=True
                )

            apps_list = []
            for row in app_rows:
                a_name = row["name"]
                s_cnt = int(
                    state.conn.execute(
                        "SELECT COUNT(*) AS cnt FROM sites WHERE app = ?", (a_name,)
                    ).fetchone()["cnt"]
                )
                rel_rows = state.conn.execute(
                    "SELECT version FROM releases WHERE app = ?", (a_name,)
                ).fetchall()
                versions = [r["version"] for r in rel_rows]
                latest_ver = max(versions, key=parse_semver) if versions else None
                apps_list.append({"name": a_name, "sites": s_cnt, "latest_version": latest_ver})
            return _json_ok({"apps": apps_list}, stale=not reachable)

    async def api_overview(request: Request) -> Response:
        user = _current_user(request)
        if not user.has_permission("overview"):
            return _forbid("บทบาทของคุณไม่มีสิทธิ์ดูภาพรวมจุดติดตั้ง")
        app_name = request.path_params["app"]
        with state.lock:
            state.refresh()
            reachable = _is_store_reachable(state.conn)
            overview = _compute_app_overview_from_db(state.conn, app_name, state.silent_after_days)
            if overview is None:
                if not reachable:
                    return _error_response(
                        503, "store_unreachable", "Release Store is unreachable", stale=True
                    )
                return _error_response(404, "not_found", f"application '{app_name}' not found")

            visible_sites = [s for s in overview["sites"] if user.can_access_site(s["site"])]
            counts = {
                "total": len(visible_sites),
                "current": 0,
                "update_available": 0,
                "restart_required": 0,
                "failed": 0,
                "silent": 0,
            }
            for s in visible_sites:
                counts[s["status"]] = counts.get(s["status"], 0) + 1

            # Strip extended fields not in overview item contract while keeping drift flag
            slim_sites = [
                {
                    "site": s["site"],
                    "channel": s["channel"],
                    "current_version": s["current_version"],
                    "target_version": s["target_version"],
                    "status": s["status"],
                    "last_report_at": s["last_report_at"],
                    "owner": s["owner"],
                    "has_drift": bool(s["drift"]),
                }
                for s in visible_sites
            ]
            return _json_ok(
                {
                    "generated_at": overview["generated_at"],
                    "counts": counts,
                    "channels": overview["channels"],
                    "sites": slim_sites,
                },
                stale=not reachable,
            )

    async def api_site_detail(request: Request) -> Response:
        user = _current_user(request)
        app_name = request.path_params["app"]
        site_id = request.path_params["site"]
        if not user.has_permission("sites") or not user.can_access_site(site_id):
            return _forbid(f"บทบาทของคุณไม่มีสิทธิ์ดูข้อมูลจุดติดตั้ง '{site_id}'")
        with state.lock:
            state.refresh()
            reachable = _is_store_reachable(state.conn)
            overview = _compute_app_overview_from_db(state.conn, app_name, state.silent_after_days)
            if overview is None:
                return _error_response(
                    404, "not_found", "application not found", stale=not reachable
                )

            matched = next((s for s in overview["sites"] if s["site"] == site_id), None)
            if matched is None:
                return _error_response(404, "not_found", "site not found", stale=not reachable)

            ev_rows = state.conn.execute(
                "SELECT raw FROM events WHERE app = ? AND site = ? "
                "ORDER BY finished_at DESC LIMIT 20",
                (app_name, site_id),
            ).fetchall()
            events = [json.loads(r["raw"]) for r in ev_rows]

            detail = dict(matched)
            detail["events"] = events
            return _json_ok(detail, stale=not reachable)

    async def api_site_events(request: Request) -> Response:
        user = _current_user(request)
        site_id = request.path_params["site"]
        if not user.has_permission("sites") or not user.can_access_site(site_id):
            return _forbid(f"บทบาทของคุณไม่มีสิทธิ์ดูประวัติจุดติดตั้ง '{site_id}'")
        pag = _parse_pagination(request)
        if isinstance(pag, JSONResponse):
            return pag
        limit, offset = pag
        app_name = request.path_params["app"]

        with state.lock:
            state.refresh()
            reachable = _is_store_reachable(state.conn)
            site_exists = state.conn.execute(
                "SELECT 1 FROM sites WHERE app = ? AND site = ?", (app_name, site_id)
            ).fetchone()
            ev_exists = state.conn.execute(
                "SELECT 1 FROM events WHERE app = ? AND site = ? LIMIT 1", (app_name, site_id)
            ).fetchone()
            if not site_exists and not ev_exists:
                return _error_response(404, "not_found", "site not found", stale=not reachable)

            rows = state.conn.execute(
                "SELECT raw FROM events WHERE app = ? AND site = ? "
                "ORDER BY finished_at DESC LIMIT ? OFFSET ?",
                (app_name, site_id, limit + 1, offset),
            ).fetchall()
            has_more = len(rows) > limit
            items = [json.loads(r["raw"]) for r in rows[:limit]]
            next_cursor = str(offset + limit) if has_more else None
            return _json_ok({"events": items, "next_cursor": next_cursor}, stale=not reachable)

    async def api_app_events(request: Request) -> Response:
        user = _current_user(request)
        if not user.has_permission("events"):
            return _forbid("บทบาทของคุณไม่มีสิทธิ์ดูประวัติเหตุการณ์ทั้งหมด")
        pag = _parse_pagination(request)
        if isinstance(pag, JSONResponse):
            return pag
        limit, offset = pag
        app_name = request.path_params["app"]

        clauses = ["app = ?"]
        params: list[Any] = [app_name]
        if user.sites:
            placeholders = ",".join("?" for _ in user.sites)
            clauses.append(f"site IN ({placeholders})")
            params.extend(user.sites)

        for col, q_param in (
            ("site", "site"),
            ("action", "action"),
            ("result", "result"),
        ):
            val = request.query_params.get(q_param)
            if val:
                clauses.append(f"{col} = ?")
                params.append(val)

        since = request.query_params.get("since")
        if since:
            clauses.append("finished_at >= ?")
            params.append(since)
        until = request.query_params.get("until")
        if until:
            clauses.append("finished_at <= ?")
            params.append(until)

        where_sql = " AND ".join(clauses)
        params.extend([limit + 1, offset])

        with state.lock:
            state.refresh()
            reachable = _is_store_reachable(state.conn)
            rows = state.conn.execute(
                f"SELECT raw FROM events WHERE {where_sql} "
                "ORDER BY finished_at DESC LIMIT ? OFFSET ?",
                tuple(params),
            ).fetchall()
            has_more = len(rows) > limit
            items = [json.loads(r["raw"]) for r in rows[:limit]]
            next_cursor = str(offset + limit) if has_more else None
            return _json_ok({"events": items, "next_cursor": next_cursor}, stale=not reachable)

    async def api_releases(request: Request) -> Response:
        if not _current_user(request).has_permission("releases"):
            return _forbid("บทบาทของคุณไม่มีสิทธิ์ดูรายการรุ่นทั้งหมด")
        app_name = request.path_params["app"]
        with state.lock:
            state.refresh()
            reachable = _is_store_reachable(state.conn)
            overview = _compute_app_overview_from_db(state.conn, app_name, state.silent_after_days)
            if overview is None:
                return _error_response(
                    404, "not_found", "application not found", stale=not reachable
                )

            sites_by_ver: dict[str, list[str]] = {}
            for s in overview["sites"]:
                cver = s["current_version"]
                if cver:
                    sites_by_ver.setdefault(cver, []).append(s["site"])

            ch_rows = state.conn.execute(
                "SELECT channel, version, pipeline_run FROM channels WHERE app = ?",
                (app_name,),
            ).fetchall()
            channels_by_ver: dict[str, list[str]] = {}
            pipe_by_ver: dict[str, str | None] = {}
            for cr in ch_rows:
                channels_by_ver.setdefault(cr["version"], []).append(cr["channel"])
                if cr["pipeline_run"]:
                    pipe_by_ver[cr["version"]] = cr["pipeline_run"]

            rel_rows = state.conn.execute(
                "SELECT version, built_at, git_commit, golden_result, pipeline_run "
                "FROM releases WHERE app = ?",
                (app_name,),
            ).fetchall()

            sorted_rels = sorted(rel_rows, key=lambda r: parse_semver(r["version"]), reverse=True)
            out_list = []
            for r in sorted_rels:
                ver = r["version"]
                golden = json.loads(r["golden_result"]) if r["golden_result"] else None
                out_list.append(
                    {
                        "version": ver,
                        "built_at": r["built_at"],
                        "git_commit": r["git_commit"],
                        "golden_result": golden,
                        "sites_using": len(sites_by_ver.get(ver, [])),
                        "channels": sorted(channels_by_ver.get(ver, [])),
                        "pipeline_run": r["pipeline_run"] or pipe_by_ver.get(ver),
                    }
                )
            return _json_ok({"releases": out_list}, stale=not reachable)

    async def api_release_detail(request: Request) -> Response:
        if not _current_user(request).has_permission("releases"):
            return _forbid("บทบาทของคุณไม่มีสิทธิ์ดูรายละเอียดรุ่น")
        app_name = request.path_params["app"]
        version = request.path_params["version"]
        with state.lock:
            state.refresh()
            reachable = _is_store_reachable(state.conn)
            row = state.conn.execute(
                "SELECT manifest_json FROM releases WHERE app = ? AND version = ?",
                (app_name, version),
            ).fetchone()
            if row is None:
                return _error_response(404, "not_found", "release not found", stale=not reachable)

            manifest = json.loads(row["manifest_json"])
            manifest.pop("files", None)

            overview = _compute_app_overview_from_db(state.conn, app_name, state.silent_after_days)
            using_sites = [
                s["site"]
                for s in (overview["sites"] if overview else [])
                if s["current_version"] == version
            ]

            enriched_models = []
            for m in manifest.get("models") or []:
                m_row = state.conn.execute(
                    "SELECT status, risk_level FROM models "
                    "WHERE app = ? AND name = ? AND version = ?",
                    (app_name, m["name"], str(m["version"])),
                ).fetchone()
                enriched_models.append(
                    {
                        "name": m["name"],
                        "version": str(m["version"]),
                        "card_sha256": m.get("card_sha256"),
                        "status": m_row["status"] if m_row else "unknown",
                        "risk_level": m_row["risk_level"] if m_row else None,
                    }
                )

            manifest["sites_using"] = sorted(using_sites)
            manifest["models"] = enriched_models
            return _json_ok(manifest, stale=not reachable)

    async def api_models(request: Request) -> Response:
        if not _current_user(request).has_permission("models"):
            return _forbid("บทบาทของคุณไม่มีสิทธิ์ดูทะเบียน Model และ Dataset")
        app_name = request.path_params["app"]
        with state.lock:
            state.refresh()
            reachable = _is_store_reachable(state.conn)
            overview = _compute_app_overview_from_db(state.conn, app_name, state.silent_after_days)
            if overview is None:
                return _error_response(
                    404, "not_found", "application not found", stale=not reachable
                )

            sites_by_ver: dict[str, set[str]] = {}
            for s in overview["sites"]:
                if s["current_version"]:
                    sites_by_ver.setdefault(s["current_version"], set()).add(s["site"])

            m_rows = state.conn.execute(
                "SELECT name, version, status, risk_level, card FROM models "
                "WHERE app = ? ORDER BY name, CAST(version AS INTEGER) DESC",
                (app_name,),
            ).fetchall()

            models_out = []
            for r in m_rows:
                card = json.loads(r["card"])
                rel_rows = state.conn.execute(
                    "SELECT version FROM release_models "
                    "WHERE app = ? AND model = ? AND model_version = ?",
                    (app_name, r["name"], r["version"]),
                ).fetchall()
                active_sites: set[str] = set()
                for rr in rel_rows:
                    active_sites.update(sites_by_ver.get(rr["version"], set()))

                ds_info = card.get("training", {}).get("dataset", {})
                acc = card.get("evaluation", {}).get("result", {}).get("accuracy")
                models_out.append(
                    {
                        "name": r["name"],
                        "version": r["version"],
                        "status": r["status"],
                        "risk_level": r["risk_level"],
                        "dataset": {
                            "name": ds_info.get("name"),
                            "version": ds_info.get("version"),
                        },
                        "accuracy": acc,
                        "sites_using": len(active_sites),
                    }
                )
            return _json_ok({"models": models_out}, stale=not reachable)

    async def api_model_detail(request: Request) -> Response:
        if not _current_user(request).has_permission("models"):
            return _forbid("บทบาทของคุณไม่มีสิทธิ์ดูรายละเอียด Model Card")
        app_name = request.path_params["app"]
        m_name = request.path_params["name"]
        m_ver = request.path_params["version"]
        with state.lock:
            state.refresh()
            reachable = _is_store_reachable(state.conn)
            m_row = state.conn.execute(
                "SELECT card FROM models WHERE app = ? AND name = ? AND version = ?",
                (app_name, m_name, m_ver),
            ).fetchone()
            if m_row is None:
                return _error_response(404, "not_found", "model not found", stale=not reachable)

            card = json.loads(m_row["card"])
            rel_rows = state.conn.execute(
                "SELECT version FROM release_models "
                "WHERE app = ? AND model = ? AND model_version = ?",
                (app_name, m_name, m_ver),
            ).fetchall()
            rel_versions = sorted([r["version"] for r in rel_rows], key=parse_semver, reverse=True)

            overview = _compute_app_overview_from_db(state.conn, app_name, state.silent_after_days)
            active_sites = sorted(
                [
                    s["site"]
                    for s in (overview["sites"] if overview else [])
                    if s["current_version"] in set(rel_versions)
                ]
            )

            ds_ref = card.get("training", {}).get("dataset", {})
            ds_row = state.conn.execute(
                "SELECT summary FROM datasets WHERE app = ? AND name = ? AND version = ?",
                (app_name, ds_ref.get("name", ""), str(ds_ref.get("version", ""))),
            ).fetchone()
            ds_summary = json.loads(ds_row["summary"]) if ds_row else {}
            ds_counts = ds_summary.get("counts") or {}

            result_doc = dict(card)
            result_doc["lineage"] = {
                "releases": rel_versions,
                "sites": active_sites,
                "dataset": {
                    "name": ds_ref.get("name"),
                    "version": ds_ref.get("version"),
                    "manifest_sha256": ds_ref.get("manifest_sha256"),
                    "images": ds_counts.get("images"),
                    "contains_people": ds_summary.get("contains_people", False),
                    "removed_at": ds_summary.get("removed_at"),
                },
            }
            return _json_ok(result_doc, stale=not reachable)

    async def serve_spa(_request: Request) -> Response:
        index_html = state.ui_dir / "index.html"
        if not index_html.is_file():
            return _error_response(404, "not_found", "Hub UI index.html missing")
        return HTMLResponse(
            index_html.read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-store"},
        )

    async def serve_ui_asset(request: Request) -> Response:
        rel = request.path_params["asset"]
        candidate = (state.ui_dir / rel).resolve()
        try:
            candidate.relative_to(state.ui_dir)
        except ValueError:
            return _error_response(400, "bad_request", "Invalid asset path")
        if not candidate.is_file():
            return _error_response(404, "not_found", "Asset not found")
        return FileResponse(str(candidate), headers={"Cache-Control": "no-store"})

    routes = [
        Route("/api/health", api_health, methods=["GET"]),
        Route("/api/me", api_me, methods=["GET"]),
        Route("/api/me/profile", api_me_profile, methods=["POST"]),
        Route("/api/admin/sites", api_admin_sites_upsert, methods=["POST"]),
        Route("/api/admin/sites/{app}/{site}", api_admin_sites_delete, methods=["DELETE"]),
        Route("/api/admin/users", api_admin_users_list, methods=["GET"]),
        Route("/api/admin/users", api_admin_users_upsert, methods=["POST"]),
        Route("/api/admin/users/{username}", api_admin_users_delete, methods=["DELETE"]),
        Route("/api/admin/channels/publish", api_admin_publish_channel, methods=["POST"]),
        Route("/api/admin/settings", api_admin_settings, methods=["GET", "POST"]),
        Route("/api/admin/rescan", api_admin_rescan, methods=["POST"]),
        Route("/api/apps", api_apps, methods=["GET"]),
        Route("/api/apps/{app}/overview", api_overview, methods=["GET"]),
        Route("/api/apps/{app}/sites/{site}", api_site_detail, methods=["GET"]),
        Route("/api/apps/{app}/sites/{site}/events", api_site_events, methods=["GET"]),
        Route("/api/apps/{app}/events", api_app_events, methods=["GET"]),
        Route("/api/apps/{app}/releases", api_releases, methods=["GET"]),
        Route("/api/apps/{app}/releases/{version}", api_release_detail, methods=["GET"]),
        Route("/api/apps/{app}/models", api_models, methods=["GET"]),
        Route("/api/apps/{app}/models/{name}/{version}", api_model_detail, methods=["GET"]),
        Route("/ui/{asset:path}", serve_ui_asset, methods=["GET"]),
        Route("/", serve_spa, methods=["GET"]),
        Route("/sites/{site}", serve_spa, methods=["GET"]),
        Route("/releases", serve_spa, methods=["GET"]),
        Route("/releases/{version}", serve_spa, methods=["GET"]),
        Route("/models", serve_spa, methods=["GET"]),
        Route("/models/{name}/{version}", serve_spa, methods=["GET"]),
        Route("/events", serve_spa, methods=["GET"]),
        Route("/admin", serve_spa, methods=["GET"]),
    ]

    starlette_app = Starlette(routes=routes, lifespan=lifespan)

    # Outermost ASGI guard: enforce GET-only across ALL paths (FR-H6 / TC-H06)
    # and optional HTTP Basic login + RBAC user attachment for every path except /api/health.
    def _authenticate(scope: Any) -> UserAccount | None:
        if not users_map or scope.get("path") == "/api/health":
            return anon_admin
        for k, v in scope.get("headers", []):
            if k.lower() != b"authorization":
                continue
            raw = v.decode("latin-1")
            if not raw.lower().startswith("basic "):
                return None
            try:
                decoded = base64.b64decode(raw[6:].strip()).decode("utf-8")
            except (ValueError, UnicodeDecodeError):
                return None
            uname, _, pwd = decoded.partition(":")
            account = users_map.get(uname)
            if account and verify_password(pwd, account.password_hash):
                return account
            return None
        return None

    class ReadOnlyGuardMiddleware:
        def __init__(self, inner_app: Any) -> None:
            self.inner = inner_app

        async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
            req_path = str(scope.get("path", ""))
            is_admin_write = enable_admin_actions and (
                req_path.startswith("/api/admin/") or req_path == "/api/me/profile"
            )
            if (
                scope["type"] == "http"
                and scope["method"] not in {"GET", "HEAD"}
                and not is_admin_write
            ):
                resp = _error_response(
                    405,
                    "method_not_allowed",
                    "Release Hub is strictly read-only (FR-H6)",
                )
                resp.headers["Allow"] = "GET"
                await resp(scope, receive, send)
                return
            if scope["type"] == "http":
                authed = _authenticate(scope)
                if authed is None:
                    resp = _error_response(401, "unauthorized", "Login required")
                    resp.headers["WWW-Authenticate"] = 'Basic realm="Release Hub", charset="UTF-8"'
                    await resp(scope, receive, send)
                    return
                scope["hub_user"] = authed
            await self.inner(scope, receive, send)

    guarded: Any = ReadOnlyGuardMiddleware(starlette_app)
    guarded.hub_state = state
    return guarded


def __getattr__(name: str) -> Any:
    """Lazily build module-level `app` for `uvicorn hub.service.app:app` without side effects."""
    if name == "app":
        return create_hub_app(enable_background_loop=False)
    raise AttributeError(name)
