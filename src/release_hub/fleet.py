"""Fleet site status calculation and Phase 1 standalone `fleet.html` generator."""

from __future__ import annotations

import datetime as dt
import html
from pathlib import Path
from typing import Any

from release_hub._io import (
    VALID_CHANNELS,
    ReleaseHubError,
    atomic_write_text,
    platform_root,
    read_json,
    utc_now_iso,
)

STATUS_SORT_ORDER: dict[str, int] = {
    "failed": 0,
    "silent": 1,
    "restart_required": 2,
    "update_available": 3,
    "current": 4,
}

STATUS_LABELS_TH: dict[str, str] = {
    "current": "ตรงรุ่น",
    "update_available": "มีรุ่นใหม่",
    "restart_required": "รอเปิดใหม่",
    "failed": "ล้มเหลว",
    "silent": "ไม่รายงาน",
}


def parse_iso_utc(ts: str) -> dt.datetime:
    """Parse ISO 8601 UTC string ending with Z into a timezone-aware datetime."""
    cleaned = ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    parsed = dt.datetime.fromisoformat(cleaned)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def compute_site_status(
    *,
    reports: list[dict[str, Any]],
    target_version: str | None,
    silent_after_days: int = 7,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Compute site status, current_version, and last_report_at per RH-DES-004 Section 3."""
    ref_now = now or dt.datetime.now(dt.timezone.utc)
    sorted_reports = sorted(
        reports,
        key=lambda r: (str(r.get("finished_at", "")), str(r.get("started_at", ""))),
    )

    if not sorted_reports:
        return {
            "status": "silent",
            "current_version": None,
            "last_report_at": None,
            "cira_core_build": None,
            "drift": [],
        }

    last = sorted_reports[-1]
    last_ts_str = str(last.get("finished_at") or last.get("started_at"))
    last_dt = parse_iso_utc(last_ts_str)

    # Installed version = to_version of latest successful install/rollback,
    # or current_version of a newer check report (RH-DES-004 Section 3).
    installed_version: str | None = None
    last_success_idx = -1
    for idx, rep in enumerate(sorted_reports):
        action = rep.get("action")
        result = rep.get("result")
        if action in {"install", "rollback"} and result == "success":
            installed_version = rep.get("to_version") or rep.get("current_version")
            last_success_idx = idx
        elif action == "check" and rep.get("current_version"):
            installed_version = rep.get("current_version")

    if installed_version is None:
        installed_version = last.get("current_version")

    # Has there been a failure (failed / rolled_back) after the last successful install/rollback?
    has_unrecovered_failure = False
    for idx in range(last_success_idx + 1, len(sorted_reports)):
        if sorted_reports[idx].get("result") in {"failed", "rolled_back"}:
            has_unrecovered_failure = True

    age = ref_now - last_dt
    if age > dt.timedelta(days=silent_after_days):
        status = "silent"
    elif last.get("result") in {"failed", "rolled_back"} or (
        has_unrecovered_failure and last.get("action") == "check"
    ):
        status = "failed"
    elif bool(last.get("restart_required", False)):
        status = "restart_required"
    elif target_version is None or installed_version != target_version:
        status = "update_available"
    else:
        status = "current"

    return {
        "status": status,
        "current_version": installed_version,
        "last_report_at": last_ts_str,
        "cira_core_build": last.get("cira_core_build"),
        "drift": list(last.get("drift") or []),
    }


def collect_fleet_overview(
    *,
    store_dir: Path,
    app_name: str,
    silent_after_days: int = 7,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Read sites.json, channels/, and reports/ from store_dir to build fleet overview."""
    if not store_dir.is_dir():
        raise ReleaseHubError(f"Release Store is not reachable: {store_dir}")

    app_dir = store_dir / "apps" / app_name
    if not app_dir.is_dir():
        raise ReleaseHubError(f"Application '{app_name}' not found in Release Store ({app_dir})")

    sites_file = app_dir / "sites.json"
    sites_list: list[dict[str, Any]] = []
    if sites_file.is_file():
        sites_doc = read_json(sites_file)
        sites_list = list(sites_doc.get("sites", []))

    channels_map: dict[str, dict[str, Any]] = {}
    channels_dir = app_dir / "channels"
    for ch_name in VALID_CHANNELS:
        ch_file = channels_dir / f"{ch_name}.json"
        if ch_file.is_file():
            channels_map[ch_name] = read_json(ch_file)

    counts = {
        "total": len(sites_list),
        "current": 0,
        "update_available": 0,
        "restart_required": 0,
        "failed": 0,
        "silent": 0,
    }

    site_rows: list[dict[str, Any]] = []
    channel_site_counts: dict[str, int] = {c: 0 for c in VALID_CHANNELS}

    for s_info in sites_list:
        site_id = s_info["site"]
        ch_name = s_info["channel"]
        channel_site_counts[ch_name] = channel_site_counts.get(ch_name, 0) + 1
        target_ver = channels_map.get(ch_name, {}).get("version")

        site_reports_dir = store_dir / "reports" / site_id
        site_reports: list[dict[str, Any]] = []
        if site_reports_dir.is_dir():
            for rep_path in sorted(site_reports_dir.glob("*.json")):
                try:
                    rep_doc = read_json(rep_path)
                except ReleaseHubError:
                    continue
                if rep_doc.get("app") in (None, app_name):
                    site_reports.append(rep_doc)

        computed = compute_site_status(
            reports=site_reports,
            target_version=target_ver,
            silent_after_days=silent_after_days,
            now=now,
        )
        st = computed["status"]
        counts[st] += 1

        site_rows.append(
            {
                "site": site_id,
                "channel": ch_name,
                "current_version": computed["current_version"],
                "target_version": target_ver,
                "status": st,
                "last_report_at": computed["last_report_at"],
                "owner": s_info.get("owner"),
                "description": s_info.get("description"),
                "cira_core_build": computed["cira_core_build"],
                "drift": computed["drift"],
            }
        )

    site_rows.sort(key=lambda r: (STATUS_SORT_ORDER.get(r["status"], 99), r["site"]))

    channels_summary: list[dict[str, Any]] = []
    for ch_name in VALID_CHANNELS:
        ch_doc = channels_map.get(ch_name)
        if ch_doc:
            channels_summary.append(
                {
                    "channel": ch_name,
                    "version": ch_doc["version"],
                    "sites": channel_site_counts.get(ch_name, 0),
                    "published_at": ch_doc["published_at"],
                    "published_by": ch_doc["published_by"],
                }
            )
        elif channel_site_counts.get(ch_name, 0) > 0:
            channels_summary.append(
                {
                    "channel": ch_name,
                    "version": None,
                    "sites": channel_site_counts[ch_name],
                    "published_at": None,
                    "published_by": None,
                }
            )

    generated_ts = (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "app": app_name,
        "generated_at": generated_ts or utc_now_iso(),
        "counts": counts,
        "channels": channels_summary,
        "sites": site_rows,
    }


def _status_badge_html(status: str) -> str:
    label = html.escape(STATUS_LABELS_TH.get(status, status))
    icons = {
        "current": (
            '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="9"/>'
            '<path d="M9 12l2 2 4-4"/></svg>'
        ),
        "update_available": (
            '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="9"/>'
            '<path d="M12 16V8M8.5 11.5L12 8l3.5 3.5"/></svg>'
        ),
        "restart_required": (
            '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="2" aria-hidden="true"><path d="M20 11a8.1 8.1 0 0 0-15.5-2m-.5-4v4h4"/>'
            '<path d="M4 13a8.1 8.1 0 0 0 15.5 2m.5 4v-4h-4"/></svg>'
        ),
        "failed": (
            '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="2" aria-hidden="true"><path d="M12 3l10 18H2L12 3z"/>'
            '<path d="M12 9v4M12 17h.01"/></svg>'
        ),
        "silent": (
            '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="2" stroke-dasharray="3 3" aria-hidden="true">'
            '<circle cx="12" cy="12" r="9"/></svg>'
        ),
    }
    svg = icons.get(status, icons["silent"])
    cls = f"badge badge-{html.escape(status)}"
    return f'<span class="{cls}">{svg}<span>{label}</span></span>'


def render_fleet_html(overview: dict[str, Any]) -> str:
    """Render self-contained single-file fleet.html (no external network, no JS required)."""
    tokens_path = platform_root() / "design" / "tokens.css"
    tokens_css = (
        tokens_path.read_text(encoding="utf-8")
        if tokens_path.is_file()
        else ":root { --chrome:#101828; --ground:#f1f5f9; --surface:#fff; --ink:#0f172a; }"
    )

    counts = overview["counts"]
    action_needed = counts["failed"] + counts["silent"] + counts["restart_required"]
    app_esc = html.escape(overview["app"])
    gen_esc = html.escape(overview["generated_at"])

    ch_cards_html = []
    for ch in overview["channels"]:
        ch_name = html.escape(str(ch["channel"]))
        ver = html.escape(str(ch["version"] or "—"))
        pub_by = html.escape(str(ch["published_by"] or "—"))
        pub_at = html.escape(str(ch["published_at"] or "—"))
        ch_cards_html.append(
            f'<div class="card channel-card">'
            f'<div class="label">{ch_name}</div>'
            f'<div class="ver-pill">{ver}</div>'
            f'<div class="caption">อนุมัติโดย {pub_by} · {pub_at} ({ch["sites"]} จุด)</div>'
            f"</div>"
        )

    rows_html = []
    for s in overview["sites"]:
        site_name = html.escape(str(s["site"]))
        ch_name = html.escape(str(s["channel"]))
        curr_ver = html.escape(str(s["current_version"] or "—"))
        targ_ver = html.escape(str(s["target_version"] or "—"))
        last_rep = html.escape(str(s["last_report_at"] or "ไม่เคยรายงาน"))
        owner = html.escape(str(s["owner"] or "—"))
        badge = _status_badge_html(s["status"])
        rows_html.append(
            f"<tr>"
            f'<td class="mono">{site_name}</td>'
            f"<td>{badge}</td>"
            f"<td>{ch_name}</td>"
            f'<td><span class="ver-pill">{curr_ver}</span></td>'
            f'<td><span class="ver-pill">{targ_ver}</span></td>'
            f'<td class="caption">{last_rep}</td>'
            f"<td>{owner}</td>"
            f"</tr>"
        )

    table_body = (
        "\n".join(rows_html) if rows_html else '<tr><td colspan="7">ยังไม่มีจุดติดตั้งในระบบ</td></tr>'
    )

    return f"""<!DOCTYPE html>
<html lang="th">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Release Hub — รายงานสถานะจุดติดตั้ง ({app_esc})</title>
  <style>
{tokens_css}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: var(--font-sans);
      font-size: var(--text-body);
      line-height: var(--lh-body);
      color: var(--ink);
      background: var(--ground);
      display: flex;
      min-height: 100vh;
    }}
    .chrome {{
      width: 240px;
      background: var(--chrome);
      color: var(--on-chrome);
      padding: var(--space-6);
      flex-shrink: 0;
    }}
    .chrome-title {{
      font-size: var(--text-heading);
      font-weight: 600;
      margin-bottom: var(--space-6);
    }}
    .chrome-meta {{
      font-size: var(--text-caption);
      color: var(--chrome-muted);
      line-height: var(--lh-caption);
    }}
    .main {{
      flex: 1;
      display: flex;
      flex-direction: column;
    }}
    .topbar {{
      height: 56px;
      background: var(--surface);
      border-bottom: 1px solid var(--line);
      padding: 0 var(--space-8);
      display: flex;
      align-items: center;
      justify-content: space-between;
    }}
    .readonly-tag {{
      font-size: var(--text-label);
      color: var(--ink-muted);
      background: var(--surface-sunken);
      padding: 2px var(--space-2);
      border-radius: var(--radius-sm);
    }}
    .content {{
      max-width: 1280px;
      width: 100%;
      padding: var(--space-8);
    }}
    h1 {{
      font-size: var(--text-title);
      line-height: var(--lh-title);
      margin-bottom: var(--space-6);
    }}
    .grid-4 {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
      gap: var(--space-4);
      margin-bottom: var(--space-6);
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: var(--radius-md);
      padding: var(--space-4);
    }}
    .label {{
      font-size: var(--text-label);
      line-height: var(--lh-label);
      color: var(--ink-muted);
      font-weight: 500;
    }}
    .metric {{
      font-size: var(--text-title);
      line-height: var(--lh-title);
      font-weight: 700;
      font-family: var(--font-mono);
      margin: var(--space-1) 0;
    }}
    .caption {{
      font-size: var(--text-caption);
      line-height: var(--lh-caption);
      color: var(--ink-muted);
    }}
    .mono {{ font-family: var(--font-mono); }}
    .ver-pill {{
      display: inline-block;
      font-family: var(--font-mono);
      font-size: var(--text-label);
      background: var(--surface-sunken);
      padding: 2px var(--space-2);
      border-radius: var(--radius-sm);
    }}
    .table-card {{
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: var(--radius-md);
      overflow-x: auto;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      text-align: left;
    }}
    th {{
      background: var(--surface-sunken);
      color: var(--ink-muted);
      font-size: var(--text-label);
      font-weight: 600;
      padding: var(--space-3) var(--space-4);
      border-bottom: 1px solid var(--line);
    }}
    td {{
      height: 52px;
      padding: var(--space-2) var(--space-4);
      border-bottom: 1px solid var(--line);
    }}
    .badge {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: var(--text-label);
      font-weight: 600;
      padding: 3px var(--space-2);
      border-radius: var(--radius-sm);
    }}
    .badge-current {{ color: var(--ok); background: var(--ok-tint); }}
    .badge-update_available {{ color: var(--wait); background: var(--wait-tint); }}
    .badge-restart_required {{ color: var(--restart); background: var(--restart-tint); }}
    .badge-failed {{ color: var(--fail); background: var(--fail-tint); }}
    .badge-silent {{ color: var(--ink-muted); background: var(--surface-sunken); }}
    @media (max-width: 768px) {{
      body {{ flex-direction: column; }}
      .chrome {{ width: 100%; }}
    }}
  </style>
</head>
<body>
  <aside class="chrome">
    <div class="chrome-title">Release Hub</div>
    <div class="chrome-meta">
      <div>งาน: <span class="mono">{app_esc}</span></div>
      <div>สร้างเมื่อ: <span class="mono">{gen_esc}</span></div>
    </div>
  </aside>
  <div class="main">
    <header class="topbar">
      <div>ภาพรวมจุดติดตั้ง</div>
      <span class="readonly-tag">ดูอย่างเดียว</span>
    </header>
    <main class="content">
      <h1>สถานะจุดติดตั้งทั้งหมด ({app_esc})</h1>
      <section class="grid-4" aria-label="สรุปจำนวนจุดติดตั้ง">
        <div class="card">
          <div class="label">จุดติดตั้งทั้งหมด</div>
          <div class="metric">{counts["total"]}</div>
          <div class="caption">จุดที่ลงทะเบียนในระบบ</div>
        </div>
        <div class="card">
          <div class="label">ตรงรุ่น</div>
          <div class="metric">{counts["current"]}</div>
          <div class="caption">ใช้รุ่นตรงตามที่อนุมัติ</div>
        </div>
        <div class="card">
          <div class="label">มีรุ่นใหม่</div>
          <div class="metric">{counts["update_available"]}</div>
          <div class="caption">รอกดอัปเดตที่หน้างาน</div>
        </div>
        <div class="card">
          <div class="label">ต้องดำเนินการ</div>
          <div class="metric">{action_needed}</div>
          <div class="caption">ล้มเหลว ไม่รายงาน หรือรอเปิดใหม่</div>
        </div>
      </section>

      <section class="grid-4" aria-label="รุ่นที่อนุมัติของแต่ละกลุ่ม">
        {"".join(ch_cards_html)}
      </section>

      <section class="table-card" aria-label="ตารางสถานะจุดติดตั้ง">
        <table>
          <thead>
            <tr>
              <th>จุดติดตั้ง</th>
              <th>สถานะ</th>
              <th>กลุ่ม</th>
              <th>รุ่นปัจจุบัน</th>
              <th>รุ่นที่ประกาศ</th>
              <th>รายงานล่าสุด</th>
              <th>ผู้รับผิดชอบ</th>
            </tr>
          </thead>
          <tbody>
            {table_body}
          </tbody>
        </table>
      </section>
    </main>
  </div>
</body>
</html>
"""


def write_fleet_report(
    *,
    store_dir: Path,
    app_name: str,
    out_file: Path,
    silent_after_days: int = 7,
) -> dict[str, Any]:
    """Generate standalone fleet.html and write it atomically."""
    overview = collect_fleet_overview(
        store_dir=store_dir,
        app_name=app_name,
        silent_after_days=silent_after_days,
    )
    html_doc = render_fleet_html(overview)
    atomic_write_text(out_file, html_doc)
    return overview
