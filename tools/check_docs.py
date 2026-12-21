"""Validate documentation registry, ADR index, links, and Git-only CI/CD terminology."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = REPO_ROOT / "docs"

FORBIDDEN_AZURE_TERMS = (
    "Azure DevOps",
    "Azure Pipelines",
    "Azure Repos",
    "Azure Artifacts",
    "Azure Blob",
    "dev.azure.com",
    "azure-pipelines.yml",
)

REGISTRY_ROW_RE = re.compile(r"^\|\s*(RH-[A-Z]{3}-\d{3})\s*\|\s*`([^`]+)`\s*\|")
ADR_ROW_RE = re.compile(r"^\|\s*\[ADR-(\d{4})\]\((\d{4}-[^)]+\.md)\)\s*\|")
FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")


def _find_edge_binary() -> str | None:
    on_path = shutil.which("msedge") or shutil.which("microsoft-edge")
    if on_path:
        return on_path
    candidates = (
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    )
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def render_diagram_png() -> list[str]:
    errors: list[str] = []
    edge = _find_edge_binary()
    if not edge:
        errors.append("Microsoft Edge not found; cannot render docs/architecture-diagram.png")
        return errors

    html_path = DOCS_DIR / "architecture-diagram.html"
    png_path = DOCS_DIR / "architecture-diagram.png"
    cmd = [
        edge,
        "--headless",
        "--disable-gpu",
        "--hide-scrollbars",
        "--window-size=1600,900",
        f"--screenshot={png_path}",
        html_path.resolve().as_uri(),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not png_path.is_file():
        detail = (proc.stderr or proc.stdout).strip()
        errors.append(f"Edge headless screenshot failed (rc={proc.returncode}): {detail}")
    else:
        rel_png = png_path.relative_to(REPO_ROOT)
        size = png_path.stat().st_size
        print(f"[OK] Rendered {rel_png} ({size} bytes)")
    return errors


def check_document_registry() -> list[str]:
    errors: list[str] = []
    control_file = DOCS_DIR / "00-document-control.md"
    if not control_file.is_file():
        return ["Missing docs/00-document-control.md"]

    rows: list[tuple[str, str]] = []
    for line in control_file.read_text(encoding="utf-8").splitlines():
        match = REGISTRY_ROW_RE.match(line.strip())
        if match:
            rows.append((match.group(1), match.group(2)))

    if len(rows) < 37:
        errors.append(f"Expected at least 37 registered RH-* docs, found {len(rows)}")

    for doc_id, rel_path in rows:
        target = DOCS_DIR / rel_path
        if not target.is_file():
            errors.append(f"Registered document {doc_id} missing file: docs/{rel_path}")
            continue
        text = target.read_text(encoding="utf-8")
        if doc_id not in text:
            errors.append(f"File docs/{rel_path} does not contain its document ID {doc_id}")

    return errors


def check_adr_index() -> list[str]:
    errors: list[str] = []
    adr_dir = DOCS_DIR / "03-design" / "adr"
    readme = adr_dir / "README.md"
    if not readme.is_file():
        return ["Missing docs/03-design/adr/README.md"]

    rows: list[tuple[str, str]] = []
    for line in readme.read_text(encoding="utf-8").splitlines():
        match = ADR_ROW_RE.match(line.strip())
        if match:
            rows.append((match.group(1), match.group(2)))

    if len(rows) < 10:
        errors.append(f"Expected 10 ADRs in docs/03-design/adr/README.md, found {len(rows)}")

    for num, filename in rows:
        adr_file = adr_dir / filename
        if not adr_file.is_file():
            errors.append(f"ADR-{num} missing file: docs/03-design/adr/{filename}")
            continue
        text = adr_file.read_text(encoding="utf-8")
        expected_id = f"ADR-{num}"
        if expected_id not in text:
            errors.append(f"ADR file {filename} missing header ID {expected_id}")

    return errors


def check_markdown_links(require_png: bool) -> list[str]:
    errors: list[str] = []
    for md_file in sorted(DOCS_DIR.rglob("*.md")):
        stripped = FENCED_CODE_RE.sub("", md_file.read_text(encoding="utf-8"))
        for match in MD_LINK_RE.finditer(stripped):
            raw_target = match.group(1).strip()
            if not raw_target or raw_target.startswith(("#", "http://", "https://", "mailto:")):
                continue
            clean_target = raw_target.split("#", 1)[0].strip()
            if not clean_target:
                continue
            resolved = (md_file.parent / clean_target).resolve()
            if not resolved.exists():
                if resolved.name == "architecture-diagram.png" and not require_png:
                    continue
                rel_md = md_file.relative_to(REPO_ROOT)
                errors.append(f"Broken link in {rel_md}: '{raw_target}' -> {resolved}")
    return errors


def check_no_azure_leftovers() -> list[str]:
    errors: list[str] = []
    scan_roots = (
        DOCS_DIR,
        REPO_ROOT / "schemas",
        REPO_ROOT / "src",
        REPO_ROOT / "site",
        REPO_ROOT / "hub",
        REPO_ROOT / ".github",
        REPO_ROOT / "architecture-diagram.html",
        REPO_ROOT / "enterprise-architecture.html",
        REPO_ROOT / "README.md",
    )
    suffixes = {".md", ".html", ".json", ".py", ".yml", ".yaml"}

    files_to_scan: list[Path] = []
    for item in scan_roots:
        if item.is_file():
            files_to_scan.append(item)
        elif item.is_dir():
            for child in sorted(item.rglob("*")):
                if child.is_file() and child.suffix.lower() in suffixes:
                    files_to_scan.append(child)

    for path in files_to_scan:
        text = path.read_text(encoding="utf-8")
        for term in FORBIDDEN_AZURE_TERMS:
            if term.lower() in text.lower():
                rel = path.relative_to(REPO_ROOT)
                errors.append(f"Legacy Azure reference '{term}' found in {rel}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate IoT Release Hub documentation suite."
    )
    parser.add_argument(
        "--render-png",
        action="store_true",
        help="Render docs/architecture-diagram.png via headless Edge.",
    )
    args = parser.parse_args(argv)

    errors: list[str] = []
    if args.render_png:
        errors.extend(render_diagram_png())

    errors.extend(check_document_registry())
    errors.extend(check_adr_index())
    errors.extend(check_markdown_links(require_png=args.render_png))
    errors.extend(check_no_azure_leftovers())

    if errors:
        print("DOCUMENTATION CHECK FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("[OK] All 37 registered RH-* documents, 10 ADRs, links, and Git-only checks passed!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
