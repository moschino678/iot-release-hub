"""One-command demo launcher to preview Release Hub UI, Site Updater UI, and fleet.html."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import webbrowser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
SITE_ROOT = REPO_ROOT / "site"

for p in (str(REPO_ROOT), str(SRC_ROOT), str(SITE_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ["RHUB_PLATFORM_ROOT"] = str(REPO_ROOT)

from release_hub._io import atomic_write_json  # noqa: E402
from release_hub.app import init_app  # noqa: E402
from release_hub.bundle import build_bundle  # noqa: E402
from release_hub.datasets import dataset_add  # noqa: E402
from release_hub.fleet import write_fleet_report  # noqa: E402
from release_hub.models import model_add, model_capture  # noqa: E402
from release_hub.store import publish_bundle, publish_channel  # noqa: E402


def _git_commit(repo: Path, msg: str) -> None:
    if not (repo / ".git").is_dir():
        subprocess.run(
            ["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True
        )
        subprocess.run(
            ["git", "config", "user.email", "demo@release-hub.local"],
            cwd=str(repo),
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Demo Builder"],
            cwd=str(repo),
            check=True,
            capture_output=True,
        )
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", msg], cwd=str(repo), check=True, capture_output=True)


def prepare_demo_environment(demo_dir: Path) -> dict[str, Path]:
    """Create realistic Release Store, Site Root, AI lineage, and fleet.html in .demo/."""
    store_dir = demo_dir / "store"
    site_root = demo_dir / "site-plant-a-line-1"
    fleet_html = demo_dir / "fleet.html"

    if (store_dir / "apps" / "box-inspect" / "sites.json").is_file() and (
        site_root / "site-config.json"
    ).is_file():
        return {"store": store_dir, "site_root": site_root, "fleet_html": fleet_html}

    print("กำลังสร้างข้อมูลจำลองสำหรับทดสอบหน้าจอ UI ใน .demo/ ...")
    app_repo = demo_dir / "box-inspect-repo"
    ds_store = demo_dir / "dataset-store"
    m_store = demo_dir / "model-store"
    cira_dir = demo_dir / "CiRA-CORE"
    cira_dir.mkdir(parents=True, exist_ok=True)
    (cira_dir / "release_notes.txt").write_text("CiRA CORE 1.9.4@260516\n", encoding="utf-8")

    app_repo.mkdir(parents=True, exist_ok=True)
    init_app(app_repo, "box-inspect", cira_build="1.9.4@260516")

    # Add 5 realistic factory sites across staging, pilot, and production
    sites_specs = [
        ("plant-a-line-1", "pilot", "สมชาย ฝ่ายผลิต A", "สายพานคัดแยกกล่อง A1"),
        ("plant-a-line-2", "production", "วิภา หัวหน้ากะ A", "สายพานคัดแยกกล่อง A2"),
        ("plant-b-line-1", "production", "กิตติ วิศวกรโรงงาน B", "จุดตรวจคุณภาพบรรจุภัณฑ์ B1"),
        ("plant-b-line-2", "production", "กิตติ วิศวกรโรงงาน B", "จุดตรวจคุณภาพบรรจุภัณฑ์ B2"),
        ("plant-c-line-1", "staging", "ทีมพัฒนา AI", "เครื่องทดสอบก่อนใช้งานจริง"),
    ]
    for s_id, ch, owner, desc in sites_specs:
        atomic_write_json(
            app_repo / "config" / "sites" / f"{s_id}.json",
            {
                "schema": 1,
                "site": s_id,
                "channel": ch,
                "owner": owner,
                "description": desc,
                "params": {},
            },
        )

    # Register dataset & approved model card for Lineage view
    ds_src = demo_dir / "raw_dataset"
    (ds_src / "images").mkdir(parents=True, exist_ok=True)
    (ds_src / "labels").mkdir(parents=True, exist_ok=True)
    (ds_src / "images" / "sample_box.jpg").write_bytes(b"demo-jpeg-payload")
    (ds_src / "labels" / "box.gt").write_text(
        json.dumps(
            [
                {
                    "filename": "sample_box.jpg",
                    "obj_array": [
                        {"bbox": "12,18,120,90", "label": "box", "label_index": 1},
                        {"bbox": "150,40,60,60", "label": "dent", "label_index": 2},
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )
    dataset_add(
        app_dir=app_repo,
        source_dir=ds_src,
        dataset_store=ds_store,
        name="box-defect-dataset",
        purpose="train",
        created_by="nida.steward",
        labeled_by="qa-labeling-team",
    )

    dg = demo_dir / "data_gen"
    (dg / "img").mkdir(parents=True, exist_ok=True)
    (dg / "img" / "sample_box.jpg").write_bytes(b"demo-jpeg-payload")
    (dg / "train.cfg").write_text("[net]\nwidth=416\nheight=416\n", encoding="utf-8")
    (dg / "obj.names").write_text("box\ndent\n", encoding="utf-8")

    exp = m_store / "box-detector-1"
    exp.mkdir(parents=True, exist_ok=True)
    (exp / "train.weights").write_bytes(b"demo-darknet-weights")
    (exp / "test.cfg").write_text("[net]\nwidth=416\n", encoding="utf-8")
    (exp / "obj.names").write_text("box\ndent\n", encoding="utf-8")

    card_file = model_capture(
        app_dir=app_repo,
        data_gen_dir=dg,
        export_dir=exp,
        dataset_store=ds_store,
        name="box-detector",
        version="1",
        dataset_name="box-defect-dataset",
        dataset_version="1",
        trained_by="anucha.trainer",
        owner="anucha.trainer",
        risk_level="medium",
    )
    card_doc = json.loads(card_file.read_text(encoding="utf-8"))
    card_doc["status"] = "approved"
    card_doc["intended_use"] = "ตรวจจับกล่องบุบและรอยฉีกขาดบนสายพานความเร็วไม่เกิน 1.2 เมตร/วินาที"
    card_doc["known_limitations"] = "ต้องมีไฟส่องสว่างเหนือสายพานอย่างน้อย 500 ลักซ์"
    card_doc["approved_by"] = "dr.somsak.qa"
    card_doc["approved_at"] = "2026-12-07"
    card_doc["evaluation"]["result"] = {
        "accuracy": 0.985,
        "per_class": {"box": 0.99, "dent": 0.98},
    }
    atomic_write_json(card_file, card_doc)
    model_add(app_dir=app_repo, model_dir=exp, model_store=m_store)
    atomic_write_json(
        app_repo / "golden-result.json",
        {"accuracy": 0.985, "per_class": {"box": 0.99, "dent": 0.98}},
    )
    _git_commit(app_repo, "Release 0.1.0")

    b010 = build_bundle(
        app_dir=app_repo,
        out_dir=demo_dir / "dist",
        model_store=m_store,
        pipeline_run="https://github.com/cira-org/box-inspect/actions/runs/101",
    )
    publish_bundle(bundle_path=b010, store_dir=store_dir)
    for ch in ("staging", "pilot", "production"):
        publish_channel(
            store_dir=store_dir,
            app_name="box-inspect",
            channel=ch,
            version="0.1.0",
            published_by="dr.somsak.qa",
            pipeline_run="https://github.com/cira-org/box-inspect/actions/runs/101",
            notes="รุ่นมาตรฐานเริ่มต้นของสายการผลิต",
        )

    # Provision local machine plant-a-line-1 on 0.1.0 first
    from site_setup import setup_site

    setup_site(
        app_name="box-inspect",
        site_name="plant-a-line-1",
        channel="pilot",
        store_path=store_dir,
        python_path=Path(sys.executable),
        cira_dir=cira_dir,
        root=site_root,
        desktop_dir=demo_dir / "Desktop",
        wheel_installer=lambda _py, _w: None,
        skip_os_hooks=True,
    )

    # Now build & publish 0.2.0 to staging & pilot so plant-a-line-1 sees an available update!
    app_json = json.loads((app_repo / "app.json").read_text(encoding="utf-8"))
    app_json["version"] = "0.2.0"
    atomic_write_json(app_repo / "app.json", app_json)
    (app_repo / "src" / "box_inspect" / "__init__.py").write_text(
        '__version__ = "0.2.0"\n', encoding="utf-8"
    )
    _git_commit(app_repo, "Release 0.2.0")

    b020 = build_bundle(
        app_dir=app_repo,
        out_dir=demo_dir / "dist",
        model_store=m_store,
        pipeline_run="https://github.com/cira-org/box-inspect/actions/runs/108",
    )
    publish_bundle(bundle_path=b020, store_dir=store_dir)
    for ch in ("staging", "pilot"):
        publish_channel(
            store_dir=store_dir,
            app_name="box-inspect",
            channel=ch,
            version="0.2.0",
            published_by="dr.somsak.qa",
            pipeline_run="https://github.com/cira-org/box-inspect/actions/runs/108",
            notes="ปรับความไวการตรวจรอยบุบที่มุมกล่อง และลดผลเตือนหลอกภายใต้แสงสะท้อน",
        )

    # Seed diverse site reports so Hub Dashboard showcases all 5 status badges
    now_utc = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    t_a1 = (now_utc - dt.timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
    t_a2 = (now_utc - dt.timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    t_b1 = (now_utc - dt.timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    t_b2 = (now_utc - dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    sample_reports = [
        (
            "plant-a-line-1",
            "pilot",
            "install",
            "success",
            None,
            "0.1.0",
            "0.1.0",
            False,
            None,
            t_a1,
        ),
        (
            "plant-a-line-2",
            "production",
            "install",
            "success",
            None,
            "0.1.0",
            "0.1.0",
            False,
            None,
            t_a2,
        ),
        (
            "plant-b-line-1",
            "production",
            "check",
            "success",
            "0.1.0",
            "0.1.0",
            "0.1.0",
            True,
            None,
            t_b1,
        ),
        (
            "plant-b-line-2",
            "production",
            "install",
            "rolled_back",
            "0.0.9",
            "0.1.0",
            "0.0.9",
            False,
            "E-HEALTH",
            t_b2,
        ),
        # plant-c-line-1 intentionally has no report -> displays as 'ไม่รายงาน' (silent)
    ]
    for site_id, ch, act, res, f_ver, t_ver, c_ver, rest_req, err_c, ts in sample_reports:
        rep_id = ts.replace("-", "").replace(":", "") + f"-{act}"
        atomic_write_json(
            store_dir / "reports" / site_id / f"{rep_id}.json",
            {
                "schema": 1,
                "report_id": rep_id,
                "app": "box-inspect",
                "site": site_id,
                "channel": ch,
                "action": act,
                "result": res,
                "from_version": f_ver,
                "to_version": t_ver,
                "current_version": c_ver,
                "cira_core_build": "1.9.4@260516",
                "source": "store",
                "channel_verified": True,
                "restart_required": rest_req,
                "started_at": ts,
                "finished_at": ts,
                "windows_user": f"FACTORY\\{site_id}-op",
                "failed_step": "health" if err_c else None,
                "error_code": err_c,
                "drift": ["flows/main.npj"] if site_id == "plant-b-line-1" else [],
            },
        )

    write_fleet_report(store_dir=store_dir, app_name="box-inspect", out_file=fleet_html)
    print(f"เตรียมข้อมูลจำลองเสร็จเรียบร้อย -> {demo_dir}")
    return {"store": store_dir, "site_root": site_root, "fleet_html": fleet_html}


def main() -> int:
    parser = argparse.ArgumentParser(description="Launch Release Hub UI Demos")
    parser.add_argument(
        "target",
        choices=["prepare", "hub", "updater", "fleet"],
        help=(
            "UI to open: hub (Dashboard), updater (Site Updater), fleet (Static HTML), or prepare"
        ),
    )
    parser.add_argument("--port", type=int, default=8080, help="Port for Hub server (default 8080)")
    args = parser.parse_args()

    demo_dir = REPO_ROOT / ".demo"
    paths = prepare_demo_environment(demo_dir)

    if args.target == "prepare":
        return 0

    if args.target == "fleet":
        print(f"กำลังเปิดไฟล์รายงานหน้าเดียว: {paths['fleet_html']}")
        webbrowser.open(paths["fleet_html"].resolve().as_uri())
        return 0

    if args.target == "updater":
        from update import CiraCallbacks, UpdaterController, run_ui_server

        from release_hub_runtime import heartbeat

        # Simulated CiRA CORE callbacks so clicking "อัปเดตเป็นรุ่น 0.2.0" works live in demo!
        site_root = paths["site_root"]
        demo_cb = CiraCallbacks(
            get_build=lambda _d: "1.9.4@260516",
            is_running=lambda: True,
            start_roscore=lambda _d, _t=5.0: None,
            start=lambda _d, _f, _e=None: heartbeat.write(root=site_root),
            stop=lambda _t=5.0, _f=True: "graceful",
            wait_healthy=lambda r, v, _t=5.0, _s=None: heartbeat.write(package_version=v, root=r),
            wheel_installer=lambda _py, _w: None,
        )
        ctrl = UpdaterController(site_root, callbacks=demo_cb)
        print("กำลังเปิดหน้าจอ Site Updater UI (ขนาด 960x720) ...")
        run_ui_server(ctrl, open_browser=True, idle_timeout=600.0)
        return 0

    if args.target == "hub":
        import uvicorn

        from hub.service.app import create_hub_app

        hub_app = create_hub_app(
            store_dir=paths["store"],
            db_path=demo_dir / "hub.sqlite3",
        )
        url = f"http://127.0.0.1:{args.port}"
        print(f"กำลังเปิดเซิร์ฟเวอร์ Release Hub Dashboard ที่ {url} (กด Ctrl+C เพื่อหยุด)")
        webbrowser.open(url)
        uvicorn.run(hub_app, host="127.0.0.1", port=args.port)
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
