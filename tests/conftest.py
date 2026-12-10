"""Pytest configuration ensuring d:\\ciracore is isolated from any global packages."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
SITE_ROOT = REPO_ROOT / "site"

# Purge any preloaded release_hub modules from global Python environment
for mod_name in list(sys.modules.keys()):
    if mod_name.startswith(("release_hub", "hub")):
        del sys.modules[mod_name]

for p in (str(REPO_ROOT), str(SRC_ROOT)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)

os.environ["RHUB_PLATFORM_ROOT"] = str(REPO_ROOT)

import pytest  # noqa: E402

import release_hub  # noqa: E402
from release_hub._io import atomic_write_json  # noqa: E402
from release_hub.app import init_app  # noqa: E402

assert Path(release_hub.__file__).resolve().is_relative_to(SRC_ROOT.resolve()), (
    f"Imported release_hub from unexpected path: {release_hub.__file__}"
)


def git_commit_all(repo_dir: Path, message: str = "Initial commit") -> None:
    """Initialize git repo (if needed) and commit all files cleanly for deterministic builds."""
    if not (repo_dir / ".git").is_dir():
        subprocess.run(
            ["git", "init", "-b", "main"], cwd=str(repo_dir), check=True, capture_output=True
        )
        subprocess.run(
            ["git", "config", "user.email", "test@release-hub.local"],
            cwd=str(repo_dir),
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test Runner"],
            cwd=str(repo_dir),
            check=True,
            capture_output=True,
        )
    subprocess.run(["git", "add", "-A"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", message],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
    )


def bump_app_version(app_dir: Path, app_name: str, new_version: str) -> None:
    """Update app.json and package __version__ then commit."""
    app_json = app_dir / "app.json"
    import json

    doc = json.loads(app_json.read_text(encoding="utf-8"))
    doc["version"] = new_version
    atomic_write_json(app_json, doc)

    pkg = app_name.replace("-", "_")
    init_py = app_dir / "src" / pkg / "__init__.py"
    init_py.write_text(
        f'"""Application handlers package."""\n\n__version__ = "{new_version}"\n',
        encoding="utf-8",
    )
    git_commit_all(app_dir, f"Release {new_version}")


@pytest.fixture(autouse=True)
def _isolate_site_trusted_keys(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Isolate unit tests from live machine site/trusted_keys.json unless overridden."""
    keys_dir = tmp_path_factory.mktemp("trusted-keys")
    default_keys = keys_dir / "trusted_keys.json"
    default_keys.write_text(
        '{"schema": 1, "require_signature": false, "keys": {}}\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("RELEASE_HUB_TRUSTED_KEYS", str(default_keys))


@pytest.fixture()
def sample_app_repo(tmp_path: Path) -> Path:
    """Create a clean, git-committed sample CiRA CORE application repo."""
    app_dir = tmp_path / "box-inspect-repo"
    app_dir.mkdir(parents=True)
    init_app(app_dir, "box-inspect", cira_build="1.9.4@260516")
    git_commit_all(app_dir, "Initialize box-inspect 0.1.0")
    return app_dir
