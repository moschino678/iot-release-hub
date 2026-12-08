"""Inspection, formatting, and governance validation of CiRA CORE .npj/.flow files."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from release_hub._io import ReleaseHubError, normalize_slashes

DEFAULT_ALLOWED_ROOTS = (
    "c:/release-hub/",
    "/opt/release-hub/",
    "current/",
    "models/",
)
FORBIDDEN_SEGMENTS = ("/desktop", "/downloads", "/documents", "..")


@dataclass(frozen=True)
class FlowBoxInfo:
    scene: str
    node_id: str
    box_type: str
    python_path: str | None = None
    auto_start: bool | None = None
    code: str | None = None
    config_paths: tuple[str, ...] = ()


def _parse_scene_data(scene_entry: dict[str, Any], flow_path: Path) -> dict[str, Any]:
    raw_data = scene_entry.get("data")
    if isinstance(raw_data, dict):
        return raw_data
    if isinstance(raw_data, str):
        try:
            parsed = json.loads(raw_data)
        except json.JSONDecodeError as exc:
            raise ReleaseHubError(
                f"Invalid nested scene JSON in {flow_path} "
                f"(scene '{scene_entry.get('name', '?')}'): {exc}"
            ) from exc
        if not isinstance(parsed, dict):
            raise ReleaseHubError(f"Scene data in {flow_path} must decode to a JSON object")
        return parsed
    raise ReleaseHubError(f"Missing or invalid 'data' field in scene of {flow_path}")


def inspect_flow(flow_path: Path) -> list[FlowBoxInfo]:
    """Parse a CiRA CORE .npj/.flow file and extract all nodes across scenes."""
    try:
        outer = json.loads(flow_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ReleaseHubError(f"Flow file not found: {flow_path}") from exc
    except json.JSONDecodeError as exc:
        raise ReleaseHubError(f"Flow file is not valid JSON ({flow_path}): {exc}") from exc

    if not isinstance(outer, dict) or not isinstance(outer.get("scene_array"), list):
        raise ReleaseHubError(f"Flow file {flow_path} missing 'scene_array' list")

    boxes: list[FlowBoxInfo] = []
    for scene in outer["scene_array"]:
        if not isinstance(scene, dict):
            raise ReleaseHubError(f"Invalid scene entry in {flow_path}")
        scene_name = str(scene.get("name", "Main"))
        graph = _parse_scene_data(scene, flow_path)
        nodes = graph.get("nodes", [])
        if not isinstance(nodes, list):
            raise ReleaseHubError(f"'nodes' in scene '{scene_name}' of {flow_path} must be a list")

        for node in nodes:
            if not isinstance(node, dict):
                continue
            node_id = str(node.get("id", "<unnamed>"))
            model = node.get("model") or {}
            box_type = str(model.get("name", "Unknown"))
            mdata = model.get("data") or {}

            py_path: str | None = None
            auto_start: bool | None = None
            code: str | None = None
            cfg_paths: list[str] = []

            if box_type == "Python+":
                if "python_path" in mdata:
                    py_path = str(mdata["python_path"])
                auto_start = bool(mdata.get("auto_start", False))
                code = str(mdata.get("code", ""))
            elif box_type == "DeepDetect":
                for entry in mdata.get("map_det_cfgs") or []:
                    if isinstance(entry, dict) and "config_path" in entry:
                        cfg_paths.append(str(entry["config_path"]))
                if "config_path" in mdata and isinstance(mdata["config_path"], str):
                    cfg_paths.append(mdata["config_path"])

            boxes.append(
                FlowBoxInfo(
                    scene=scene_name,
                    node_id=node_id,
                    box_type=box_type,
                    python_path=py_path,
                    auto_start=auto_start,
                    code=code,
                    config_paths=tuple(cfg_paths),
                )
            )
    return boxes


def expand_flow_for_review(flow_path: Path) -> str:
    """Expand nested scene JSON strings into multi-line objects for Git PR diffs (WP-13)."""
    outer = json.loads(flow_path.read_text(encoding="utf-8"))
    expanded_scenes = []
    for scene in outer.get("scene_array", []):
        copied = dict(scene)
        copied["data"] = _parse_scene_data(scene, flow_path)
        expanded_scenes.append(copied)
    result = dict(outer)
    result["scene_array"] = expanded_scenes
    return json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _normalize_code(code: str) -> str:
    lines = [
        line.strip()
        for line in code.replace("\r\n", "\n").split("\n")
        if line.strip() and not line.strip().startswith("#")
    ]
    return "\n".join(lines)


def _is_path_allowed(raw_path: str, allowed_roots: tuple[str, ...]) -> bool:
    norm = normalize_slashes(raw_path).strip().lower()
    if not norm:
        return False
    for bad in FORBIDDEN_SEGMENTS:
        if bad in norm:
            return False
    return any(norm.startswith(prefix.lower()) for prefix in allowed_roots)


def check_flows(
    target: Path,
    *,
    shim_path: Path | None = None,
    allowed_roots: tuple[str, ...] = DEFAULT_ALLOWED_ROOTS,
) -> list[str]:
    """Validate all .npj / .flow files under target against FR-P1 governance rules.

    Raises ReleaseHubError detailing all violations if any check fails.
    """
    if target.is_file():
        flow_files = [target]
        base_dir = target.parent
    elif target.is_dir():
        flow_files = sorted(
            [p for p in target.rglob("*") if p.is_file() and p.suffix.lower() in {".npj", ".flow"}]
        )
        base_dir = target
    else:
        raise ReleaseHubError(f"Flow path does not exist: {target}")

    if not flow_files:
        raise ReleaseHubError(f"No .npj or .flow files found in {target}")

    resolved_shim = shim_path
    if resolved_shim is None:
        candidate = base_dir / "python_plus_shim.py"
        if candidate.is_file():
            resolved_shim = candidate

    expected_shim_norm: str | None = None
    if resolved_shim is not None and resolved_shim.is_file():
        expected_shim_norm = _normalize_code(resolved_shim.read_text(encoding="utf-8"))

    violations: list[str] = []

    for flow_file in flow_files:
        boxes = inspect_flow(flow_file)
        is_golden_flow = flow_file.name.lower().startswith("golden")
        python_boxes = [b for b in boxes if b.box_type == "Python+"]

        if not is_golden_flow and not python_boxes:
            violations.append(
                f"{flow_file.name}: deployable flow must contain at least one Python+ box "
                "with shim for heartbeat reporting"
            )

        for box in boxes:
            if box.box_type == "Python+":
                if box.auto_start is not True:
                    violations.append(
                        f"{flow_file.name} [box={box.node_id}]: Python+ auto_start must be true"
                    )
                if box.python_path and not _is_path_allowed(box.python_path, allowed_roots):
                    violations.append(
                        f"{flow_file.name} [box={box.node_id}]: python_path '{box.python_path}' "
                        "is outside allowed root"
                    )

                actual_code = _normalize_code(box.code or "")
                if expected_shim_norm is not None:
                    if actual_code != expected_shim_norm:
                        violations.append(
                            f"{flow_file.name} [box={box.node_id}]: Python+ code does not match "
                            "approved python_plus_shim.py"
                        )
                else:
                    lines = actual_code.split("\n") if actual_code else []
                    forbidden_tokens = (
                        "class ",
                        "import os",
                        "subprocess",
                        "eval(",
                        "exec(",
                    )
                    non_handler_defs = [
                        ln
                        for ln in lines
                        if ln.startswith("def ") and not ln.startswith("def handle_request(")
                    ]
                    if (
                        not lines
                        or len(lines) > 6
                        or ".handlers import" not in actual_code
                        or non_handler_defs
                        or any(tok in actual_code for tok in forbidden_tokens)
                    ):
                        violations.append(
                            f"{flow_file.name} [box={box.node_id}]: Python+ box contains "
                            "non-shim business logic"
                        )

            elif box.box_type == "DeepDetect":
                for cfg_path in box.config_paths:
                    if not _is_path_allowed(cfg_path, allowed_roots):
                        violations.append(
                            f"{flow_file.name} [box={box.node_id}]: DeepDetect config_path "
                            f"'{cfg_path}' is outside allowed root"
                        )

    if violations:
        joined = "\n  - ".join(violations)
        raise ReleaseHubError(f"Flow governance check failed:\n  - {joined}")

    return [str(f) for f in flow_files]
