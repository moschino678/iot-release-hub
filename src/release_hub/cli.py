"""Command-line entrypoint `rhub` (RH-DES-002 Section 2).

Exit codes:
  0 — Success
  1 — Validation / operational failure
  2 — Invalid CLI arguments / usage
  3 — CiRA CORE golden evaluation endpoint unreachable
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from release_hub._io import ReleaseHubError, read_json
from release_hub.app import init_app, load_app_config
from release_hub.bundle import build_bundle
from release_hub.datasets import dataset_add, dataset_get, dataset_verify
from release_hub.fleet import collect_fleet_overview, write_fleet_report
from release_hub.flowcheck import check_flows, expand_flow_for_review, inspect_flow
from release_hub.golden import GoldenConnectionError, evaluate_golden_set
from release_hub.models import model_add, model_capture, model_check
from release_hub.signing import generate_keypair, sign_artifact, verify_artifact
from release_hub.store import publish_bundle, publish_channel


def _resolve_store(arg_val: str | None, env_key: str, label: str) -> Path:
    val = arg_val or os.environ.get(env_key, "").strip()
    if not val:
        raise ReleaseHubError(f"Missing {label}: pass flag or set {env_key}")
    return Path(val)


def _infer_app_name(explicit_app: str | None, app_dir: Path) -> str:
    if explicit_app:
        return explicit_app
    app_json = app_dir / "app.json"
    if app_json.is_file():
        return str(load_app_config(app_dir)["name"])
    raise ReleaseHubError("Cannot infer application name: pass --app or run inside app repo")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rhub",
        description="CiRA CORE IoT Release Hub CLI",
    )
    sub = parser.add_subparsers(dest="group", required=True)

    # rhub app init <name>
    app_p = sub.add_parser("app", help="Application scaffolding commands")
    app_sub = app_p.add_subparsers(dest="cmd", required=True)
    p_init = app_sub.add_parser("init", help="Initialize a new application repository")
    p_init.add_argument("name", help="Application slug (lowercase, digits, hyphens)")
    p_init.add_argument("--dir", default=".", help="Target directory (default: current directory)")
    p_init.add_argument("--cira-build", default="1.9.4@260516", help="Supported CiRA CORE build")

    # rhub flow inspect|check|format
    flow_p = sub.add_parser("flow", help="Inspect and validate CiRA CORE flows")
    flow_sub = flow_p.add_subparsers(dest="cmd", required=True)
    p_finspect = flow_sub.add_parser("inspect", help="Inspect boxes and paths inside a flow")
    p_finspect.add_argument("file", help="Path to .npj or .flow file")
    p_fcheck = flow_sub.add_parser("check", help="Validate flow governance rules")
    p_fcheck.add_argument("dir", help="Directory or flow file to check")
    p_fcheck.add_argument("--shim", default=None, help="Optional explicit python_plus_shim.py path")
    p_ffmt = flow_sub.add_parser("format", help="Expand nested scene JSON for readable PR diffs")
    p_ffmt.add_argument("file", help="Path to .npj or .flow file")

    # rhub bundle build
    bun_p = sub.add_parser("bundle", help="Release bundle packaging commands")
    bun_sub = bun_p.add_subparsers(dest="cmd", required=True)
    p_bbuild = bun_sub.add_parser("build", help="Build deterministic release bundle")
    p_bbuild.add_argument("--app-dir", default=".", help="Application repository root")
    p_bbuild.add_argument("--out-dir", default="dist", help="Output directory for .tar.gz")
    p_bbuild.add_argument("--model-store", default=None, help="Model store directory")
    p_bbuild.add_argument("--wheels-dir", default=None, help="Prebuilt wheels directory")
    p_bbuild.add_argument("--golden-result", default=None, help="Path to golden-result.json")
    p_bbuild.add_argument("--pipeline-run", default=None, help="Pipeline run URL")
    p_bbuild.add_argument(
        "--allow-dirty",
        action="store_true",
        help="Allow dirty git working tree (marks git_dirty=true; prohibited in CI)",
    )

    # rhub store publish-bundle | publish-channel
    st_p = sub.add_parser("store", help="Release Store publication commands")
    st_sub = st_p.add_subparsers(dest="cmd", required=True)
    p_spub = st_sub.add_parser("publish-bundle", help="Publish bundle to Release Store")
    p_spub.add_argument("file", help="Path to <app>-<version>.tar.gz")
    p_spub.add_argument("--store", default=None, help="Release Store path (or RHUB_STORE)")

    p_sch = st_sub.add_parser("publish-channel", help="Publish or rollback channel version")
    p_sch.add_argument("channel", help="Target channel: staging, pilot, or production")
    p_sch.add_argument("version", help="Release version (MAJOR.MINOR.PATCH)")
    p_sch.add_argument("--app", default=None, help="Application name")
    p_sch.add_argument("--app-dir", default=".", help="Application repo directory")
    p_sch.add_argument("--store", default=None, help="Release Store path (or RHUB_STORE)")
    p_sch.add_argument("--published-by", default="pipeline", help="Approver / publisher identity")
    p_sch.add_argument("--pipeline-run", default=None, help="Pipeline run URL")
    p_sch.add_argument("--notes", default="", help="Plain-text operator notes (max 500 chars)")
    p_sch.add_argument(
        "--rollback", action="store_true", help="Allow rolling back to older version"
    )
    p_sch.add_argument("--notes-file", default=None, help="Read UTF-8 notes from file")
    p_sch.add_argument("--signing-key", default=None, help="Ed25519 private key hex (or @file)")
    p_sch.add_argument("--key-id", default="primary", help="Key id matching site trusted_keys.json")

    # rhub golden eval
    gold_p = sub.add_parser("golden", help="Golden image set evaluation")
    gold_sub = gold_p.add_subparsers(dest="cmd", required=True)
    p_geval = gold_sub.add_parser("eval", help="Evaluate golden set against live CiRA CORE flow")
    p_geval.add_argument("--set", dest="set_dir", required=True, help="Golden set directory")
    p_geval.add_argument("--flow-endpoint", required=True, help="HTTP endpoint of golden flow")
    p_geval.add_argument("--min-accuracy", type=float, default=1.0, help="Overall accuracy gate")
    p_geval.add_argument("--per-class-min", type=float, default=None, help="Per-class gate")
    p_geval.add_argument("--out", default="golden-result.json", help="Output result JSON file")

    # rhub model add | capture | check
    mod_p = sub.add_parser("model", help="AI model registry and governance commands")
    mod_sub = mod_p.add_subparsers(dest="cmd", required=True)
    p_madd = mod_sub.add_parser("add", help="Register model files from model store")
    p_madd.add_argument("dir", help="Model directory or <name>-<ver> folder")
    p_madd.add_argument("--app-dir", default=".", help="Application repository directory")
    p_madd.add_argument(
        "--model-store", default=None, help="Model store path (or RHUB_MODEL_STORE)"
    )
    p_madd.add_argument("--name", default=None, help="Explicit model name")
    p_madd.add_argument("--version", default=None, help="Explicit model integer version")

    p_mcap = mod_sub.add_parser("capture", help="Capture draft model card from DeepTrain folders")
    p_mcap.add_argument("data_gen", help="DeepTrain data_gen directory")
    p_mcap.add_argument("export", help="DeepTrain exported model directory")
    p_mcap.add_argument("--app-dir", default=".", help="Application repository directory")
    p_mcap.add_argument("--dataset-store", default=None, help="Dataset store path")
    p_mcap.add_argument("--name", required=True, help="Model name")
    p_mcap.add_argument("--version", required=True, help="Model integer version")
    p_mcap.add_argument("--dataset", required=True, help="Training dataset <name>:<version>")
    p_mcap.add_argument("--trained-by", default="model-trainer", help="Trainer identity")
    p_mcap.add_argument("--owner", default="model-owner", help="Model owner identity")
    p_mcap.add_argument("--cira-build", default="1.9.4@260516", help="CiRA CORE build string")
    p_mcap.add_argument("--risk-level", default="low", choices=["low", "medium", "high"])

    p_mchk = mod_sub.add_parser("check", help="Validate all model cards and governance rules")
    p_mchk.add_argument("--app-dir", default=".", help="Application repository directory")
    p_mchk.add_argument("--model-store", default=None, help="Optional model store path")
    p_mchk.add_argument("--dataset-store", default=None, help="Optional dataset store path")

    # rhub dataset add | get | verify
    ds_p = sub.add_parser("dataset", help="Immutable dataset store and registry commands")
    ds_sub = ds_p.add_subparsers(dest="cmd", required=True)
    p_dadd = ds_sub.add_parser("add", help="Register new dataset version")
    p_dadd.add_argument("dir", help="Source dataset directory with images/ and labels/")
    p_dadd.add_argument("--name", required=True, help="Dataset slug")
    p_dadd.add_argument("--purpose", default="train", choices=["train", "golden"])
    p_dadd.add_argument("--label-format", default="cira-gt", choices=["cira-gt", "coco"])
    p_dadd.add_argument("--created-by", default="dataset-steward")
    p_dadd.add_argument("--labeled-by", default="dataset-steward")
    p_dadd.add_argument("--contains-people", action="store_true")
    p_dadd.add_argument("--retention-until", default=None)
    p_dadd.add_argument("--app-dir", default=".")
    p_dadd.add_argument("--dataset-store", default=None)

    p_dget = ds_sub.add_parser("get", help="Fetch and verify dataset version")
    p_dget.add_argument("name", help="Dataset name")
    p_dget.add_argument("version", help="Dataset version")
    p_dget.add_argument("dir", help="Destination directory")
    p_dget.add_argument("--dataset-store", default=None)

    p_dver = ds_sub.add_parser("verify", help="Verify dataset integrity against manifests")
    p_dver.add_argument("name", nargs="?", default=None)
    p_dver.add_argument("version", nargs="?", default=None)
    p_dver.add_argument("--app-dir", default=".")
    p_dver.add_argument("--dataset-store", default=None)

    # rhub fleet report
    fl_p = sub.add_parser("fleet", help="Fleet visibility reporting commands")
    fl_sub = fl_p.add_subparsers(dest="cmd", required=True)
    p_frep = fl_sub.add_parser("report", help="Generate single-page fleet.html or JSON overview")
    p_frep.add_argument("--store", default=None, help="Release Store path (or RHUB_STORE)")
    p_frep.add_argument("--app", default=None, help="Application name")
    p_frep.add_argument("--app-dir", default=".", help="Application repo directory")
    p_frep.add_argument("--out", default="fleet.html", help="Output HTML file path")
    p_frep.add_argument("--silent-after-days", type=int, default=7)
    p_frep.add_argument("--json", action="store_true", help="Print JSON overview to stdout")

    # rhub sign / verify / keygen (Phase 2)
    p_keygen = sub.add_parser("keygen", help="Generate an Ed25519 signing key pair")
    p_keygen.add_argument("--key-id", default="primary")

    p_sign = sub.add_parser("sign", help="Sign a release bundle or channel JSON file")
    p_sign.add_argument("file", help="Path to .tar.gz or channel .json")
    p_sign.add_argument("--key", required=True, help="Ed25519 private seed hex (or @filepath)")
    p_sign.add_argument("--key-id", default="primary")

    p_ver = sub.add_parser("verify", help="Verify Ed25519 signature of bundle or channel JSON")
    p_ver.add_argument("file", help="Path to .tar.gz or channel .json")
    p_ver.add_argument("--trusted-keys", required=True, help="Path to trusted_keys.json")

    return parser


def run_cli(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    try:
        if args.group == "app" and args.cmd == "init":
            created = init_app(Path(args.dir), args.name, cira_build=args.cira_build)
            print(f"Initialized application '{args.name}' in {created}")
            return 0

        if args.group == "flow":
            if args.cmd == "inspect":
                boxes = inspect_flow(Path(args.file))
                output = [
                    {
                        "scene": b.scene,
                        "id": b.node_id,
                        "type": b.box_type,
                        "python_path": b.python_path,
                        "auto_start": b.auto_start,
                        "config_paths": list(b.config_paths),
                        "code": b.code,
                    }
                    for b in boxes
                ]
                print(json.dumps(output, ensure_ascii=False, indent=2))
                return 0
            if args.cmd == "check":
                shim_p = Path(args.shim) if args.shim else None
                checked = check_flows(Path(args.dir), shim_path=shim_p)
                print(f"Flow governance check passed ({len(checked)} file(s)).")
                return 0
            if args.cmd == "format":
                sys.stdout.write(expand_flow_for_review(Path(args.file)))
                return 0

        if args.group == "bundle" and args.cmd == "build":
            m_store_raw = args.model_store or os.environ.get("RHUB_MODEL_STORE", "").strip()
            m_store = Path(m_store_raw) if m_store_raw else None
            w_dir = Path(args.wheels_dir) if args.wheels_dir else None
            g_res = Path(args.golden_result) if args.golden_result else None
            bundle_file = build_bundle(
                app_dir=Path(args.app_dir),
                out_dir=Path(args.out_dir),
                model_store=m_store,
                wheels_dir=w_dir,
                golden_result_path=g_res,
                pipeline_run=args.pipeline_run,
                allow_dirty=bool(args.allow_dirty),
            )
            print(f"Built bundle: {bundle_file}")
            return 0

        if args.group == "store":
            store_path = _resolve_store(args.store, "RHUB_STORE", "--store")
            if args.cmd == "publish-bundle":
                dest = publish_bundle(bundle_path=Path(args.file), store_dir=store_path)
                print(f"Published bundle to {dest}")
                return 0
            if args.cmd == "publish-channel":
                app_name = _infer_app_name(args.app, Path(args.app_dir))
                notes_text = args.notes
                if args.notes_file:
                    notes_text = Path(args.notes_file).read_text(encoding="utf-8").strip()
                sign_hex = args.signing_key
                if sign_hex and sign_hex.startswith("@"):
                    sign_hex = Path(sign_hex[1:]).read_text(encoding="utf-8").strip()
                ch_file = publish_channel(
                    store_dir=store_path,
                    app_name=app_name,
                    channel=args.channel,
                    version=args.version,
                    published_by=args.published_by,
                    pipeline_run=args.pipeline_run,
                    notes=notes_text,
                    rollback=bool(args.rollback),
                    signing_key_hex=sign_hex,
                    key_id=args.key_id,
                )
                print(f"Published channel '{args.channel}' -> {args.version} ({ch_file})")
                return 0

        if args.group == "golden" and args.cmd == "eval":
            res = evaluate_golden_set(
                set_dir=Path(args.set_dir),
                flow_endpoint=args.flow_endpoint,
                min_accuracy=args.min_accuracy,
                per_class_min=args.per_class_min,
                out_file=Path(args.out),
            )
            print(f"Golden set passed: accuracy={res['accuracy']:.4f}")
            return 0

        if args.group == "model":
            app_dir = Path(args.app_dir)
            if args.cmd == "add":
                m_store = _resolve_store(args.model_store, "RHUB_MODEL_STORE", "--model-store")
                entry = model_add(
                    app_dir=app_dir,
                    model_dir=Path(args.dir),
                    model_store=m_store,
                    name=args.name,
                    version=args.version,
                )
                print(f"Registered model {entry['name']}-{entry['version']}")
                return 0
            if args.cmd == "capture":
                ds_store = _resolve_store(
                    args.dataset_store, "RHUB_DATASET_STORE", "--dataset-store"
                )
                if ":" not in args.dataset:
                    raise ReleaseHubError("--dataset must be formatted as <name>:<version>")
                ds_name, ds_ver = args.dataset.split(":", 1)
                card_file = model_capture(
                    app_dir=app_dir,
                    data_gen_dir=Path(args.data_gen),
                    export_dir=Path(args.export),
                    dataset_store=ds_store,
                    name=args.name,
                    version=args.version,
                    dataset_name=ds_name,
                    dataset_version=ds_ver,
                    trained_by=args.trained_by,
                    owner=args.owner,
                    cira_core_build=args.cira_build,
                    risk_level=args.risk_level,
                )
                print(f"Captured draft model card: {card_file}")
                return 0
            if args.cmd == "check":
                m_raw = args.model_store or os.environ.get("RHUB_MODEL_STORE", "").strip()
                d_raw = args.dataset_store or os.environ.get("RHUB_DATASET_STORE", "").strip()
                cards = model_check(
                    app_dir=app_dir,
                    model_store=Path(m_raw) if m_raw else None,
                    dataset_store=Path(d_raw) if d_raw else None,
                )
                print(f"Model governance check passed ({len(cards)} card(s)).")
                return 0

        if args.group == "dataset":
            ds_store = _resolve_store(args.dataset_store, "RHUB_DATASET_STORE", "--dataset-store")
            if args.cmd == "add":
                manifest = dataset_add(
                    app_dir=Path(args.app_dir),
                    source_dir=Path(args.dir),
                    dataset_store=ds_store,
                    name=args.name,
                    purpose=args.purpose,
                    created_by=args.created_by,
                    labeled_by=args.labeled_by,
                    label_format=args.label_format,
                    contains_people=bool(args.contains_people),
                    retention_until=args.retention_until,
                )
                print(f"Registered dataset {manifest['name']}@{manifest['version']}")
                return 0
            if args.cmd == "get":
                dst = dataset_get(
                    dataset_store=ds_store,
                    name=args.name,
                    version=args.version,
                    out_dir=Path(args.dir),
                )
                print(f"Fetched verified dataset to {dst}")
                return 0
            if args.cmd == "verify":
                checked = dataset_verify(
                    app_dir=Path(args.app_dir),
                    dataset_store=ds_store,
                    name=args.name,
                    version=args.version,
                )
                print(f"Verified dataset(s): {', '.join(checked)}")
                return 0

        if args.group == "fleet" and args.cmd == "report":
            store_path = _resolve_store(args.store, "RHUB_STORE", "--store")
            app_name = _infer_app_name(args.app, Path(args.app_dir))
            if args.json:
                overview = collect_fleet_overview(
                    store_dir=store_path,
                    app_name=app_name,
                    silent_after_days=args.silent_after_days,
                )
                print(json.dumps(overview, ensure_ascii=False, indent=2))
            else:
                write_fleet_report(
                    store_dir=store_path,
                    app_name=app_name,
                    out_file=Path(args.out),
                    silent_after_days=args.silent_after_days,
                )
                print(f"Wrote fleet report to {args.out}")
            return 0

        if args.group == "keygen":
            priv, pub = generate_keypair()
            print(
                json.dumps(
                    {"key_id": args.key_id, "private_key": priv, "public_key": pub}, indent=2
                )
            )
            return 0

        if args.group == "sign":
            key_arg = str(args.key)
            priv_hex = (
                Path(key_arg[1:]).read_text(encoding="utf-8").strip()
                if key_arg.startswith("@")
                else key_arg.strip()
            )
            signed = sign_artifact(Path(args.file), priv_hex, key_id=args.key_id)
            print(f"Signed artifact -> {signed}")
            return 0

        if args.group == "verify":
            raw_keys = read_json(Path(args.trusted_keys))
            keys_map = raw_keys.get("keys", raw_keys)
            trusted = {
                k: (v["public_key"] if isinstance(v, dict) else str(v)) for k, v in keys_map.items()
            }
            if not verify_artifact(Path(args.file), trusted):
                raise ReleaseHubError(f"Signature verification FAILED for {args.file}")
            print(f"Signature verified for {args.file}")
            return 0

    except GoldenConnectionError as exc:
        print(f"ERROR [connection]: {exc}", file=sys.stderr)
        return 3
    except ReleaseHubError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    return 2


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
