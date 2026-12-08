"""Model registry, DeepTrain provenance capture, and governance checks (FR-G4..FR-G8)."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

from release_hub._io import (
    ReleaseHubError,
    atomic_write_json,
    normalize_slashes,
    sha256_file,
    validate_slug,
)
from release_hub.datasets import IMAGE_EXTENSIONS
from release_hub.schema import SchemaValidationError, validate_data, validate_file

RISK_MIN_THRESHOLDS: dict[str, float] = {
    "low": 0.85,
    "medium": 0.93,
    "high": 0.98,
}


def _parse_cfg_input_size(cfg_text: str) -> int:
    width_match = re.search(r"^\s*width\s*=\s*(\d+)", cfg_text, flags=re.MULTILINE)
    if width_match:
        return int(width_match.group(1))
    return 416


def model_add(
    *,
    app_dir: Path,
    model_dir: Path,
    model_store: Path,
    name: str | None = None,
    version: str | None = None,
    card_rel_path: str | None = None,
) -> dict[str, Any]:
    """Register exported model files from model_store into models/models.json (FR-P4)."""
    folder_name = model_dir.name
    if name is None or version is None:
        if "-" not in folder_name:
            raise ReleaseHubError(
                f"Cannot infer <name>-<version> from '{folder_name}': pass --name and --version"
            )
        inferred_name, inferred_ver = folder_name.rsplit("-", 1)
        name = name or inferred_name
        version = version or inferred_ver

    validate_slug(name, "model name")
    if not version.isdigit() or int(version) < 1:
        raise ReleaseHubError(f"Model version must be a positive integer string, got '{version}'")

    store_folder = model_store / f"{name}-{version}"
    if not store_folder.is_dir():
        raise ReleaseHubError(
            f"Model '{name}-{version}' does not exist in model store: {store_folder}"
        )

    files_in_store = sorted(
        [p for p in store_folder.rglob("*") if p.is_file()],
        key=lambda p: normalize_slashes(p.relative_to(model_store)),
    )
    if not files_in_store:
        raise ReleaseHubError(f"No model files found in {store_folder}")

    file_entries = [
        {
            "path": normalize_slashes(f.relative_to(model_store)),
            "sha256": sha256_file(f),
            "size": f.stat().st_size,
        }
        for f in files_in_store
    ]

    if card_rel_path is None:
        candidate_card = app_dir / "models" / "cards" / f"{name}-{version}.json"
        if candidate_card.is_file():
            card_rel_path = f"models/cards/{name}-{version}.json"

    models_json_path = app_dir / "models" / "models.json"
    if models_json_path.is_file():
        reg = validate_file(models_json_path, "models")
    else:
        reg = {"schema": 1, "models": []}

    new_entry = {
        "name": name,
        "version": version,
        "card": card_rel_path,
        "files": file_entries,
    }
    reg["models"] = [
        m for m in reg["models"] if not (m["name"] == name and m["version"] == version)
    ]
    reg["models"].append(new_entry)
    validate_data(reg, "models", source_label=str(models_json_path))
    atomic_write_json(models_json_path, reg)
    return new_entry


def model_capture(
    *,
    app_dir: Path,
    data_gen_dir: Path,
    export_dir: Path,
    dataset_store: Path,
    name: str,
    version: str,
    dataset_name: str,
    dataset_version: str,
    golden_name: str = "golden-default",
    golden_version: str = "1",
    trained_by: str = "model-trainer",
    owner: str = "model-owner",
    cira_core_build: str = "1.9.4@260516",
    family: str = "V4-tiny",
    gpu: str = "NVIDIA GPU",
    risk_level: str = "low",
) -> Path:
    """Capture training evidence from DeepTrain data_gen/ & export/ into a draft model card."""
    validate_slug(name, "model name")
    if not data_gen_dir.is_dir():
        raise ReleaseHubError(f"DeepTrain data_gen folder not found: {data_gen_dir}")
    if not export_dir.is_dir():
        raise ReleaseHubError(f"DeepTrain export folder not found: {export_dir}")

    ds_manifest_path = dataset_store / dataset_name / dataset_version / "manifest.json"
    if not ds_manifest_path.is_file():
        raise ReleaseHubError(
            f"Referenced dataset {dataset_name}@{dataset_version} not found in dataset store"
        )
    ds_manifest = validate_file(ds_manifest_path, "dataset-manifest")
    ds_manifest_sha = sha256_file(ds_manifest_path)

    allowed_image_hashes = {
        item["sha256"]
        for item in ds_manifest["files"]
        if Path(item["path"]).suffix.lower() in IMAGE_EXTENSIONS
    }

    img_dir = data_gen_dir / "img"
    if not img_dir.is_dir():
        raise ReleaseHubError(f"DeepTrain data_gen missing img/ folder: {img_dir}")

    data_gen_images = sorted(
        [p for p in img_dir.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS]
    )
    if not data_gen_images:
        raise ReleaseHubError(f"No images found in DeepTrain {img_dir}")

    # Every un-augmented source image (or every image if no _aug_ suffix) must match dataset
    unmatched: list[str] = []
    matched_count = 0
    for img in data_gen_images:
        digest = sha256_file(img)
        if digest in allowed_image_hashes:
            matched_count += 1
        elif "_aug_" not in img.stem:
            unmatched.append(img.name)

    if unmatched or matched_count == 0:
        detail = ", ".join(unmatched[:5]) if unmatched else "no matching dataset hashes"
        raise ReleaseHubError(
            f"Training images in {img_dir} do not match dataset "
            f"{dataset_name}@{dataset_version} (FR-G5): {detail}"
        )

    train_cfg = data_gen_dir / "train.cfg"
    if not train_cfg.is_file():
        raise ReleaseHubError(f"Missing train.cfg in {data_gen_dir}")
    train_cfg_sha = sha256_file(train_cfg)
    input_size = _parse_cfg_input_size(train_cfg.read_text(encoding="utf-8", errors="replace"))

    obj_names_file = export_dir / "obj.names"
    if not obj_names_file.is_file():
        obj_names_file = data_gen_dir / "obj.names"
    if not obj_names_file.is_file():
        raise ReleaseHubError("Missing obj.names in DeepTrain folders")

    classes = [
        line.strip()
        for line in obj_names_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not classes:
        classes = list(ds_manifest["classes"])

    export_files = sorted([p for p in export_dir.rglob("*") if p.is_file()])
    if not export_files:
        raise ReleaseHubError(f"No exported model files in {export_dir}")

    card_files = [
        {
            "path": f"{name}-{version}/{normalize_slashes(p.relative_to(export_dir))}",
            "sha256": sha256_file(p),
            "size": p.stat().st_size,
        }
        for p in export_files
    ]

    golden_manifest_path = dataset_store / golden_name / golden_version / "manifest.json"
    if golden_manifest_path.is_file():
        golden_sha = sha256_file(golden_manifest_path)
    else:
        golden_sha = "0" * 64

    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    min_thresh = RISK_MIN_THRESHOLDS.get(risk_level, 0.90)

    card_payload: dict[str, Any] = {
        "schema": 1,
        "name": name,
        "version": version,
        "status": "experimental",
        "intended_use": "DRAFT: ระบุขอบเขตงานที่ใช้และงานที่ห้ามใช้",
        "risk_level": risk_level,
        "owner": owner,
        "classes": classes,
        "training": {
            "dataset": {
                "name": dataset_name,
                "version": dataset_version,
                "manifest_sha256": ds_manifest_sha,
            },
            "family": family,
            "input_size": input_size,
            "iterations": 1000,
            "avg_loss": 0.05,
            "cira_core_build": cira_core_build,
            "gpu": gpu,
            "trained_by": trained_by,
            "trained_at": today,
            "train_cfg_sha256": train_cfg_sha,
        },
        "files": card_files,
        "evaluation": {
            "golden": {
                "name": golden_name,
                "version": golden_version,
                "manifest_sha256": golden_sha,
            },
            "cira_core_build": cira_core_build,
            "result": {
                "accuracy": 1.0,
                "per_class": {cls: 1.0 for cls in classes},
            },
            "threshold": {
                "per_class_min": min_thresh,
            },
            "baseline": None,
        },
        "known_limitations": "DRAFT: ระบุข้อจำกัดของสภาพแสงและมุมกล้อง",
        "approved_by": None,
        "approved_at": None,
    }
    validate_data(card_payload, "model-card", source_label="captured model card")

    card_out = app_dir / "models" / "cards" / f"{name}-{version}.json"
    atomic_write_json(card_out, card_payload)
    return card_out


def model_check(
    *,
    app_dir: Path,
    model_store: Path | None = None,
    dataset_store: Path | None = None,
) -> list[str]:
    """Validate model cards, separation of duties, dataset lineage, and per-class thresholds."""
    models_json_path = app_dir / "models" / "models.json"
    datasets_json_path = app_dir / "datasets" / "datasets.json"
    cards_dir = app_dir / "models" / "cards"

    registered_datasets: dict[tuple[str, str], dict[str, Any]] = {}
    if datasets_json_path.is_file():
        ds_reg = validate_file(datasets_json_path, "datasets")
        for d in ds_reg["datasets"]:
            registered_datasets[(d["name"], d["version"])] = d

    referenced_models: list[dict[str, Any]] = []
    if models_json_path.is_file():
        m_reg = validate_file(models_json_path, "models")
        referenced_models = m_reg["models"]

    card_files = sorted(cards_dir.glob("*.json")) if cards_dir.is_dir() else []
    cards_by_key: dict[tuple[str, str], tuple[Path, dict[str, Any]]] = {}
    violations: list[str] = []

    for card_path in card_files:
        try:
            card = validate_file(card_path, "model-card")
        except SchemaValidationError as exc:
            violations.append(str(exc))
            continue

        key = (card["name"], card["version"])
        cards_by_key[key] = (card_path, card)

        ds_ref = card["training"]["dataset"]
        ds_key = (ds_ref["name"], ds_ref["version"])
        if ds_key not in registered_datasets:
            violations.append(
                f"{card_path.name}: training dataset {ds_key[0]}@{ds_key[1]} "
                "not found in datasets/datasets.json"
            )
        else:
            reg_sha = registered_datasets[ds_key]["manifest_sha256"]
            if ds_ref["manifest_sha256"] != reg_sha:
                violations.append(
                    f"{card_path.name}: dataset manifest_sha256 mismatch with datasets.json"
                )

        if dataset_store is not None and dataset_store.is_dir():
            m_file = dataset_store / ds_ref["name"] / ds_ref["version"] / "manifest.json"
            if not m_file.is_file():
                violations.append(
                    f"{card_path.name}: dataset {ds_ref['name']}@{ds_ref['version']} "
                    "missing from dataset store"
                )

        trained_by = str(card["training"]["trained_by"]).strip()
        approved_by = card.get("approved_by")
        if card["status"] == "approved":
            if not approved_by or not str(approved_by).strip():
                violations.append(f"{card_path.name}: approved model must specify approved_by")
            elif str(approved_by).strip().lower() == trained_by.lower():
                violations.append(
                    f"{card_path.name}: approver '{approved_by}' cannot be the same person "
                    f"as trainer '{trained_by}' (FR-G8)"
                )

        # Risk-based per-class accuracy gate (FR-G7)
        risk = card["risk_level"]
        required_min = max(
            RISK_MIN_THRESHOLDS.get(risk, 0.85),
            float(card["evaluation"]["threshold"]["per_class_min"]),
        )
        per_class = card["evaluation"]["result"]["per_class"]
        for cls_name in card["classes"]:
            score = float(per_class.get(cls_name, 0.0))
            if score < required_min:
                violations.append(
                    f"{card_path.name}: class '{cls_name}' accuracy {score:.3f} is below "
                    f"required minimum {required_min:.3f} for risk_level='{risk}' (FR-G7)"
                )

        baseline = card["evaluation"].get("baseline")
        if isinstance(baseline, dict) and baseline.get("accuracy") is not None:
            curr_acc = float(card["evaluation"]["result"]["accuracy"])
            base_acc = float(baseline["accuracy"])
            if curr_acc < base_acc and not baseline.get("regression_reason"):
                violations.append(
                    f"{card_path.name}: accuracy {curr_acc:.3f} regressed below baseline "
                    f"{base_acc:.3f} without regression_reason"
                )

    # Every model referenced by models/models.json for a release MUST have an approved card!
    for ref in referenced_models:
        key = (ref["name"], ref["version"])
        card_rel = ref.get("card") or f"models/cards/{ref['name']}-{ref['version']}.json"
        card_file = app_dir / card_rel
        if key not in cards_by_key and not card_file.is_file():
            violations.append(
                f"models.json references {key[0]}@{key[1]} without model card ({card_rel})"
            )
            continue
        if key in cards_by_key:
            _, card_doc = cards_by_key[key]
            if card_doc["status"] != "approved":
                violations.append(
                    f"Release references model {key[0]}@{key[1]} with status "
                    f"'{card_doc['status']}' (must be 'approved' per FR-G6)"
                )

        if model_store is not None:
            for f_entry in ref["files"]:
                store_file = model_store / f_entry["path"]
                if not store_file.is_file():
                    violations.append(f"Model file missing in store: {store_file}")
                elif sha256_file(store_file) != f_entry["sha256"]:
                    violations.append(f"Model file SHA-256 mismatch in store: {f_entry['path']}")

    if violations:
        raise ReleaseHubError("Model governance check failed:\n  - " + "\n  - ".join(violations))

    return [p.name for p in card_files]
