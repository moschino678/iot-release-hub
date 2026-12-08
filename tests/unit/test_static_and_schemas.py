"""Static checks, JSON Schema validation, UI terminology, and stdlib isolation tests."""

from __future__ import annotations

import ast
import json
import re
import sys

import jsonschema

from release_hub._io import platform_root
from release_hub.schema import validate_file

FORBIDDEN_UI_TERMS = (
    "bundle",
    "hash",
    "manifest",
    "rollback",
    "deploy",
    "checksum",
    "restart",
)


def test_all_schemas_and_examples_valid() -> None:
    """Every JSON Schema in schemas/ must be valid Draft 2020-12 and validate its example."""
    root = platform_root()
    schemas_dir = root / "schemas"
    examples_dir = schemas_dir / "examples"

    schema_files = sorted(schemas_dir.glob("*.schema.json"))
    assert len(schema_files) == 13

    for sf in schema_files:
        schema_doc = json.loads(sf.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema_doc)
        name = sf.name[: -len(".schema.json")]
        example_file = examples_dir / f"{name}.json"
        assert example_file.is_file(), f"Missing example for schema {name}"
        validate_file(example_file, name)


def test_site_and_runtime_use_stdlib_only_tc_n04() -> None:
    """TC-N04 (NFR-5): site/ and src/release_hub_runtime/ must import ONLY Python stdlib."""
    root = platform_root()
    stdlib_names = set(sys.stdlib_module_names) | {"__future__"}
    site_siblings = {p.stem for p in (root / "site").glob("*.py")}

    for py_file in sorted((root / "site").rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top in stdlib_names or top in site_siblings, (
                        f"Forbidden non-stdlib import '{alias.name}' in {py_file}"
                    )
                    assert top != "release_hub", f"site/ must not import release_hub ({py_file})"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top in stdlib_names or top in site_siblings, (
                    f"Forbidden non-stdlib from-import '{node.module}' in {py_file}"
                )
                assert top != "release_hub", f"site/ must not import release_hub ({py_file})"

    runtime_siblings = {"release_hub_runtime"} | {
        p.stem for p in (root / "src" / "release_hub_runtime").glob("*.py")
    }
    for py_file in sorted((root / "src" / "release_hub_runtime").rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top in stdlib_names or top in runtime_siblings, (
                        f"Forbidden non-stdlib import '{alias.name}' in {py_file}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top in stdlib_names or top in runtime_siblings, (
                    f"Forbidden non-stdlib from-import '{node.module}' in {py_file}"
                )


def test_updater_ui_no_forbidden_terms_and_three_part_errors_tc_n06_tc_u13() -> None:
    """TC-N06 & TC-U13: Thai Updater UI has no forbidden dev words, no '!', and 3-part errors."""
    root = platform_root()
    messages_path = root / "site" / "ui" / "messages.json"
    index_html_path = root / "site" / "ui" / "index.html"

    messages = json.loads(messages_path.read_text(encoding="utf-8"))
    errors = messages["errors"]
    expected_codes = {
        "E-STORE",
        "E-HASH",
        "E-SIGN",
        "E-BUILD",
        "E-SITE",
        "E-DISK",
        "E-STOP",
        "E-INSTALL",
        "E-START",
        "E-HEALTH",
        "E-ROLLBACK",
        "E-SCHEMA",
    }
    assert expected_codes.issubset(set(errors.keys()))

    all_thai_strings: list[str] = []
    all_thai_strings.extend(messages["states"].values())
    all_thai_strings.extend(messages["steps"].values())

    for code, entry in errors.items():
        assert set(entry.keys()) == {"message", "machine_state", "next_action"}, (
            f"Error {code} must contain 3 parts: message, machine_state, next_action"
        )
        for part in entry.values():
            assert part.strip(), f"Empty error message part in {code}"
            all_thai_strings.append(part)

    for text in all_thai_strings:
        lowered = text.lower()
        assert "!" not in lowered, f"Exclamation mark prohibited by design system: {text}"
        for term in FORBIDDEN_UI_TERMS:
            assert term not in lowered, f"Forbidden developer term '{term}' found in: {text}"

    html_lower = index_html_path.read_text(encoding="utf-8").lower()
    for term in FORBIDDEN_UI_TERMS:
        assert term not in html_lower, f"Forbidden developer term '{term}' found in index.html"


def test_updater_ui_touch_targets_and_offline_assets_tc_n07_tc_n08() -> None:
    """TC-N07 & TC-N08: Buttons >= 44px height, focus ring defined, zero external CDN URLs."""
    root = platform_root()
    css_text = (root / "site" / "ui" / "app.css").read_text(encoding="utf-8")
    html_text = (root / "site" / "ui" / "index.html").read_text(encoding="utf-8")

    match = re.search(r"min-height:\s*(\d+)px", css_text)
    assert match is not None and int(match.group(1)) >= 44
    assert ":focus-visible" in css_text
    assert "2px solid var(--brand)" in css_text
    assert "fonts.googleapis.com" not in css_text
    assert "fonts.googleapis.com" not in html_text
    assert "http://" not in html_text and "https://" not in html_text
    assert "<div onclick" not in html_text


def test_no_secrets_in_repository_tc_n03() -> None:
    """TC-N03 (NFR-3): Static secret scan across project source files."""
    root = platform_root()
    secret_patterns = [
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        re.compile(r"ghp_[A-Za-z0-9]{36}"),
        re.compile(r"AKIA[0-9A-Z]{16}"),
    ]
    for folder in ("src", "site", "hub", "pipelines", "schemas"):
        for f in (root / folder).rglob("*"):
            if not f.is_file() or "__pycache__" in f.parts:
                continue
            content = f.read_text(encoding="utf-8", errors="ignore")
            for pat in secret_patterns:
                assert not pat.search(content), f"Potential secret detected in {f}"
