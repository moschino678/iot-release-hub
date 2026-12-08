"""Idempotent, fault-tolerant Release Store -> SQLite ingestor (RH-DES-004, TC-H07, TC-H10)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from release_hub._io import VALID_CHANNELS, normalize_slashes, sha256_file, utc_now_iso
from release_hub.schema import validate_file


def _record_ingest_error(conn: sqlite3.Connection, rel_key: str, exc: Exception) -> None:
    conn.execute(
        """
        INSERT INTO ingest_errors (path, seen_at, error)
        VALUES (?, ?, ?)
        ON CONFLICT(path) DO UPDATE SET seen_at = excluded.seen_at, error = excluded.error
        """,
        (rel_key, utc_now_iso(), str(exc)),
    )


def _clear_ingest_error(conn: sqlite3.Connection, rel_key: str) -> None:
    conn.execute("DELETE FROM ingest_errors WHERE path = ?", (rel_key,))


def ingest_store(conn: sqlite3.Connection, store_dir: Path) -> dict[str, Any]:
    """Scan Release Store and upsert apps, sites, channels, releases, models, datasets & events.

    Invalid or corrupted JSON files are logged into `ingest_errors` without halting ingestion.
    """
    if not store_dir.is_dir():
        conn.execute(
            """
            INSERT INTO meta (key, value) VALUES ('store_reachable', 'false')
            ON CONFLICT(key) DO UPDATE SET value = 'false'
            """
        )
        conn.commit()
        return {"store_reachable": False, "ingested": 0, "errors": 0}

    ingested_count = 0
    apps_root = store_dir / "apps"

    if apps_root.is_dir():
        for app_dir in sorted([p for p in apps_root.iterdir() if p.is_dir()]):
            app_name = app_dir.name
            conn.execute("INSERT OR IGNORE INTO apps (name) VALUES (?)", (app_name,))

            # 1. sites.json
            sites_file = app_dir / "sites.json"
            if sites_file.is_file():
                rel_key = normalize_slashes(sites_file.relative_to(store_dir))
                try:
                    sites_doc = validate_file(sites_file, "sites")
                    for s in sites_doc["sites"]:
                        conn.execute(
                            """
                            INSERT INTO sites (app, site, channel, owner, description)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT(app, site) DO UPDATE SET
                                channel = excluded.channel,
                                owner = excluded.owner,
                                description = excluded.description
                            """,
                            (
                                app_name,
                                s["site"],
                                s["channel"],
                                s.get("owner"),
                                s.get("description"),
                            ),
                        )
                    _clear_ingest_error(conn, rel_key)
                    ingested_count += 1
                except Exception as exc:
                    _record_ingest_error(conn, rel_key, exc)

            # 2. channels/<channel>.json & history
            channels_dir = app_dir / "channels"
            if channels_dir.is_dir():
                for ch_name in VALID_CHANNELS:
                    ch_file = channels_dir / f"{ch_name}.json"
                    if not ch_file.is_file():
                        continue
                    rel_key = normalize_slashes(ch_file.relative_to(store_dir))
                    try:
                        ch_doc = validate_file(ch_file, "channel")
                        conn.execute(
                            """
                            INSERT INTO channels (
                                app, channel, version, previous, published_at,
                                published_by, pipeline_run, notes
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(app, channel) DO UPDATE SET
                                version = excluded.version,
                                previous = excluded.previous,
                                published_at = excluded.published_at,
                                published_by = excluded.published_by,
                                pipeline_run = excluded.pipeline_run,
                                notes = excluded.notes
                            """,
                            (
                                app_name,
                                ch_name,
                                ch_doc["version"],
                                ch_doc.get("previous"),
                                ch_doc["published_at"],
                                ch_doc["published_by"],
                                ch_doc.get("pipeline_run"),
                                ch_doc.get("notes"),
                            ),
                        )
                        _clear_ingest_error(conn, rel_key)
                        ingested_count += 1
                    except Exception as exc:
                        _record_ingest_error(conn, rel_key, exc)

                hist_root = channels_dir / "history"
                if hist_root.is_dir():
                    for hist_file in sorted(hist_root.rglob("*.json")):
                        rel_key = normalize_slashes(hist_file.relative_to(store_dir))
                        try:
                            h_doc = validate_file(hist_file, "channel")
                            conn.execute(
                                """
                                INSERT OR IGNORE INTO channel_history (
                                    path, app, channel, version, published_at, published_by
                                )
                                VALUES (?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    rel_key,
                                    app_name,
                                    h_doc["channel"],
                                    h_doc["version"],
                                    h_doc["published_at"],
                                    h_doc["published_by"],
                                ),
                            )
                            _clear_ingest_error(conn, rel_key)
                        except Exception as exc:
                            _record_ingest_error(conn, rel_key, exc)

            # 3. bundles/*.manifest.json -> releases, release_models, models, datasets
            bundles_dir = app_dir / "bundles"
            if bundles_dir.is_dir():
                for m_file in sorted(bundles_dir.glob("*.manifest.json")):
                    rel_key = normalize_slashes(m_file.relative_to(store_dir))
                    try:
                        manifest = validate_file(m_file, "manifest")
                        ver = manifest["version"]
                        m_sha = sha256_file(m_file)
                        conn.execute(
                            """
                            INSERT INTO releases (
                                app, version, built_at, git_commit, cira_core_builds,
                                golden_result, pipeline_run, manifest_sha256, manifest_json
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(app, version) DO UPDATE SET
                                built_at = excluded.built_at,
                                git_commit = excluded.git_commit,
                                cira_core_builds = excluded.cira_core_builds,
                                golden_result = excluded.golden_result,
                                pipeline_run = excluded.pipeline_run,
                                manifest_sha256 = excluded.manifest_sha256,
                                manifest_json = excluded.manifest_json
                            """,
                            (
                                app_name,
                                ver,
                                manifest["built_at"],
                                manifest["git_commit"],
                                json.dumps(manifest["cira_core_builds"]),
                                json.dumps(manifest.get("golden_result"))
                                if manifest.get("golden_result") is not None
                                else None,
                                manifest.get("pipeline_run"),
                                m_sha,
                                json.dumps(manifest, ensure_ascii=False),
                            ),
                        )

                        for ds in manifest.get("datasets") or []:
                            if isinstance(ds, dict) and "name" in ds and "version" in ds:
                                conn.execute(
                                    """
                                    INSERT INTO datasets (
                                        app, name, version, purpose, manifest_sha256, summary
                                    )
                                    VALUES (?, ?, ?, ?, ?, ?)
                                    ON CONFLICT(app, name, version) DO UPDATE SET
                                        summary = excluded.summary
                                    """,
                                    (
                                        app_name,
                                        ds["name"],
                                        str(ds["version"]),
                                        ds.get("purpose", "train"),
                                        ds.get("manifest_sha256", ""),
                                        json.dumps(ds, ensure_ascii=False),
                                    ),
                                )

                        for mod in manifest.get("models") or []:
                            m_name = mod["name"]
                            m_ver = str(mod["version"])
                            conn.execute(
                                """
                                INSERT OR REPLACE INTO release_models (
                                    app, version, model, model_version, card_sha256
                                )
                                VALUES (?, ?, ?, ?, ?)
                                """,
                                (app_name, ver, m_name, m_ver, mod.get("card_sha256")),
                            )
                            card_obj = mod.get("card")
                            if isinstance(card_obj, dict):
                                conn.execute(
                                    """
                                    INSERT INTO models (
                                        app, name, version, status, risk_level, card
                                    )
                                    VALUES (?, ?, ?, ?, ?, ?)
                                    ON CONFLICT(app, name, version) DO UPDATE SET
                                        status = excluded.status,
                                        risk_level = excluded.risk_level,
                                        card = excluded.card
                                    """,
                                    (
                                        app_name,
                                        m_name,
                                        m_ver,
                                        card_obj.get("status", "approved"),
                                        card_obj.get("risk_level", "low"),
                                        json.dumps(card_obj, ensure_ascii=False),
                                    ),
                                )

                        _clear_ingest_error(conn, rel_key)
                        ingested_count += 1
                    except Exception as exc:
                        _record_ingest_error(conn, rel_key, exc)

    # 4. reports/<site>/*.json -> events (idempotent by path primary key)
    reports_root = store_dir / "reports"
    if reports_root.is_dir():
        known_Paths = {row["path"] for row in conn.execute("SELECT path FROM events").fetchall()}
        for rep_file in sorted(reports_root.rglob("*.json")):
            rel_key = normalize_slashes(rep_file.relative_to(store_dir))
            if rel_key in known_Paths:
                continue
            try:
                raw_text = rep_file.read_text(encoding="utf-8")
                rep = validate_file(rep_file, "report")
                conn.execute("INSERT OR IGNORE INTO apps (name) VALUES (?)", (rep["app"],))
                conn.execute(
                    """
                    INSERT OR IGNORE INTO events (
                        path, app, site, channel, action, result,
                        from_version, to_version, current_version, cira_core_build,
                        restart_required, started_at, finished_at, windows_user,
                        failed_step, error_code, drift, raw
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rel_key,
                        rep["app"],
                        rep["site"],
                        rep["channel"],
                        rep["action"],
                        rep["result"],
                        rep.get("from_version"),
                        rep.get("to_version"),
                        rep.get("current_version"),
                        rep.get("cira_core_build"),
                        1 if rep.get("restart_required") else 0,
                        rep["started_at"],
                        rep["finished_at"],
                        rep["windows_user"],
                        rep.get("failed_step"),
                        rep.get("error_code"),
                        json.dumps(rep.get("drift") or []),
                        raw_text,
                    ),
                )
                _clear_ingest_error(conn, rel_key)
                ingested_count += 1
            except Exception as exc:
                _record_ingest_error(conn, rel_key, exc)

    now_iso = utc_now_iso()
    conn.execute(
        """
        INSERT INTO meta (key, value) VALUES ('last_ingest_at', ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (now_iso,),
    )
    conn.execute(
        """
        INSERT INTO meta (key, value) VALUES ('store_reachable', 'true')
        ON CONFLICT(key) DO UPDATE SET value = 'true'
        """
    )
    conn.commit()

    err_count = int(conn.execute("SELECT COUNT(*) AS cnt FROM ingest_errors").fetchone()["cnt"])
    return {
        "store_reachable": True,
        "last_ingest_at": now_iso,
        "ingested": ingested_count,
        "errors": err_count,
    }
