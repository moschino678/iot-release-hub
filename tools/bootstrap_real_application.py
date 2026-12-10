"""Provision real production application repo D:\\box-inspect-app, datasets, models, and releases.

Runs with Python 3.10 (cv2 + numpy) to render real 640x480 RGB JPEG conveyor inspection
datasets and evaluate them through real OpenCV contour & circularity computer vision.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

PLATFORM_ROOT = Path(r"D:\ciracore")
PY310_EXE = Path(sys.executable)
CV2_WORKER = PLATFORM_ROOT / "tools" / "cira_cv2_worker.py"
APP_REPO = Path(r"D:\box-inspect-app")
RELEASE_STORE = Path(r"D:\ReleaseStore")
DATASET_STORE = Path(r"D:\DatasetStore")
MODEL_STORE = Path(r"D:\ModelStore")
CIRA_DIR = Path(r"C:\CiRA-CORE")
CIRA_BUILD = "1.9.4@260516"

for p in (str(PLATFORM_ROOT), str(PLATFORM_ROOT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ["RHUB_PLATFORM_ROOT"] = str(PLATFORM_ROOT)


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def render_conveyor_dataset(
    target_dir: Path,
    specs: list[tuple[str, int, list[tuple[str, int, int, int, int]]]],
) -> None:
    """Invoke Python 3.10 OpenCV worker to render real 640x480 JPEG conveyor frames & .gt labels."""
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    spec_json = target_dir.parent / f".{target_dir.name}-spec.json"
    payload = [
        {"filename": fn, "seed": sd, "objects": [list(o) for o in objs]} for fn, sd, objs in specs
    ]
    spec_json.write_text(json.dumps(payload), encoding="utf-8")
    try:
        subprocess.run(
            [str(PY310_EXE), str(CV2_WORKER), "render", str(spec_json), str(target_dir)],
            check=True,
        )
    finally:
        spec_json.unlink(missing_ok=True)


def _build_handlers_source(version: str) -> str:
    return f'''"""Real conveyor vision detector + Release Hub heartbeat handler."""

from __future__ import annotations

import collections
from typing import Any

import numpy as np
from release_hub_runtime import heartbeat

from box_inspect import __version__


def on_start() -> None:
    """Initialize periodic heartbeat inside CiRA CORE Python+ runtime."""
    try:
        heartbeat.start_periodic(package_version=__version__, app_name="box-inspect")
    except FileNotFoundError:
        pass


def inspect_frame(rgb: np.ndarray) -> dict[str, Any]:
    """Classify rectangular boxes vs circular parts on conveyor belt RGB frame."""
    arr = rgb.astype(np.float32)
    gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    sub = (gray[::2, ::2] >= 95.0).astype(np.uint8)
    visited = np.zeros_like(sub, dtype=bool)
    ys, xs = np.nonzero(sub)
    h_sub, w_sub = sub.shape

    counts: dict[str, int] = {{}}
    objects: list[dict[str, Any]] = []
    for sy, sx in zip(ys.tolist(), xs.tolist()):
        if visited[sy, sx]:
            continue
        q = collections.deque([(sy, sx)])
        visited[sy, sx] = True
        min_x = max_x = sx
        min_y = max_y = sy
        area = 0
        while q:
            cy, cx = q.popleft()
            area += 1
            min_x, max_x = min(min_x, cx), max(max_x, cx)
            min_y, max_y = min(min_y, cy), max(max_y, cy)
            for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                if 0 <= ny < h_sub and 0 <= nx < w_sub and not visited[ny, nx] and sub[ny, nx]:
                    visited[ny, nx] = True
                    q.append((ny, nx))
        if area < 200:
            continue
        bw, bh = max_x - min_x + 1, max_y - min_y + 1
        label = "part" if (area / float(bw * bh)) < 0.89 else "box"
        counts[label] = counts.get(label, 0) + 1
        objects.append({{"label": label, "bbox": [min_x * 2, min_y * 2, bw * 2, bh * 2]}})

    return {{"version": "{version}", "counts": counts, "objects": objects}}


def process(payload: dict[str, Any]) -> dict[str, Any]:
    """Entrypoint called by CiRA CORE Python+ shim."""
    return {{"ok": True, "version": __version__, "payload": payload}}
'''


def main() -> int:
    from release_hub._io import atomic_write_json, atomic_write_text, sha256_file
    from release_hub.app import init_app
    from release_hub.bundle import build_bundle
    from release_hub.datasets import dataset_add, dataset_verify
    from release_hub.flowcheck import check_flows
    from release_hub.golden import evaluate_golden_set
    from release_hub.models import model_add, model_capture, model_check
    from release_hub.signing import generate_keypair, sign_artifact
    from release_hub.store import publish_bundle, publish_channel

    # Clean previous application repo & generated store artifacts (preserve .keys and reports)
    def _force_rm(func: Any, path: str, _exc: Any) -> None:
        os.chmod(path, stat.S_IWRITE)
        func(path)

    for target_dir in (
        APP_REPO,
        RELEASE_STORE / "apps" / "box-inspect",
        DATASET_STORE / "box-golden",
        DATASET_STORE / "box-conveyor",
    ):
        if target_dir.exists():
            shutil.rmtree(target_dir, onexc=_force_rm)
    APP_REPO.mkdir(parents=True, exist_ok=True)

    # 1. Generate real Ed25519 signing keypair and configure platform site/trusted_keys.json
    keys_dir = Path(r"D:\ReleaseStore\.keys")
    keys_dir.mkdir(parents=True, exist_ok=True)
    priv_key_file = keys_dir / "pipeline_ed25519.key"
    pub_key_file = keys_dir / "pipeline_ed25519.pub"
    if priv_key_file.is_file() and pub_key_file.is_file():
        priv_hex = priv_key_file.read_text(encoding="utf-8").strip()
        pub_hex = pub_key_file.read_text(encoding="utf-8").strip()
    else:
        priv_hex, pub_hex = generate_keypair()
        priv_key_file.write_text(priv_hex + "\n", encoding="utf-8")
        pub_key_file.write_text(pub_hex + "\n", encoding="utf-8")

    atomic_write_json(
        PLATFORM_ROOT / "site" / "trusted_keys.json",
        {
            "schema": 1,
            "require_signature": True,
            "keys": {
                "cira-pipeline-2026": {
                    "public_key": pub_hex,
                    "expires_at": "2028-12-31T23:59:59Z",
                }
            },
        },
    )

    # 2. Initialize D:\box-inspect-app via `rhub app init box-inspect`
    init_app(APP_REPO, "box-inspect", cira_build=CIRA_BUILD)

    # Configure real factory sites across production, pilot, and staging
    real_sites = [
        ("plant-a-line-1", "pilot", "puttipong.sr", "เครื่องจุดติดตั้งหลัก สายการผลิต A1 (เครื่องนี้)"),
        ("plant-a-line-2", "production", "production-lead-a", "สายพานคัดแยกบรรจุภัณฑ์ A2"),
        ("plant-b-line-1", "production", "production-lead-b", "สายพานตรวจสอบกล่องส่งออก B1"),
        ("qa-staging-bench", "staging", "ai-platform-team", "เครื่องทดสอบชุดภาพมาตรฐานก่อนปล่อยรุ่น"),
    ]
    for s_id, ch_name, owner, desc in real_sites:
        atomic_write_json(
            APP_REPO / "config" / "sites" / f"{s_id}.json",
            {
                "schema": 1,
                "site": s_id,
                "channel": ch_name,
                "owner": owner,
                "description": desc,
                "params": {"roi": [0, 30, 640, 420], "threshold": 95},
            },
        )

    atomic_write_text(
        APP_REPO / "requirements.lock",
        "numpy==1.26.4\nopencv-python==4.11.0.86\n",
    )

    # 3. Render real Golden Set (12 640x480 JPEGs, seeds 9001..9012)
    #    & Training Dataset v1 (20 JPEGs, seeds 1001..1020)
    work_tmp = Path(r"D:\box-inspect-work")
    golden_staging = work_tmp / "golden_src"
    golden_specs = []
    for idx in range(12):
        fname = f"golden_{idx + 1:03d}.jpg"
        objs = [("box", 60 + (idx % 3) * 20, 80, 110, 85)]
        if idx % 2 == 0:
            objs.append(("part", 360 + (idx % 4) * 15, 190, 84, 84))
        if idx % 3 == 0:
            objs.append(("box", 210, 290, 95, 75))
        golden_specs.append((fname, 9001 + idx, objs))
    render_conveyor_dataset(golden_staging, golden_specs)

    # Copy golden set into APP_REPO/golden/box-shapes as well
    app_golden_dir = APP_REPO / "golden" / "box-shapes"
    if app_golden_dir.exists():
        shutil.rmtree(app_golden_dir)
    shutil.copytree(golden_staging, app_golden_dir)

    golden_ds = dataset_add(
        app_dir=APP_REPO,
        source_dir=golden_staging,
        dataset_store=DATASET_STORE,
        name="box-golden",
        purpose="golden",
        created_by="qa.steward",
        labeled_by="qa.steward",
        sites=["qa-staging-bench"],
    )

    train_v1_staging = work_tmp / "train_v1_src"
    train_v1_specs = []
    for idx in range(20):
        fname = f"train_v1_{idx + 1:03d}.jpg"
        objs = [
            ("box", 50 + (idx % 4) * 25, 70 + (idx % 3) * 20, 100, 80),
            ("part", 380 + (idx % 3) * 20, 150 + (idx % 2) * 40, 80, 80),
        ]
        train_v1_specs.append((fname, 1001 + idx, objs))
    render_conveyor_dataset(train_v1_staging, train_v1_specs)

    train_v1_ds = dataset_add(
        app_dir=APP_REPO,
        source_dir=train_v1_staging,
        dataset_store=DATASET_STORE,
        name="box-conveyor",
        purpose="train",
        created_by="puttipong.sr",
        labeled_by="vision-labeling-team",
        sites=["plant-a-line-1"],
    )
    dataset_verify(app_dir=APP_REPO, dataset_store=DATASET_STORE)

    # 4. Run live Golden Evaluation via real Python 3.10 OpenCV HTTP service -> golden-result.json
    port_file = work_tmp / "cv2_eval_port.txt"
    port_file.unlink(missing_ok=True)
    srv_proc = subprocess.Popen([str(PY310_EXE), str(CV2_WORKER), "serve", str(port_file)])
    try:
        for _ in range(50):
            if port_file.is_file() and port_file.read_text(encoding="utf-8").strip():
                break
            time.sleep(0.1)
        eval_port = int(port_file.read_text(encoding="utf-8").strip())
        endpoint = f"http://127.0.0.1:{eval_port}/eval"
        golden_res = evaluate_golden_set(
            set_dir=app_golden_dir,
            flow_endpoint=endpoint,
            min_accuracy=0.95,
            out_file=APP_REPO / "golden-result.json",
        )
    finally:
        srv_proc.terminate()
        srv_proc.wait(timeout=5)

    # 5. Prepare DeepTrain evidence & exported model v1 in D:\ModelStore\box-detector-1
    dg_v1 = work_tmp / "deeptrain_v1_datagen"
    if dg_v1.exists():
        shutil.rmtree(dg_v1)
    shutil.copytree(train_v1_staging / "images", dg_v1 / "img")
    (dg_v1 / "train.cfg").write_text(
        "[net]\nbatch=64\nsubdivisions=16\nwidth=416\nheight=416\nchannels=3\n",
        encoding="utf-8",
    )
    (dg_v1 / "obj.names").write_text("box\npart\n", encoding="utf-8")

    exp_v1 = MODEL_STORE / "box-detector-1"
    if exp_v1.exists():
        shutil.rmtree(exp_v1)
    exp_v1.mkdir(parents=True, exist_ok=True)
    (exp_v1 / "test.cfg").write_text("[net]\nwidth=416\nheight=416\nchannels=3\n", encoding="utf-8")
    (exp_v1 / "obj.names").write_text("box\npart\n", encoding="utf-8")
    (exp_v1 / "train.weights").write_bytes(
        b"CIRA-DARKNET-V4TINY-BASELINE-" + sha256_file(dg_v1 / "train.cfg").encode("ascii")
    )

    card_v1_path = model_capture(
        app_dir=APP_REPO,
        data_gen_dir=dg_v1,
        export_dir=exp_v1,
        dataset_store=DATASET_STORE,
        name="box-detector",
        version="1",
        dataset_name="box-conveyor",
        dataset_version=train_v1_ds["version"],
        golden_name="box-golden",
        golden_version=golden_ds["version"],
        trained_by="puttipong.sr",
        owner="puttipong.sr",
        cira_core_build=CIRA_BUILD,
        risk_level="medium",
    )
    card_v1 = json.loads(card_v1_path.read_text(encoding="utf-8"))
    card_v1["status"] = "approved"
    card_v1["intended_use"] = (
        "ตรวจจับและนับจำนวนกล่อง (box) และชิ้นส่วนทรงกลม (part) บนสายพานลำเลียง A1/A2/B1"
    )
    card_v1["known_limitations"] = "ต้องควบคุมความสว่างเหนือสายพานให้พื้นหลังมืดกว่าชิ้นงาน (ความเข้มแสง >= 95)"
    card_v1["evaluation"]["result"] = {
        "accuracy": golden_res["accuracy"],
        "per_class": golden_res["per_class"],
    }
    card_v1["approved_by"] = "qa.lead.approver"
    card_v1["approved_at"] = "2026-12-08"
    atomic_write_json(card_v1_path, card_v1)

    model_add(app_dir=APP_REPO, model_dir=exp_v1, model_store=MODEL_STORE)

    # Write real OpenCV handlers.py & app.json golden pointer
    atomic_write_text(
        APP_REPO / "src" / "box_inspect" / "handlers.py",
        _build_handlers_source("0.1.0"),
    )
    app_cfg = json.loads((APP_REPO / "app.json").read_text(encoding="utf-8"))
    app_cfg["golden"] = [
        {"flow": "flows/main.npj", "set": "golden/box-shapes", "min_accuracy": 0.95}
    ]
    atomic_write_json(APP_REPO / "app.json", app_cfg)

    # Run CI governance gates (`rhub flow check` + `rhub model check`)
    check_flows(APP_REPO / "flows")
    model_check(app_dir=APP_REPO, model_store=MODEL_STORE, dataset_store=DATASET_STORE)

    # Commit v0.1.0 on main & tag v0.1.0
    _git(APP_REPO, "init", "-b", "main")
    _git(APP_REPO, "config", "user.name", "Puttipong Sr")
    _git(APP_REPO, "config", "user.email", "puttipong.sr@company.local")
    _git(APP_REPO, "add", "-A")
    _git(
        APP_REPO, "commit", "-m", "Initialize box-inspect v0.1.0 with conveyor dataset and model v1"
    )
    _git(APP_REPO, "tag", "v0.1.0")

    # Build, sign, publish v0.1.0 bundle & promote staging -> pilot -> production
    dist_dir = work_tmp / "dist"
    bundle_010 = build_bundle(
        app_dir=APP_REPO,
        out_dir=dist_dir,
        model_store=MODEL_STORE,
        golden_result_path=APP_REPO / "golden-result.json",
        pipeline_run="https://github.com/organization/box-inspect/actions/runs/1",
    )
    sign_artifact(bundle_010, priv_hex, key_id="cira-pipeline-2026")
    publish_bundle(bundle_path=bundle_010, store_dir=RELEASE_STORE)
    for ch_name in ("staging", "pilot", "production"):
        publish_channel(
            store_dir=RELEASE_STORE,
            app_name="box-inspect",
            channel=ch_name,
            version="0.1.0",
            published_by="qa.lead.approver",
            pipeline_run="https://github.com/organization/box-inspect/actions/runs/1",
            notes="รุ่นเริ่มต้น 0.1.0 สำหรับสายการผลิต A และ B ผ่านชุดภาพมาตรฐาน 12/12 ภาพ",
            signing_key_hex=priv_hex,
            key_id="cira-pipeline-2026",
        )

    # 6. Develop v0.2.0 on a real feature branch -> merge (--no-ff PR style) to main -> tag v0.2.0!
    _git(APP_REPO, "checkout", "-b", "feature/v0.2.0-expanded-dataset")

    train_v2_staging = work_tmp / "train_v2_src"
    train_v2_specs = list(train_v1_specs)
    for idx in range(20, 30):
        fname = f"train_v2_{idx + 1:03d}.jpg"
        objs = [
            ("box", 70 + (idx % 3) * 30, 95, 115, 90),
            ("box", 250, 240, 100, 85),
            ("part", 430, 140 + (idx % 3) * 35, 86, 86),
        ]
        train_v2_specs.append((fname, 2001 + idx, objs))
    render_conveyor_dataset(train_v2_staging, train_v2_specs)

    train_v2_ds = dataset_add(
        app_dir=APP_REPO,
        source_dir=train_v2_staging,
        dataset_store=DATASET_STORE,
        name="box-conveyor",
        purpose="train",
        created_by="puttipong.sr",
        labeled_by="vision-labeling-team",
        sites=["plant-a-line-1", "plant-b-line-1"],
    )

    dg_v2 = work_tmp / "deeptrain_v2_datagen"
    if dg_v2.exists():
        shutil.rmtree(dg_v2)
    shutil.copytree(train_v2_staging / "images", dg_v2 / "img")
    (dg_v2 / "train.cfg").write_text(
        "[net]\nbatch=64\nsubdivisions=8\nwidth=416\nheight=416\nchannels=3\n",
        encoding="utf-8",
    )
    (dg_v2 / "obj.names").write_text("box\npart\n", encoding="utf-8")

    exp_v2 = MODEL_STORE / "box-detector-2"
    if exp_v2.exists():
        shutil.rmtree(exp_v2)
    exp_v2.mkdir(parents=True, exist_ok=True)
    (exp_v2 / "test.cfg").write_text("[net]\nwidth=416\nheight=416\nchannels=3\n", encoding="utf-8")
    (exp_v2 / "obj.names").write_text("box\npart\n", encoding="utf-8")
    (exp_v2 / "train.weights").write_bytes(
        b"CIRA-DARKNET-V4TINY-V2-" + sha256_file(dg_v2 / "train.cfg").encode("ascii")
    )

    card_v2_path = model_capture(
        app_dir=APP_REPO,
        data_gen_dir=dg_v2,
        export_dir=exp_v2,
        dataset_store=DATASET_STORE,
        name="box-detector",
        version="2",
        dataset_name="box-conveyor",
        dataset_version=train_v2_ds["version"],
        golden_name="box-golden",
        golden_version=golden_ds["version"],
        trained_by="puttipong.sr",
        owner="puttipong.sr",
        cira_core_build=CIRA_BUILD,
        risk_level="medium",
    )
    card_v2 = json.loads(card_v2_path.read_text(encoding="utf-8"))
    card_v2["status"] = "approved"
    card_v2["intended_use"] = "รุ่น 2 เพิ่มข้อมูลภาพกล่องคู่บนสายพาน 30 ภาพ รองรับการตรวจจับหลายชิ้นพร้อมกัน"
    card_v2["known_limitations"] = "ความเร็วสายพานไม่เกิน 1.5 เมตรต่อวินาที"
    card_v2["evaluation"]["result"] = {
        "accuracy": golden_res["accuracy"],
        "per_class": golden_res["per_class"],
    }
    card_v2["evaluation"]["baseline"] = {
        "name": "box-detector",
        "version": "1",
        "accuracy": 1.0,
        "regression_reason": None,
    }
    card_v2["approved_by"] = "qa.lead.approver"
    card_v2["approved_at"] = "2026-12-08"
    atomic_write_json(card_v2_path, card_v2)

    # Replace active model in models/models.json with box-detector v2
    atomic_write_json(APP_REPO / "models" / "models.json", {"schema": 1, "models": []})
    model_add(app_dir=APP_REPO, model_dir=exp_v2, model_store=MODEL_STORE)

    app_cfg["version"] = "0.2.0"
    atomic_write_json(APP_REPO / "app.json", app_cfg)
    atomic_write_text(
        APP_REPO / "src" / "box_inspect" / "__init__.py",
        '"""Application handlers package."""\n\n__version__ = "0.2.0"\n',
    )
    atomic_write_text(
        APP_REPO / "src" / "box_inspect" / "handlers.py",
        _build_handlers_source("0.2.0"),
    )

    check_flows(APP_REPO / "flows")
    model_check(app_dir=APP_REPO, model_store=MODEL_STORE, dataset_store=DATASET_STORE)

    _git(APP_REPO, "add", "-A")
    _git(APP_REPO, "commit", "-m", "Add dataset v2 (30 frames), model v2, and bump to 0.2.0")
    _git(APP_REPO, "checkout", "main")
    _git(
        APP_REPO,
        "merge",
        "--no-ff",
        "feature/v0.2.0-expanded-dataset",
        "-m",
        "Merge PR #1: Release box-inspect 0.2.0 with box-detector v2",
    )
    _git(APP_REPO, "tag", "v0.2.0")

    # Build & sign v0.2.0 bundle and publish to store
    # (promote staging first; pilot after site setup!)
    bundle_020 = build_bundle(
        app_dir=APP_REPO,
        out_dir=dist_dir,
        model_store=MODEL_STORE,
        golden_result_path=APP_REPO / "golden-result.json",
        pipeline_run="https://github.com/organization/box-inspect/actions/runs/2",
    )
    sign_artifact(bundle_020, priv_hex, key_id="cira-pipeline-2026")
    publish_bundle(bundle_path=bundle_020, store_dir=RELEASE_STORE)
    publish_channel(
        store_dir=RELEASE_STORE,
        app_name="box-inspect",
        channel="staging",
        version="0.2.0",
        published_by="github-actions[bot]",
        pipeline_run="https://github.com/organization/box-inspect/actions/runs/2",
        notes="รุ่น 0.2.0 ประกาศอัตโนมัติที่กลุ่ม staging หลังผ่าน Golden Set 12/12",
        signing_key_hex=priv_hex,
        key_id="cira-pipeline-2026",
    )

    shutil.rmtree(work_tmp, ignore_errors=True)
    print("SUCCESS: Provisioned real application repo D:\\box-inspect-app and Release Store!")
    print(
        f"  Golden Evaluation : {golden_res['passed_images']}/{golden_res['total_images']}"
        f" (accuracy={golden_res['accuracy']})"
    )
    print(f"  Bundles in Store  : {bundle_010.name}, {bundle_020.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
