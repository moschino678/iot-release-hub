"""Immutable dataset store and git registry management (FR-G1, FR-G2, FR-G3)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from release_hub._io import (
    ReleaseHubError,
    atomic_write_json,
    normalize_slashes,
    read_json,
    sha256_file,
    utc_now_iso,
    validate_slug,
)
from release_hub.schema import validate_data, validate_file

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _parse_and_validate_labels(
    labels_dir: Path,
    label_format: str,
) -> tuple[list[str], dict[str, int]]:
    """Validate CiRA .gt or COCO JSON label files and extract classes & object counts."""
    if not labels_dir.is_dir():
        raise ReleaseHubError(f"Dataset source missing labels/ directory: {labels_dir}")

    object_counts: dict[str, int] = {}

    if label_format == "cira-gt":
        gt_files = sorted(labels_dir.glob("*.gt"))
        if not gt_files:
            raise ReleaseHubError(f"No .gt label file found in {labels_dir}")
        for gt_file in gt_files:
            entries = read_json(gt_file)
            if not isinstance(entries, list):
                raise ReleaseHubError(f"Invalid .gt format in {gt_file}: expected JSON list")
            for idx, item in enumerate(entries):
                if not isinstance(item, dict) or "filename" not in item or "obj_array" not in item:
                    raise ReleaseHubError(
                        f"Invalid .gt entry #{idx} in {gt_file}: missing filename or obj_array"
                    )
                if not isinstance(item["obj_array"], list):
                    raise ReleaseHubError(f"Invalid obj_array in {gt_file} entry #{idx}")
                for obj in item["obj_array"]:
                    if (
                        not isinstance(obj, dict)
                        or "bbox" not in obj
                        or "label" not in obj
                        or "label_index" not in obj
                    ):
                        raise ReleaseHubError(f"Malformed object annotation in {gt_file}")
                    parts = str(obj["bbox"]).split(",")
                    if len(parts) != 4:
                        raise ReleaseHubError(
                            f"Invalid bbox '{obj['bbox']}' in {gt_file}: expected 'x,y,w,h'"
                        )
                    try:
                        for num in parts:
                            float(num)
                    except ValueError as exc:
                        raise ReleaseHubError(
                            f"Non-numeric bbox '{obj['bbox']}' in {gt_file}"
                        ) from exc
                    if not isinstance(obj["label_index"], int) or obj["label_index"] < 1:
                        raise ReleaseHubError(
                            f"Invalid label_index '{obj['label_index']}' in {gt_file}: "
                            "CiRA .gt label_index must start at 1"
                        )
                    cls_name = str(obj["label"]).strip()
                    if not cls_name:
                        raise ReleaseHubError(f"Empty class label in {gt_file}")
                    object_counts[cls_name] = object_counts.get(cls_name, 0) + 1

    elif label_format == "coco":
        coco_files = sorted(labels_dir.glob("*.coco.json")) or sorted(labels_dir.glob("*.json"))
        if not coco_files:
            raise ReleaseHubError(f"No COCO JSON label file found in {labels_dir}")
        for coco_file in coco_files:
            doc = read_json(coco_file)
            if not isinstance(doc, dict):
                raise ReleaseHubError(f"COCO file {coco_file} must be a JSON object")
            images = doc.get("images")
            categories = doc.get("categories")
            annotations = doc.get("annotations")
            if not all(isinstance(x, list) for x in (images, categories, annotations)):
                raise ReleaseHubError(
                    f"COCO file {coco_file} missing images, categories, or annotations lists"
                )
            if images:
                min_img_id = min(int(img.get("id", -1)) for img in images)
                if min_img_id != 0:
                    raise ReleaseHubError(
                        f"DeepTrain COCO format requires image_id starting at 0 "
                        f"(found min id={min_img_id} in {coco_file})"
                    )
            if not categories:
                raise ReleaseHubError(f"COCO file {coco_file} has empty categories")
            min_cat_id = min(int(cat.get("id", -1)) for cat in categories)
            if min_cat_id != 0:
                raise ReleaseHubError(
                    f"DeepTrain COCO format requires category_id starting at 0 "
                    f"(found min id={min_cat_id} in {coco_file})"
                )
            cat_map = {int(cat["id"]): str(cat["name"]) for cat in categories}
            for cls_name in cat_map.values():
                object_counts.setdefault(cls_name, 0)
            for ann in annotations:
                cid = int(ann.get("category_id", -1))
                if cid not in cat_map:
                    raise ReleaseHubError(f"Unknown category_id {cid} in {coco_file}")
                cls_name = cat_map[cid]
                object_counts[cls_name] = object_counts.get(cls_name, 0) + 1
    else:
        raise ReleaseHubError(f"Unsupported label_format '{label_format}' (use cira-gt or coco)")

    classes = sorted(object_counts.keys())
    if not classes:
        raise ReleaseHubError(f"No classes discovered in labels under {labels_dir}")
    return classes, object_counts


def _collect_golden_hashes(app_dir: Path, dataset_store: Path) -> dict[str, str]:
    """Return {sha256: origin_description} for all golden images in store & app golden/."""
    golden_hashes: dict[str, str] = {}

    # 1. Registered golden datasets in datasets/datasets.json or dataset_store
    reg_file = app_dir / "datasets" / "datasets.json"
    if reg_file.is_file():
        reg = read_json(reg_file)
        for entry in reg.get("datasets", []):
            if entry.get("purpose") == "golden":
                m_path = dataset_store / entry["name"] / str(entry["version"]) / "manifest.json"
                if m_path.is_file():
                    manifest = read_json(m_path)
                    for f_item in manifest.get("files", []):
                        if Path(f_item["path"]).suffix.lower() in IMAGE_EXTENSIONS:
                            golden_hashes[f_item["sha256"]] = (
                                f"{entry['name']}@{entry['version']}:{f_item['path']}"
                            )

    # Also scan dataset_store manifests marked purpose == "golden"
    if dataset_store.is_dir():
        for m_path in dataset_store.glob("*/*/manifest.json"):
            try:
                manifest = read_json(m_path)
            except ReleaseHubError:
                continue
            if manifest.get("purpose") == "golden":
                for f_item in manifest.get("files", []):
                    if Path(f_item["path"]).suffix.lower() in IMAGE_EXTENSIONS:
                        golden_hashes.setdefault(
                            f_item["sha256"],
                            f"{manifest.get('name')}@{manifest.get('version')}:{f_item['path']}",
                        )

    # 2. Local app golden/ directory
    local_golden = app_dir / "golden"
    if local_golden.is_dir():
        for img in local_golden.rglob("*"):
            if img.is_file() and img.suffix.lower() in IMAGE_EXTENSIONS:
                rel = normalize_slashes(img.relative_to(app_dir))
                golden_hashes.setdefault(sha256_file(img), rel)

    return golden_hashes


def dataset_add(
    *,
    app_dir: Path,
    source_dir: Path,
    dataset_store: Path,
    name: str,
    purpose: str = "train",
    created_by: str = "dataset-steward",
    labeled_by: str = "dataset-steward",
    label_format: str = "cira-gt",
    contains_people: bool = False,
    retention_until: str | None = None,
    sites: list[str] | None = None,
) -> dict[str, Any]:
    """Register a new immutable dataset version into dataset_store and datasets.json."""
    validate_slug(name, "dataset name")
    if purpose not in {"train", "golden"}:
        raise ReleaseHubError(f"Invalid dataset purpose '{purpose}': must be 'train' or 'golden'")

    if contains_people and not retention_until:
        raise ReleaseHubError(
            "Dataset with contains_people=true must specify --retention-until (FR-G1 / PDPA)"
        )

    images_dir = source_dir / "images"
    labels_dir = source_dir / "labels"
    if not images_dir.is_dir():
        raise ReleaseHubError(f"Dataset source missing images/ directory: {images_dir}")

    image_files = sorted(
        [p for p in images_dir.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS]
    )
    if not image_files:
        raise ReleaseHubError(f"No image files found in {images_dir}")

    classes, object_counts = _parse_and_validate_labels(labels_dir, label_format)

    if purpose == "train":
        golden_hashes = _collect_golden_hashes(app_dir, dataset_store)
        overlaps: list[str] = []
        for img_path in image_files:
            digest = sha256_file(img_path)
            if digest in golden_hashes:
                rel_name = normalize_slashes(img_path.relative_to(source_dir))
                overlaps.append(f"{rel_name} (matches golden {golden_hashes[digest]})")
        if overlaps:
            raise ReleaseHubError(
                "Training dataset contains images overlapping with golden set (FR-G3): "
                + ", ".join(overlaps)
            )

    reg_path = app_dir / "datasets" / "datasets.json"
    if reg_path.is_file():
        registry = validate_file(reg_path, "datasets")
    else:
        registry = {"schema": 1, "datasets": []}

    existing_versions = [int(d["version"]) for d in registry["datasets"] if d["name"] == name]
    if (dataset_store / name).is_dir():
        for child in (dataset_store / name).iterdir():
            if child.is_dir() and child.name.isdigit():
                existing_versions.append(int(child.name))

    next_ver_int = (max(existing_versions) + 1) if existing_versions else 1
    next_version = str(next_ver_int)
    parent_ref = (
        {"name": name, "version": str(max(existing_versions))} if existing_versions else None
    )

    dest_dir = dataset_store / name / next_version
    if dest_dir.exists():
        raise ReleaseHubError(f"Dataset version directory already exists: {dest_dir}")

    dest_dir.mkdir(parents=True, exist_ok=False)
    manifest_files: list[dict[str, Any]] = []

    all_source_files = sorted(
        [p for p in source_dir.rglob("*") if p.is_file() and p.name != "manifest.json"],
        key=lambda p: normalize_slashes(p.relative_to(source_dir)),
    )

    for src_file in all_source_files:
        rel_str = normalize_slashes(src_file.relative_to(source_dir))
        dst_file = dest_dir / rel_str
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dst_file)
        manifest_files.append(
            {
                "path": rel_str,
                "sha256": sha256_file(dst_file),
                "size": dst_file.stat().st_size,
            }
        )

    manifest: dict[str, Any] = {
        "schema": 1,
        "name": name,
        "version": next_version,
        "created_at": utc_now_iso(),
        "created_by": created_by,
        "purpose": purpose,
        "classes": classes,
        "counts": {
            "images": len(image_files),
            "objects": object_counts,
        },
        "source": {
            "sites": sites or [],
            "collected_from": None,
            "collected_to": None,
        },
        "labeled_by": labeled_by,
        "label_format": label_format,
        "contains_people": contains_people,
        "retention_until": retention_until,
        "parent": parent_ref,
        "files": manifest_files,
    }
    validate_data(manifest, "dataset-manifest", source_label="generated dataset manifest")
    manifest_path = dest_dir / "manifest.json"
    atomic_write_json(manifest_path, manifest)
    manifest_hash = sha256_file(manifest_path)

    registry["datasets"].append(
        {
            "name": name,
            "version": next_version,
            "purpose": purpose,
            "counts": manifest["counts"],
            "manifest_sha256": manifest_hash,
            "contains_people": contains_people,
            "retention_until": retention_until,
            "removed_at": None,
        }
    )
    validate_data(registry, "datasets", source_label=str(reg_path))
    atomic_write_json(reg_path, registry)
    return manifest


def dataset_verify(
    *,
    app_dir: Path,
    dataset_store: Path,
    name: str | None = None,
    version: str | None = None,
) -> list[str]:
    """Verify dataset files and manifests in dataset_store against SHA-256 digests."""
    reg_path = app_dir / "datasets" / "datasets.json"
    targets: list[tuple[str, str, str | None]] = []

    if reg_path.is_file():
        reg = validate_file(reg_path, "datasets")
        for entry in reg["datasets"]:
            if name and entry["name"] != name:
                continue
            if version and entry["version"] != version:
                continue
            if entry.get("removed_at"):
                continue
            targets.append((entry["name"], entry["version"], entry["manifest_sha256"]))
    elif name and version:
        targets.append((name, version, None))

    if not targets:
        raise ReleaseHubError("No matching dataset versions found to verify")

    checked: list[str] = []
    errors: list[str] = []

    for ds_name, ds_ver, expected_manifest_sha in targets:
        ds_dir = dataset_store / ds_name / ds_ver
        manifest_path = ds_dir / "manifest.json"
        if not manifest_path.is_file():
            errors.append(f"{ds_name}@{ds_ver}: missing manifest.json")
            continue

        actual_manifest_sha = sha256_file(manifest_path)
        if expected_manifest_sha and actual_manifest_sha != expected_manifest_sha:
            errors.append(
                f"{ds_name}@{ds_ver}: manifest.json SHA-256 mismatch "
                f"(expected {expected_manifest_sha}, got {actual_manifest_sha})"
            )

        manifest = validate_file(manifest_path, "dataset-manifest")
        for f_item in manifest["files"]:
            file_path = ds_dir / f_item["path"]
            if not file_path.is_file():
                errors.append(f"{ds_name}@{ds_ver}: missing file '{f_item['path']}'")
                continue
            actual_sha = sha256_file(file_path)
            if actual_sha != f_item["sha256"]:
                errors.append(
                    f"{ds_name}@{ds_ver}: modified file '{f_item['path']}' "
                    f"(expected {f_item['sha256'][:12]}, got {actual_sha[:12]})"
                )
        checked.append(f"{ds_name}@{ds_ver}")

    if errors:
        raise ReleaseHubError("Dataset verification failed:\n  - " + "\n  - ".join(errors))
    return checked


def dataset_get(
    *,
    dataset_store: Path,
    name: str,
    version: str,
    out_dir: Path,
) -> Path:
    """Copy a verified dataset version from dataset_store into out_dir for training."""
    ds_dir = dataset_store / name / version
    manifest_path = ds_dir / "manifest.json"
    if not manifest_path.is_file():
        raise ReleaseHubError(f"Dataset {name}@{version} not found at {ds_dir}")

    manifest = validate_file(manifest_path, "dataset-manifest")
    out_dir.mkdir(parents=True, exist_ok=True)

    for f_item in manifest["files"]:
        src = ds_dir / f_item["path"]
        if not src.is_file():
            raise ReleaseHubError(f"Dataset file missing in store: {f_item['path']}")
        if sha256_file(src) != f_item["sha256"]:
            raise ReleaseHubError(f"Dataset file corrupted in store: {f_item['path']}")
        dst = out_dir / f_item["path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    shutil.copy2(manifest_path, out_dir / "manifest.json")
    return out_dir
