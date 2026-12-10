"""Application configuration loader and `rhub app init` scaffolding."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from release_hub._io import (
    ReleaseHubError,
    atomic_write_json,
    atomic_write_text,
    platform_root,
    validate_slug,
)
from release_hub.schema import validate_file


def current_platform_version() -> str:
    """Read platform VERSION file."""
    ver_file = platform_root() / "VERSION"
    if ver_file.is_file():
        return ver_file.read_text(encoding="utf-8").strip()
    return "0.1.0"


def load_app_config(app_dir: Path) -> dict[str, Any]:
    """Load and schema-validate <app_dir>/app.json."""
    app_json = app_dir / "app.json"
    return validate_file(app_json, "app")


def default_shim_code(pkg_name: str) -> str:
    """Return canonical Python+ box shim code for an application package."""
    return (
        f"from {pkg_name}.handlers import on_start, process\n"
        "on_start()\n\n\n"
        "def handle_request(req):\n"
        "    payload, img = getReqData(req)\n"
        "    return makeRespData(process(payload), img)\n"
    )


def build_sample_flow_npj(shim_code: str) -> dict[str, Any]:
    """Build a valid CiRA CORE 1.9.4@260516 .npj flow with a compliant Python+ node."""
    scene_graph = {
        "nodes": [
            {
                "id": "{9127deef-7a8d-479d-9da6-6ce5587429c8}",
                "ngo": {"comment": {"data": "", "show": False}},
                "position": {"x": 240, "y": 160},
                "model": {
                    "name": "Python+",
                    "data": {
                        "caption": "Python+",
                        "icon": "",
                        "python_path": "C:/release-hub/python/Scripts/python.exe",
                        "auto_start": True,
                        "not_use_image": False,
                        "code": shim_code,
                        "editor_setting": {},
                    },
                },
            }
        ],
        "connections": [],
        "scene_data": {
            "flow_view_pos_x": 65,
            "flow_view_pos_y": 167,
            "flow_view_scale": 1.0,
        },
    }
    return {
        "scene_array": [
            {
                "name": "Main",
                "data": json.dumps(scene_graph, ensure_ascii=False),
            }
        ]
    }


def init_app(target_dir: Path, app_name: str, cira_build: str = "1.9.4@260516") -> Path:
    """Create standard CiRA CORE application repository layout (`rhub app init <name>`)."""
    validate_slug(app_name, "application name")
    pkg_name = app_name.replace("-", "_")
    plat_ver = current_platform_version()

    planned_files = [
        target_dir / "app.json",
        target_dir / "pyproject.toml",
        target_dir / "requirements.lock",
        target_dir / ".github" / "workflows" / "release.yml",
        target_dir / "flows" / "python_plus_shim.py",
        target_dir / "flows" / "main.npj",
        target_dir / "src" / pkg_name / "__init__.py",
        target_dir / "src" / pkg_name / "handlers.py",
        target_dir / "tests" / "test_handlers.py",
        target_dir / "models" / "models.json",
        target_dir / "datasets" / "datasets.json",
        target_dir / "config" / "sites" / "plant-a-line-1.json",
    ]
    existing = [str(p) for p in planned_files if p.exists()]
    if existing:
        raise ReleaseHubError(
            f"Cannot initialize application: files already exist: {', '.join(existing)}"
        )

    shim = default_shim_code(pkg_name)

    atomic_write_json(
        target_dir / "app.json",
        {
            "schema": 1,
            "name": app_name,
            "version": "0.1.0",
            "platform": plat_ver,
            "cira_core_builds": [cira_build],
            "python": "3.10",
            "main_flow": "flows/main.npj",
            "golden": [],
        },
    )

    atomic_write_text(
        target_dir / "pyproject.toml",
        (
            "[build-system]\n"
            'requires = ["setuptools>=65.0", "wheel"]\n'
            'build-backend = "setuptools.build_meta"\n\n'
            "[project]\n"
            f'name = "{app_name}"\n'
            'version = "0.1.0"\n'
            'requires-python = ">=3.10"\n'
            "dependencies = []\n\n"
            "[tool.setuptools.packages.find]\n"
            'where = ["src"]\n'
        ),
    )

    atomic_write_text(
        target_dir / "requirements.lock",
        "# Locked Python packages required inside CiRA CORE Python environment\n",
    )

    atomic_write_text(target_dir / "flows" / "python_plus_shim.py", shim)
    atomic_write_json(target_dir / "flows" / "main.npj", build_sample_flow_npj(shim))

    atomic_write_text(
        target_dir / "src" / pkg_name / "__init__.py",
        '"""Application handlers package."""\n\n__version__ = "0.1.0"\n',
    )
    atomic_write_text(
        target_dir / "src" / pkg_name / "handlers.py",
        (
            '"""Handlers invoked by CiRA CORE Python+ shim."""\n\n'
            "from __future__ import annotations\n\n"
            "from typing import Any\n\n"
            "from release_hub_runtime import heartbeat\n\n"
            f"from {pkg_name} import __version__\n\n\n"
            "def on_start() -> None:\n"
            "    try:\n"
            "        heartbeat.start_periodic(\n"
            f'            package_version=__version__, app_name="{app_name}"\n'
            "        )\n"
            "    except FileNotFoundError:\n"
            "        pass\n\n\n"
            "def process(payload: dict[str, Any]) -> dict[str, Any]:\n"
            '    return {"ok": True, "version": __version__, "input": payload}\n'
        ),
    )

    atomic_write_text(
        target_dir / "tests" / "test_handlers.py",
        (
            f"from {pkg_name}.handlers import process\n\n\n"
            "def test_process_returns_ok() -> None:\n"
            '    result = process({"sample": 1})\n'
            '    assert result["ok"] is True\n'
        ),
    )

    atomic_write_json(target_dir / "models" / "models.json", {"schema": 1, "models": []})
    (target_dir / "models" / "cards").mkdir(parents=True, exist_ok=True)
    atomic_write_json(target_dir / "datasets" / "datasets.json", {"schema": 1, "datasets": []})
    (target_dir / "golden").mkdir(parents=True, exist_ok=True)

    atomic_write_json(
        target_dir / "config" / "sites" / "plant-a-line-1.json",
        {
            "schema": 1,
            "site": "plant-a-line-1",
            "channel": "staging",
            "owner": None,
            "description": "Default staging site",
            "params": {},
        },
    )

    atomic_write_text(
        target_dir / ".github" / "workflows" / "release.yml",
        (
            "name: Release CiRA Application\n\n"
            "on:\n"
            "  push:\n"
            "    branches: [main]\n"
            '    tags: ["v*"]\n'
            "  pull_request:\n"
            "    branches: [main]\n\n"
            "jobs:\n"
            "  release:\n"
            f"    uses: <owner>/iot-release-hub/.github/workflows/app-release.yml@v{plat_ver}\n"
            "    with:\n"
            "      runner_label: cira-build\n"
            '      store: "D:\\\\ReleaseStore"\n'
            '      model_store: "D:\\\\ModelStore"\n'
            '      dataset_store: "D:\\\\DatasetStore"\n'
            "    secrets: inherit\n"
        ),
    )

    return target_dir
