"""End-to-end real application release runner (Git -> Bundle -> Sign -> Release Store).

Executes the real developer + pipeline release workflow on D:\\box-inspect-app:
  1. Updates app.json & Python package version (UTF-8 without BOM, LF).
  2. Runs `rhub flow check` and `rhub model check` governance gates.
  3. Commits to Git and creates annotated tag `v<version>` in D:\\box-inspect-app.
  4. Builds deterministic bundle, signs with Ed25519, and publishes to D:\\ReleaseStore.
  5. Publishes signed channel pointers (`staging` + optional `pilot` / `production`).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PLATFORM_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PLATFORM_ROOT / "src"

for p in (str(PLATFORM_ROOT), str(SRC_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ["RHUB_PLATFORM_ROOT"] = str(PLATFORM_ROOT)

from release_hub._io import (  # noqa: E402
    ReleaseHubError,
    atomic_write_json,
    atomic_write_text,
    parse_semver,
)
from release_hub.bundle import build_bundle  # noqa: E402
from release_hub.flowcheck import check_flows  # noqa: E402
from release_hub.models import model_check  # noqa: E402
from release_hub.signing import sign_artifact  # noqa: E402
from release_hub.store import publish_bundle, publish_channel  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def _next_minor_version(current_ver: str) -> str:
    major, minor, _patch = parse_semver(current_ver)
    return f"{major}.{minor + 1}.0"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build, sign, tag, and publish a new real version of D:\\box-inspect-app."
    )
    parser.add_argument(
        "--version",
        default=None,
        help="Target MAJOR.MINOR.PATCH version (auto-increments minor version if omitted)",
    )
    parser.add_argument(
        "--app-dir",
        default=r"D:\box-inspect-app",
        help="Real application Git repository (default: D:\\box-inspect-app)",
    )
    parser.add_argument(
        "--store",
        default=r"D:\ReleaseStore",
        help="Real Release Store path (default: D:\\ReleaseStore)",
    )
    parser.add_argument(
        "--model-store",
        default=r"D:\ModelStore",
        help="Real Model Store path (default: D:\\ModelStore)",
    )
    parser.add_argument(
        "--dataset-store",
        default=r"D:\DatasetStore",
        help="Real Dataset Store path (default: D:\\DatasetStore)",
    )
    parser.add_argument(
        "--promote",
        choices=["staging", "pilot", "production"],
        default="pilot",
        help="Highest channel to approve and publish (default: pilot)",
    )
    parser.add_argument(
        "--approver",
        default="puttipong.sr",
        help="Approver identity recorded in channel JSON",
    )
    parser.add_argument(
        "--notes",
        nargs="?",
        const="",
        default=None,
        help="Thai release notes shown to site operators (max 500 chars)",
    )
    args = parser.parse_args(argv)

    app_dir = Path(args.app_dir)
    store_dir = Path(args.store)
    model_store = Path(args.model_store)
    dataset_store = Path(args.dataset_store)

    if not (app_dir / "app.json").is_file():
        print("ไม่พบ D:\\box-inspect-app กำลังสร้างโปรเจกต์และข้อมูลจริงเริ่มต้นให้ก่อน...")
        from tools.bootstrap_real_application import main as bootstrap_main

        bootstrap_main()

    app_json_path = app_dir / "app.json"
    # Read last committed app.json from Git HEAD (immune to half-edited working tree / UTF-8 BOM)
    try:
        head_app_raw = _git(app_dir, "show", "HEAD:app.json")
        head_cfg = json.loads(head_app_raw.lstrip("\ufeff"))
        committed_version = str(head_cfg["version"])
    except Exception:
        head_cfg = json.loads(app_json_path.read_text(encoding="utf-8-sig"))
        committed_version = str(head_cfg["version"])

    app_cfg = json.loads(app_json_path.read_text(encoding="utf-8-sig"))
    app_name = str(app_cfg["name"])
    new_version = args.version or _next_minor_version(committed_version)
    parse_semver(new_version)

    bundle_in_store = (
        store_dir / "apps" / app_name / "bundles" / f"{app_name}-{new_version}.tar.gz"
    )
    if parse_semver(new_version) < parse_semver(committed_version) or (
        parse_semver(new_version) == parse_semver(committed_version) and bundle_in_store.is_file()
    ):
        print(
            f"ERROR: รุ่น {new_version} มีใน Store แล้ว "
            f"หรือต่ำกว่ารุ่นล่าสุด ({committed_version})",
            file=sys.stderr,
        )
        return 1

    notes = args.notes or f"รุ่น {new_version} ปรับปรุงความเสถียรการตรวจจับกล่องบนสายพาน"
    pkg_name = app_name.replace("-", "_")

    print(f"[1/5] อัปเดตเวอร์ชันใน {app_dir} ({committed_version} -> {new_version}) ...")
    app_cfg["version"] = new_version
    atomic_write_json(app_json_path, app_cfg)

    init_py = app_dir / "src" / pkg_name / "__init__.py"
    atomic_write_text(
        init_py,
        f'"""Application handlers package."""\n\n__version__ = "{new_version}"\n',
    )

    handlers_py = app_dir / "src" / pkg_name / "handlers.py"
    if handlers_py.is_file():
        src_text = handlers_py.read_text(encoding="utf-8-sig")
        updated_text = re.sub(
            r'"version":\s*"[0-9]+\.[0-9]+\.[0-9]+"',
            f'"version": "{new_version}"',
            src_text,
        )
        atomic_write_text(handlers_py, updated_text)

    print("[2/5] ตรวจมาตรฐาน Flow (rhub flow check) และ AI Governance (rhub model check) ...")
    check_flows(app_dir / "flows")
    model_check(app_dir=app_dir, model_store=model_store, dataset_store=dataset_store)

    print(f"[3/5] บันทึก Git Commit และติด Tag v{new_version} ใน {app_dir} ...")
    _git(app_dir, "add", "-A")
    if _git(app_dir, "status", "--porcelain"):
        _git(app_dir, "commit", "-m", f"Release {app_name} {new_version}")
    _git(app_dir, "tag", "-f", f"v{new_version}")

    print(f"[4/5] สร้าง Bundle, เซ็น Ed25519 และนำเข้า Release Store ({store_dir}) ...")
    staging_out = store_dir / ".staging"
    golden_path = app_dir / "golden-result.json"
    run_url = f"https://github.com/moschino678/{app_name}/releases/tag/v{new_version}"
    bundle_path = build_bundle(
        app_dir=app_dir,
        out_dir=staging_out,
        model_store=model_store,
        golden_result_path=golden_path if golden_path.is_file() else None,
        pipeline_run=run_url,
    )

    key_file = store_dir / ".keys" / "pipeline_ed25519.key"
    priv_hex: str | None = None
    key_id = "cira-pipeline-2026"
    if key_file.is_file():
        priv_hex = key_file.read_text(encoding="utf-8").strip()
        sign_artifact(bundle_path, priv_hex, key_id=key_id)

    publish_bundle(bundle_path=bundle_path, store_dir=store_dir)

    channels_to_publish = ["staging"]
    if args.promote in ("pilot", "production"):
        channels_to_publish.append("pilot")
    if args.promote == "production":
        channels_to_publish.append("production")

    print(f"[5/5] ประกาศรุ่น {new_version} ไปยังกลุ่ม: {', '.join(channels_to_publish)} ...")
    for ch in channels_to_publish:
        actor = "github-actions[bot]" if ch == "staging" else args.approver
        publish_channel(
            store_dir=store_dir,
            app_name=app_name,
            channel=ch,
            version=new_version,
            published_by=actor,
            pipeline_run=run_url,
            notes=notes,
            signing_key_hex=priv_hex,
            key_id=key_id,
        )

    print("\n============================================================")
    print(f"ออกรุ่นจริง {app_name} {new_version} สำเร็จเรียบร้อย!")
    print(f"  Git Commit : {_git(app_dir, 'rev-parse', '--short', 'HEAD')} (tag v{new_version})")
    print(f"  Bundle     : {bundle_path.name}")
    print(f"  Channels   : {', '.join(channels_to_publish)} -> {new_version}")
    print("============================================================")
    print("ขั้นตอนถัดไป (กดอัปเดตที่เครื่องหน้างานจริง):")
    print(
        r"  C:\release-hub\python\Scripts\python.exe "
        r"C:\release-hub\current\site\update.py --ui --root C:\release-hub"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ReleaseHubError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
