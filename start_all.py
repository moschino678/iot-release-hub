"""All-in-One Unified Web Workbench for CiRA CORE IoT Release Hub.

Starts the Read-Only Hub Server, the Site Updater Loopback Server, and a single
Unified Web Page (http://127.0.0.1:8090) displaying all 5 architectural flows,
1-click live test actions, Site Updater UI, Hub Dashboard, and fleet.html together.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

REPO_ROOT = Path(__file__).resolve().parent
SRC_ROOT = REPO_ROOT / "src"
SITE_ROOT = REPO_ROOT / "site"

for _p in (str(REPO_ROOT), str(SRC_ROOT), str(SITE_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ.setdefault("RHUB_PLATFORM_ROOT", str(REPO_ROOT))

from update import UpdaterController, UpdaterHttpServer  # noqa: E402

from hub.service.app import create_hub_app  # noqa: E402
from release_hub.fleet import write_fleet_report  # noqa: E402
from release_hub.schema import validate_file  # noqa: E402
from release_hub.store import publish_channel  # noqa: E402


def _git_summary(repo_dir: Path) -> dict[str, Any]:
    if not (repo_dir / ".git").is_dir():
        return {"exists": False, "path": str(repo_dir)}
    branch = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    head = subprocess.run(
        ["git", "log", "-1", "--pretty=format:%h %s"],
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    tags = (
        subprocess.run(
            ["git", "tag", "--list"],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            check=False,
        )
        .stdout.strip()
        .splitlines()
    )
    return {
        "exists": True,
        "path": str(repo_dir),
        "branch": branch,
        "head": head,
        "tags": tags,
    }


def _collect_system_snapshot(
    store_dir: Path,
    site_root: Path,
    app_repo: Path,
    dataset_store: Path,
    model_store: Path,
) -> dict[str, Any]:
    app_name = "box-inspect"
    channels: dict[str, Any] = {}
    ch_dir = store_dir / "apps" / app_name / "channels"
    for ch in ("staging", "pilot", "production"):
        f = ch_dir / f"{ch}.json"
        if f.is_file():
            doc = json.loads(f.read_text(encoding="utf-8"))
            channels[ch] = {
                "version": doc.get("version"),
                "published_by": doc.get("published_by"),
                "rollback": bool(doc.get("rollback", False)),
                "signed": bool(doc.get("signature")),
            }

    bundles_dir = store_dir / "apps" / app_name / "bundles"
    bundles = sorted([p.name for p in bundles_dir.glob("*.tar.gz")]) if bundles_dir.is_dir() else []

    datasets_info: list[str] = []
    if dataset_store.is_dir():
        for mf in sorted(dataset_store.rglob("manifest.json")):
            try:
                d = json.loads(mf.read_text(encoding="utf-8"))
                cnt = (d.get("counts") or {}).get("images", 0)
                datasets_info.append(f"{d.get('name')}@{d.get('version')} ({cnt} ภาพ)")
            except Exception:
                pass

    models_info: list[str] = []
    cards_dir = app_repo / "models" / "cards"
    if cards_dir.is_dir():
        for cf in sorted(cards_dir.glob("*.json")):
            try:
                c = json.loads(cf.read_text(encoding="utf-8"))
                acc = ((c.get("evaluation") or {}).get("result") or {}).get("accuracy")
                models_info.append(
                    f"{c.get('name')} v{c.get('version')} [{c.get('status')}, acc={acc}]"
                )
            except Exception:
                pass

    state_doc: dict[str, Any] = {}
    if (site_root / "state.json").is_file():
        state_doc = json.loads((site_root / "state.json").read_text(encoding="utf-8"))

    hb_doc: dict[str, Any] = {}
    if (site_root / "heartbeat.json").is_file():
        hb_doc = json.loads((site_root / "heartbeat.json").read_text(encoding="utf-8"))

    rep_dir = store_dir / "reports" / "plant-a-line-1"
    rep_files = sorted(rep_dir.glob("*.json")) if rep_dir.is_dir() else []
    latest_rep: dict[str, Any] = {}
    if rep_files:
        latest_rep = json.loads(rep_files[-1].read_text(encoding="utf-8"))

    return {
        "git_platform": _git_summary(REPO_ROOT),
        "git_app": _git_summary(app_repo),
        "datasets": datasets_info,
        "models": models_info,
        "model_folders": (
            sorted([p.name for p in model_store.iterdir() if p.is_dir()])
            if model_store.is_dir()
            else []
        ),
        "bundles": bundles,
        "channels": channels,
        "site_state": {
            "current": state_doc.get("current"),
            "previous": state_doc.get("previous"),
            "updated_at": state_doc.get("updated_at"),
        },
        "heartbeat": {
            "release": hb_doc.get("release"),
            "package": hb_doc.get("package"),
            "restart_required": hb_doc.get("restart_required"),
            "updated_at": hb_doc.get("updated_at"),
        },
        "reports": {
            "count": len(rep_files),
            "latest_id": latest_rep.get("report_id"),
            "latest_action": latest_rep.get("action"),
            "latest_result": latest_rep.get("result"),
            "latest_version": latest_rep.get("current_version"),
        },
    }


def _render_unified_html(hub_url: str, updater_url: str) -> str:
    return f"""<!doctype html>
<html lang="th">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>CiRA CORE IoT Release Hub — หน้าทดสอบรวมครบวงจร (All-in-One)</title>
  <style>
    :root {{
      --bg: #f4f6f9;
      --card: #ffffff;
      --ink: #0f172a;
      --muted: #475569;
      --line: #cbd5e1;
      --brand: #0f766e;
      --brand-hover: #115e59;
      --ok: #15803d;
      --ok-bg: #dcfce7;
      --warn: #b45309;
      --warn-bg: #fef3c7;
      --blue: #1d4ed8;
      --blue-bg: #dbeafe;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Segoe UI", Tahoma, sans-serif;
      background: var(--bg);
      color: var(--ink);
    }}
    header {{
      background: #0f172a;
      color: #fff;
      padding: 14px 22px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      position: sticky;
      top: 0;
      z-index: 20;
      box-shadow: 0 2px 8px rgba(0,0,0,0.18);
    }}
    header h1 {{
      margin: 0;
      font-size: 18px;
      font-weight: 700;
    }}
    header .sub {{
      font-size: 12px;
      color: #94a3b8;
    }}
    .wrap {{
      max-width: 1680px;
      margin: 0 auto;
      padding: 16px 20px 36px;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }}
    .flow-grid {{
      display: grid;
      grid-template-columns: repeat(5, minmax(220px, 1fr));
      gap: 12px;
    }}
    @media (max-width: 1280px) {{
      .flow-grid {{ grid-template-columns: repeat(2, 1fr); }}
    }}
    .card {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 14px;
      box-shadow: 0 1px 2px rgba(15,23,42,0.04);
    }}
    .card h3 {{
      margin: 0 0 8px;
      font-size: 13px;
      color: var(--brand);
      text-transform: uppercase;
      letter-spacing: 0.02em;
    }}
    .kv {{
      font-size: 12.5px;
      line-height: 1.55;
      color: var(--ink);
      word-break: break-word;
    }}
    .kv code {{
      background: #f1f5f9;
      padding: 1px 5px;
      border-radius: 4px;
      font-size: 12px;
    }}
    .badge {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11.5px;
      font-weight: 600;
    }}
    .badge-ok {{ background: var(--ok-bg); color: var(--ok); }}
    .badge-blue {{ background: var(--blue-bg); color: var(--blue); }}
    .badge-warn {{ background: var(--warn-bg); color: var(--warn); }}
    .actions-bar {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }}
    button {{
      cursor: pointer;
      border: 1px solid var(--line);
      background: #fff;
      color: var(--ink);
      padding: 8px 13px;
      border-radius: 7px;
      font-size: 13px;
      font-weight: 600;
      transition: all 0.15s;
    }}
    button:hover {{ background: #f1f5f9; }}
    button.primary {{
      background: var(--brand);
      color: #fff;
      border-color: var(--brand);
    }}
    button.primary:hover {{ background: var(--brand-hover); }}
    button.warn {{
      background: #fff7ed;
      color: #c2410c;
      border-color: #fdba74;
    }}
    #actionResult {{
      margin-top: 10px;
      padding: 10px 12px;
      border-radius: 7px;
      background: #0f172a;
      color: #e2e8f0;
      font-family: Consolas, monospace;
      font-size: 12.5px;
      white-space: pre-wrap;
      display: none;
    }}
    .split-screens {{
      display: grid;
      grid-template-columns: 460px 1fr;
      gap: 16px;
      align-items: stretch;
    }}
    @media (max-width: 1200px) {{
      .split-screens {{ grid-template-columns: 1fr; }}
    }}
    .pane {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 10px;
      overflow: hidden;
      display: flex;
      flex-direction: column;
    }}
    .pane-head {{
      background: #f8fafc;
      border-bottom: 1px solid var(--line);
      padding: 10px 14px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }}
    .pane-head strong {{ font-size: 14px; }}
    .nav-pills {{
      display: flex;
      flex-wrap: wrap;
      gap: 5px;
    }}
    .nav-pills button {{
      padding: 4px 10px;
      font-size: 12px;
    }}
    iframe {{
      width: 100%;
      border: 0;
      background: #fff;
    }}
  </style>
</head>
<body>
  <header>
    <div>
      <h1>CiRA CORE IoT Release Hub — ศูนย์ทดสอบครบวงจรในหน้าเดียว (All-in-One Workbench)</h1>
      <div class="sub">
        รวมครบทั้ง 5 ขั้นตอนสถาปัตยกรรม + หน้าเครื่องหน้างาน (Site Updater)
        + หน้าส่วนกลาง (Hub Dashboard) + รายงานออฟไลน์ (fleet.html)
      </div>
    </div>
    <div>
      <button class="primary" onclick="refreshEverything()">รีเฟรชข้อมูลทุกส่วนทันที</button>
    </div>
  </header>

  <div class="wrap">
    <!-- 1. 5-Stage End-to-End Live Architecture Status -->
    <div class="flow-grid">
      <div class="card">
        <h3>1. ทีมพัฒนา → GitHub</h3>
        <div class="kv" id="boxGit">กำลังโหลด...</div>
      </div>
      <div class="card">
        <h3>2. AI Dataset &amp; Model Governance</h3>
        <div class="kv" id="boxAi">กำลังโหลด...</div>
      </div>
      <div class="card">
        <h3>3. Pipeline → Release Store (Signed)</h3>
        <div class="kv" id="boxStore">กำลังโหลด...</div>
      </div>
      <div class="card">
        <h3>4. Release Store → จุดติดตั้งจริง</h3>
        <div class="kv" id="boxSite">กำลังโหลด...</div>
      </div>
      <div class="card">
        <h3>5. จุดติดตั้ง → รายงาน &amp; Hub</h3>
        <div class="kv" id="boxReports">กำลังโหลด...</div>
      </div>
    </div>

    <!-- 2. 1-Click Live Test Scenarios -->
    <div class="card">
      <h3>แผงกดทดสอบระบบสด (กดปุ่มเพื่อจำลองเหตุการณ์จริง แล้วดูทุกหน้าจอด้านล่างเปลี่ยนตามทันที)</h3>
      <div class="actions-bar">
        <button class="primary" onclick="runAction('site_check')">
          1. เครื่องหน้างานตรวจรุ่น &amp; ส่งรายงาน (--check)
        </button>
        <button onclick="runAction('promote_pilot_020')">
          2. ประกาศรุ่น 0.2.0 ลงกลุ่ม Pilot (Ed25519 Signed)
        </button>
        <button class="warn" onclick="runAction('rollback_pilot_010')">
          3. สั่งย้อนรุ่นกลุ่ม Pilot กลับเป็น 0.1.0 (--rollback)
        </button>
        <button onclick="runAction('promote_prod_020')">
          4. เลื่อนชั้นรุ่น 0.2.0 ขึ้น Production
        </button>
        <button onclick="runAction('verify_quality')">
          5. รันตรวจ Ruff Linter &amp; JSON Schemas ทั้ง 13 ตัว
        </button>
      </div>
      <div id="actionResult"></div>
    </div>

    <!-- 3. Side-by-Side Live UIs: Site Updater + Central Hub Dashboard -->
    <div class="split-screens">
      <div class="pane">
        <div class="pane-head">
          <div>
            <strong>เครื่องหน้างาน: Site Updater UI</strong>
            <span class="badge badge-blue">C:\\release-hub</span>
          </div>
          <button onclick="reloadFrame('updaterFrame')">โหลดกรอบนี้ใหม่</button>
        </div>
        <iframe id="updaterFrame" src="{updater_url}" style="height: 760px;"></iframe>
      </div>

      <div class="pane">
        <div class="pane-head">
          <div>
            <strong>ส่วนกลาง: Release Hub Dashboard (Read-Only)</strong>
            <span class="badge badge-ok">D:\\ReleaseStore</span>
          </div>
          <div class="nav-pills">
            <button onclick="navHub('/')">ภาพรวม (Overview)</button>
            <button onclick="navHub('/sites/plant-a-line-1')">เครื่อง plant-a-line-1</button>
            <button onclick="navHub('/releases')">รายการรุ่น (Releases)</button>
            <button onclick="navHub('/releases/0.2.0')">เจาะลึกรุ่น 0.2.0</button>
            <button onclick="navHub('/models')">โมเดล AI</button>
            <button onclick="navHub('/models/box-detector/2')">Model Card &amp; Lineage</button>
            <button onclick="navHub('/events')">ประวัติเหตุการณ์</button>
          </div>
        </div>
        <iframe id="hubFrame" src="{hub_url}/" style="height: 760px;"></iframe>
      </div>
    </div>

    <!-- 4. Embedded Phase 1 Offline Static Fleet Report -->
    <div class="pane">
      <div class="pane-head">
        <div>
          <strong>รายงานสรุปแบบออฟไลน์หน้าเดียว (fleet.html — เปิดได้โดยไม่ต้องมีเซิร์ฟเวอร์)</strong>
          <span class="badge badge-ok">D:\\ReleaseStore\\fleet.html</span>
        </div>
        <button onclick="reloadFrame('fleetFrame')">โหลดกรอบนี้ใหม่</button>
      </div>
      <iframe id="fleetFrame" src="/fleet.html" style="height: 520px;"></iframe>
    </div>
  </div>

  <script>
    const HUB_BASE = "{hub_url}";

    function navHub(path) {{
      document.getElementById("hubFrame").src = HUB_BASE + path;
    }}

    function reloadFrame(id) {{
      const el = document.getElementById(id);
      el.src = el.src;
    }}

    async function loadSnapshot() {{
      const res = await fetch("/api/workbench/snapshot");
      const d = await res.json();

      document.getElementById("boxGit").innerHTML =
        `<div><b>Platform:</b> <code>${{d.git_platform.branch || "-"}}</code> ` +
        `tags: <code>${{(d.git_platform.tags || []).join(", ") || "-"}}</code></div>` +
        `<div><b>App Repo:</b> <code>${{d.git_app.branch || "-"}}</code> ` +
        `tags: <code>${{(d.git_app.tags || []).join(", ") || "-"}}</code></div>` +
        `<div style="color:#475569;margin-top:4px">${{d.git_app.head || ""}}</div>`;

      document.getElementById("boxAi").innerHTML =
        `<div><b>Datasets:</b><br>${{d.datasets.join("<br>") || "-"}}</div>` +
        `<div style="margin-top:4px"><b>Models:</b><br>${{d.models.join("<br>") || "-"}}</div>`;

      const chLines = Object.entries(d.channels).map(([k, v]) =>
        `<div><code>${{k}}</code> → <b>${{v.version}}</b> ` +
        `${{v.rollback ? '<span class="badge badge-warn">rollback</span>' : ''}} ` +
        `${{v.signed ? '<span class="badge badge-ok">Ed25519</span>' : ''}}</div>`
      ).join("");
      document.getElementById("boxStore").innerHTML =
        `<div><b>Bundles:</b> ${{d.bundles.join(", ") || "-"}}</div>` +
        `<div style="margin-top:4px">${{chLines}}</div>`;

      const currVer = d.site_state.current || "-";
      const prevVer = d.site_state.previous || "-";
      const hbRel = d.heartbeat.release || "-";
      const hbPkg = d.heartbeat.package || "-";
      document.getElementById("boxSite").innerHTML =
        `<div><b>Site:</b> <code>plant-a-line-1</code> (pilot)</div>` +
        `<div><b>รุ่นที่ใช้งาน:</b> <span class="badge badge-blue">${{currVer}}</span> ` +
        `(ก่อนหน้า: <code>${{prevVer}}</code>)</div>` +
        `<div style="margin-top:4px"><b>Heartbeat:</b> rel=<code>${{hbRel}}</code>, ` +
        `pkg=<code>${{hbPkg}}</code></div>`;

      document.getElementById("boxReports").innerHTML =
        `<div><b>จำนวนรายงานทั้งหมด:</b> <b>${{d.reports.count}}</b> ไฟล์ (Read-Only)</div>` +
        `<div><b>ล่าสุด:</b> <code>${{d.reports.latest_id || "-"}}</code></div>` +
        `<div>action=<b>${{d.reports.latest_action || "-"}}</b>, ` +
        `result=<span class="badge badge-ok">${{d.reports.latest_result || "-"}}</span></div>`;
    }}

    async function runAction(actionName) {{
      const box = document.getElementById("actionResult");
      box.style.display = "block";
      box.textContent = "กำลังรันคำสั่งทดสอบ: " + actionName + " ...";
      try {{
        const res = await fetch("/api/workbench/action?name=" + encodeURIComponent(actionName), {{
          method: "POST"
        }});
        const out = await res.json();
        box.textContent = JSON.stringify(out, null, 2);
        await refreshEverything();
      }} catch (err) {{
        box.textContent = "เกิดข้อผิดพลาด: " + err;
      }}
    }}

    async function refreshEverything() {{
      await loadSnapshot();
      reloadFrame("updaterFrame");
      reloadFrame("hubFrame");
      reloadFrame("fleetFrame");
    }}

    loadSnapshot();
  </script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Start All-in-One Unified Web Workbench for CiRA CORE IoT Release Hub"
    )
    parser.add_argument("--store", default=r"D:\ReleaseStore", help="Release Store path")
    parser.add_argument("--site-root", default=r"C:\release-hub", help="Site root path")
    parser.add_argument("--app-repo", default=r"D:\box-inspect-app", help="Application Git repo")
    parser.add_argument("--dataset-store", default=r"D:\DatasetStore", help="Dataset Store path")
    parser.add_argument("--model-store", default=r"D:\ModelStore", help="Model Store path")
    parser.add_argument("--hub-port", type=int, default=8080, help="Internal Hub port")
    parser.add_argument("--port", type=int, default=8090, help="Unified Workbench port")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args()

    store_dir = Path(args.store).resolve()
    site_root = Path(args.site_root).resolve()
    app_repo = Path(args.app_repo).resolve()
    dataset_store = Path(args.dataset_store).resolve()
    model_store = Path(args.model_store).resolve()
    fleet_file = store_dir / "fleet.html"

    if not fleet_file.is_file() and (store_dir / "apps" / "box-inspect").is_dir():
        write_fleet_report(store_dir=store_dir, app_name="box-inspect", out_file=fleet_file)

    # 1. Start Site Updater Server in background thread (with 24h idle timeout for interactive use)
    updater_ctrl = UpdaterController(site_root)
    updater_ctrl.resume_interrupted()
    updater_ctrl.check_status(emit_check_report=False)
    updater_srv = UpdaterHttpServer(updater_ctrl, port=0, idle_timeout=86400.0)
    threading.Thread(target=updater_srv.serve_forever, daemon=True).start()
    updater_url = f"http://127.0.0.1:{updater_srv.bound_port}/?token={updater_srv.token}"

    # 2. Start Read-Only Hub Server on hub_port in background thread (fast 3s ingest refresh)
    db_path = REPO_ROOT / ".hub-live" / "hub.sqlite3"
    hub_app = create_hub_app(
        store_dir=store_dir,
        db_path=db_path,
        ingest_interval_sec=3.0,
    )
    hub_url = f"http://127.0.0.1:{args.hub_port}"
    hub_cfg = uvicorn.Config(hub_app, host="127.0.0.1", port=args.hub_port, log_level="warning")
    hub_server = uvicorn.Server(hub_cfg)
    threading.Thread(target=hub_server.run, daemon=True).start()

    priv_key_file = store_dir / ".keys" / "pipeline_ed25519.key"

    def _signing_hex() -> str | None:
        if priv_key_file.is_file():
            return priv_key_file.read_text(encoding="utf-8").strip()
        return None

    async def page_index(_request: Request) -> Response:
        return HTMLResponse(
            _render_unified_html(hub_url=hub_url, updater_url=updater_url),
            headers={"Cache-Control": "no-store"},
        )

    async def page_fleet(_request: Request) -> Response:
        if (store_dir / "apps" / "box-inspect").is_dir():
            write_fleet_report(store_dir=store_dir, app_name="box-inspect", out_file=fleet_file)
        if not fleet_file.is_file():
            return HTMLResponse("<p>ยังไม่มีไฟล์ fleet.html</p>", status_code=404)
        return HTMLResponse(
            fleet_file.read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-store"},
        )

    async def api_snapshot(_request: Request) -> Response:
        snap = _collect_system_snapshot(
            store_dir=store_dir,
            site_root=site_root,
            app_repo=app_repo,
            dataset_store=dataset_store,
            model_store=model_store,
        )
        return JSONResponse(snap, headers={"Cache-Control": "no-store"})

    async def api_action(request: Request) -> Response:
        name = request.query_params.get("name", "")
        key_hex = _signing_hex()
        if name == "site_check":
            st = updater_ctrl.check_status(emit_check_report=True)
            hub_app.hub_state.refresh()
            write_fleet_report(store_dir=store_dir, app_name="box-inspect", out_file=fleet_file)
            return JSONResponse(
                {"ok": True, "action": name, "site_status": st["state"], "current": st["current"]}
            )

        if name == "promote_pilot_020":
            publish_channel(
                store_dir=store_dir,
                app_name="box-inspect",
                channel="pilot",
                version="0.2.0",
                published_by="qa.lead.approver",
                pipeline_run="https://github.com/moschino678/box-inspect/actions/runs/2",
                notes="อนุมัติรุ่น 0.2.0 สู่กลุ่มนำร่อง (pilot) ผ่านหน้าทดสอบรวม",
                signing_key_hex=key_hex,
                key_id="cira-pipeline-2026",
            )
            updater_ctrl.check_status(emit_check_report=False)
            hub_app.hub_state.refresh()
            write_fleet_report(store_dir=store_dir, app_name="box-inspect", out_file=fleet_file)
            return JSONResponse({"ok": True, "channel": "pilot", "version": "0.2.0"})

        if name == "rollback_pilot_010":
            publish_channel(
                store_dir=store_dir,
                app_name="box-inspect",
                channel="pilot",
                version="0.1.0",
                published_by="qa.lead.approver",
                pipeline_run="https://github.com/moschino678/iot-release-hub/actions/runs/3",
                notes="สั่งย้อนรุ่นกลุ่ม pilot กลับไป 0.1.0 เพื่อทดสอบระบบ Rollback",
                rollback=True,
                signing_key_hex=key_hex,
                key_id="cira-pipeline-2026",
            )
            updater_ctrl.check_status(emit_check_report=False)
            hub_app.hub_state.refresh()
            write_fleet_report(store_dir=store_dir, app_name="box-inspect", out_file=fleet_file)
            return JSONResponse(
                {"ok": True, "channel": "pilot", "version": "0.1.0", "rollback": True}
            )

        if name == "promote_prod_020":
            publish_channel(
                store_dir=store_dir,
                app_name="box-inspect",
                channel="production",
                version="0.2.0",
                published_by="production.director",
                pipeline_run="https://github.com/moschino678/box-inspect/actions/runs/2",
                notes="อนุมัติรุ่น 0.2.0 ขึ้นสายการผลิตจริง (production)",
                signing_key_hex=key_hex,
                key_id="cira-pipeline-2026",
            )
            hub_app.hub_state.refresh()
            write_fleet_report(store_dir=store_dir, app_name="box-inspect", out_file=fleet_file)
            return JSONResponse({"ok": True, "channel": "production", "version": "0.2.0"})

        if name == "verify_quality":
            ruff_proc = subprocess.run(
                [sys.executable, "-m", "ruff", "check", "."],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            examples_dir = REPO_ROOT / "schemas" / "examples"
            validated: list[str] = []
            for ex in sorted(examples_dir.glob("*.json")):
                validate_file(ex, ex.stem)
                validated.append(ex.name)
            return JSONResponse(
                {
                    "ok": ruff_proc.returncode == 0,
                    "ruff": ruff_proc.stdout.strip() or "All checks passed!",
                    "validated_schemas": len(validated),
                    "examples": validated,
                }
            )

        return JSONResponse({"ok": False, "error": f"Unknown action: {name}"}, status_code=400)

    workbench_app = Starlette(
        routes=[
            Route("/", page_index, methods=["GET"]),
            Route("/fleet.html", page_fleet, methods=["GET"]),
            Route("/api/workbench/snapshot", api_snapshot, methods=["GET"]),
            Route("/api/workbench/action", api_action, methods=["POST"]),
        ]
    )

    unified_url = f"http://127.0.0.1:{args.port}"
    print("=================================================================")
    print(" CiRA CORE IoT Release Hub — All-in-One Unified Workbench")
    print(f" เปิดหน้าเว็บเดียวดูและทดสอบได้ครบทุกส่วน: {unified_url}")
    print(" (กด Ctrl+C เพื่อปิดระบบ)")
    print("=================================================================")
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(unified_url)).start()

    uvicorn.run(workbench_app, host="127.0.0.1", port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
