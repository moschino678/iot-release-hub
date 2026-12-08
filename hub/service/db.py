"""SQLite schema and query helpers for the rebuildable Release Hub cache (RH-DES-004)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

DDL_SCRIPT = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS apps (
    name TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS sites (
    app TEXT NOT NULL,
    site TEXT NOT NULL,
    channel TEXT NOT NULL,
    owner TEXT,
    description TEXT,
    PRIMARY KEY (app, site)
);

CREATE TABLE IF NOT EXISTS channels (
    app TEXT NOT NULL,
    channel TEXT NOT NULL,
    version TEXT NOT NULL,
    previous TEXT,
    published_at TEXT NOT NULL,
    published_by TEXT NOT NULL,
    pipeline_run TEXT,
    notes TEXT,
    PRIMARY KEY (app, channel)
);

CREATE TABLE IF NOT EXISTS channel_history (
    path TEXT PRIMARY KEY,
    app TEXT NOT NULL,
    channel TEXT NOT NULL,
    version TEXT NOT NULL,
    published_at TEXT NOT NULL,
    published_by TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS releases (
    app TEXT NOT NULL,
    version TEXT NOT NULL,
    built_at TEXT NOT NULL,
    git_commit TEXT NOT NULL,
    cira_core_builds TEXT NOT NULL,
    golden_result TEXT,
    pipeline_run TEXT,
    manifest_sha256 TEXT NOT NULL,
    manifest_json TEXT NOT NULL,
    PRIMARY KEY (app, version)
);

CREATE TABLE IF NOT EXISTS release_models (
    app TEXT NOT NULL,
    version TEXT NOT NULL,
    model TEXT NOT NULL,
    model_version TEXT NOT NULL,
    card_sha256 TEXT,
    PRIMARY KEY (app, version, model, model_version)
);

CREATE TABLE IF NOT EXISTS models (
    app TEXT NOT NULL,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    status TEXT NOT NULL,
    risk_level TEXT NOT NULL,
    card TEXT NOT NULL,
    PRIMARY KEY (app, name, version)
);

CREATE TABLE IF NOT EXISTS datasets (
    app TEXT NOT NULL,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    purpose TEXT NOT NULL,
    manifest_sha256 TEXT NOT NULL,
    summary TEXT NOT NULL,
    PRIMARY KEY (app, name, version)
);

CREATE TABLE IF NOT EXISTS events (
    path TEXT PRIMARY KEY,
    app TEXT NOT NULL,
    site TEXT NOT NULL,
    channel TEXT,
    action TEXT NOT NULL,
    result TEXT NOT NULL,
    from_version TEXT,
    to_version TEXT,
    current_version TEXT,
    cira_core_build TEXT,
    restart_required INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    windows_user TEXT NOT NULL,
    failed_step TEXT,
    error_code TEXT,
    drift TEXT NOT NULL DEFAULT '[]',
    raw TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingest_errors (
    path TEXT PRIMARY KEY,
    seen_at TEXT NOT NULL,
    error TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS events_site ON events (app, site, finished_at);
"""


def connect_db(db_path: Path) -> sqlite3.Connection:
    """Open SQLite database with row factory and initialize schema if needed."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(DDL_SCRIPT)
    conn.commit()
    return conn
