"""JSON Schema (Draft 2020-12) validation wrapper for cross-boundary files."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import jsonschema

from release_hub._io import ReleaseHubError, platform_root, read_json


class SchemaValidationError(ReleaseHubError):
    """Raised when a JSON document violates its contract schema."""


@lru_cache(maxsize=32)
def load_schema(schema_name: str) -> dict[str, Any]:
    """Load schemas/<schema_name>.schema.json from platform root."""
    filename = schema_name if schema_name.endswith(".schema.json") else f"{schema_name}.schema.json"
    schema_path = platform_root() / "schemas" / filename
    if not schema_path.is_file():
        raise ReleaseHubError(f"Schema definition not found: {schema_path}")
    return json.loads(schema_path.read_text(encoding="utf-8"))


def validate_data(payload: Any, schema_name: str, source_label: str = "<memory>") -> None:
    """Validate payload against schema_name using Draft 2020-12 rules."""
    schema = load_schema(schema_name)
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(payload), key=lambda err: list(err.absolute_path))
    if errors:
        first = errors[0]
        field_path = ".".join(str(part) for part in first.absolute_path) or "<root>"
        raise SchemaValidationError(
            f"Schema '{schema_name}' validation failed in {source_label} "
            f"at '{field_path}': {first.message}"
        )


def validate_file(file_path: Path, schema_name: str) -> Any:
    """Read and validate a JSON file against schema_name, returning parsed data."""
    payload = read_json(file_path)
    validate_data(payload, schema_name, source_label=str(file_path))
    return payload
