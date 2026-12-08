"""Golden image set evaluation against a running CiRA CORE test flow (FR-P3, FR-G7)."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from release_hub._io import ReleaseHubError, atomic_write_json, read_json


class GoldenConnectionError(Exception):
    """Raised when the CiRA CORE golden evaluation flow cannot be reached (exit code 3)."""


PredictorFn = Callable[[Path], dict[str, int]]


def _load_expected_counts(set_dir: Path) -> tuple[list[tuple[Path, dict[str, int]]], set[str]]:
    """Load golden image list and expected object counts from expected.json or labels/*.gt."""
    if not set_dir.is_dir():
        raise ReleaseHubError(f"Golden set directory not found: {set_dir}")

    expected_json = set_dir / "expected.json"
    items: list[tuple[Path, dict[str, int]]] = []
    all_classes: set[str] = set()

    if expected_json.is_file():
        doc = read_json(expected_json)
        raw_cases = doc.get("images", doc) if isinstance(doc, dict) else doc
        if not isinstance(raw_cases, list):
            raise ReleaseHubError(f"Invalid expected.json format in {expected_json}")
        for entry in raw_cases:
            img_rel = entry["file"]
            img_path = set_dir / img_rel
            if not img_path.is_file():
                raise ReleaseHubError(f"Golden image missing: {img_path}")
            counts = {str(k): int(v) for k, v in (entry.get("counts") or {}).items()}
            all_classes.update(counts.keys())
            items.append((img_path, counts))
    else:
        gt_files = (
            sorted((set_dir / "labels").glob("*.gt")) if (set_dir / "labels").is_dir() else []
        )
        if not gt_files:
            gt_files = sorted(set_dir.glob("*.gt"))
        if not gt_files:
            raise ReleaseHubError(
                f"Golden set {set_dir} must contain expected.json or a .gt label file"
            )
        for gt_file in gt_files:
            entries = read_json(gt_file)
            for item in entries:
                fname = item["filename"]
                candidate = set_dir / "images" / fname
                if not candidate.is_file():
                    candidate = set_dir / fname
                if not candidate.is_file():
                    raise ReleaseHubError(f"Golden image '{fname}' missing in {set_dir}")
                counts: dict[str, int] = {}
                for obj in item.get("obj_array", []):
                    cls_name = str(obj["label"])
                    counts[cls_name] = counts.get(cls_name, 0) + 1
                    all_classes.add(cls_name)
                items.append((candidate, counts))

    if not items:
        raise ReleaseHubError(f"Golden set {set_dir} contains zero evaluation cases")
    return items, all_classes


def _http_predictor(endpoint: str, timeout: float = 15.0) -> PredictorFn:
    """Create an HTTP JSON predictor compatible with CiRA CORE golden_detect HTTP bridge."""

    def _call(image_path: Path) -> dict[str, int]:
        encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
        body = json.dumps({"filename": image_path.name, "image_base64": encoded}).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise GoldenConnectionError(
                f"Cannot reach CiRA CORE golden flow at {endpoint}: {exc}"
            ) from exc
        except json.JSONDecodeError as exc:
            raise GoldenConnectionError(
                f"Invalid JSON response from golden flow at {endpoint}: {exc}"
            ) from exc

        # Extract payload.DeepDetect.counts or top-level counts (missing class = 0)
        payload = raw.get("payload", raw) if isinstance(raw, dict) else {}
        deep = payload.get("DeepDetect", payload) if isinstance(payload, dict) else {}
        counts_raw = deep.get("counts", {}) if isinstance(deep, dict) else {}
        return {str(k): int(v) for k, v in counts_raw.items()}

    return _call


def evaluate_golden_set(
    *,
    set_dir: Path,
    flow_endpoint: str | None = None,
    predictor: PredictorFn | None = None,
    min_accuracy: float = 1.0,
    per_class_min: float | None = None,
    out_file: Path | None = None,
) -> dict[str, Any]:
    """Run golden image set evaluation and enforce overall & per-class accuracy gates."""
    if predictor is None:
        if not flow_endpoint:
            raise GoldenConnectionError("No --flow-endpoint provided and no predictor attached")
        predictor = _http_predictor(flow_endpoint)

    cases, known_classes = _load_expected_counts(set_dir)

    passed_images = 0
    class_total: dict[str, int] = {c: 0 for c in sorted(known_classes)}
    class_correct: dict[str, int] = {c: 0 for c in sorted(known_classes)}
    mismatches: list[dict[str, Any]] = []

    for img_path, expected_counts in cases:
        actual_counts = predictor(img_path)
        involved_classes = (
            set(known_classes) | set(expected_counts.keys()) | set(actual_counts.keys())
        )
        img_ok = True
        for cls_name in sorted(involved_classes):
            exp_val = int(expected_counts.get(cls_name, 0))
            act_val = int(actual_counts.get(cls_name, 0))
            class_total[cls_name] = class_total.get(cls_name, 0) + 1
            if exp_val == act_val:
                class_correct[cls_name] = class_correct.get(cls_name, 0) + 1
            else:
                img_ok = False

        if img_ok:
            passed_images += 1
        else:
            mismatches.append(
                {
                    "image": img_path.name,
                    "expected": expected_counts,
                    "actual": actual_counts,
                }
            )

    total_images = len(cases)
    accuracy = passed_images / total_images
    per_class = {
        cls: (class_correct[cls] / class_total[cls] if class_total[cls] > 0 else 1.0)
        for cls in sorted(class_total.keys())
    }

    result_doc: dict[str, Any] = {
        "total_images": total_images,
        "passed_images": passed_images,
        "accuracy": round(accuracy, 6),
        "per_class": {k: round(v, 6) for k, v in per_class.items()},
        "mismatches": mismatches,
    }

    if out_file is not None:
        atomic_write_json(out_file, result_doc)

    effective_class_min = per_class_min if per_class_min is not None else min_accuracy
    failed_classes = [
        f"{cls}={score:.3f} (< {effective_class_min:.3f})"
        for cls, score in per_class.items()
        if score < effective_class_min
    ]

    if accuracy < min_accuracy or failed_classes:
        bad_imgs = ", ".join(m["image"] for m in mismatches[:10])
        reason_parts = []
        if accuracy < min_accuracy:
            reason_parts.append(f"overall accuracy {accuracy:.3f} < {min_accuracy:.3f}")
        if failed_classes:
            reason_parts.append("per-class below threshold: " + ", ".join(failed_classes))
        if bad_imgs:
            reason_parts.append(f"mismatched images: {bad_imgs}")
        raise ReleaseHubError("Golden set evaluation failed: " + "; ".join(reason_parts))

    return result_doc
