"""Zero-dependency Release Store client, report queue, and Ed25519 verifier (stdlib only)."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

_SITE_DIR = Path(__file__).resolve().parent
if str(_SITE_DIR) not in sys.path:
    sys.path.insert(0, str(_SITE_DIR))

from install import (  # noqa: E402
    SUPPORTED_SCHEMA_MAJOR,
    SiteError,
    atomic_write_json,
    sha256_file,
)

# Pure-stdlib RFC 8032 Ed25519 signature verification constants
_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)
_BY = 4 * pow(5, _P - 2, _P) % _P
_BX = 15112221349535400772501151409588531511454012693041857206046113283949847762202
_B = (_BX % _P, _BY % _P, 1, (_BX * _BY) % _P)

ExtPoint = tuple[int, int, int, int]


def _pt_add(p1: ExtPoint, p2: ExtPoint) -> ExtPoint:
    x1, y1, z1, t1 = p1
    x2, y2, z2, t2 = p2
    a = (y1 - x1) * (y2 - x2) % _P
    b = (y1 + x1) * (y2 + x2) % _P
    c = t1 * 2 * _D * t2 % _P
    d = z1 * 2 * z2 % _P
    e = (b - a) % _P
    f = (d - c) % _P
    g = (d + c) % _P
    h = (b + a) % _P
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _pt_mul(scalar: int, pt: ExtPoint) -> ExtPoint:
    res: ExtPoint = (0, 1, 1, 0)
    cur = pt
    k = scalar
    while k > 0:
        if k & 1:
            res = _pt_add(res, cur)
        cur = _pt_add(cur, cur)
        k >>= 1
    return res


def _pt_enc(pt: ExtPoint) -> bytes:
    x, y, z, _ = pt
    zi = pow(z, _P - 2, _P)
    px = (x * zi) % _P
    py = (y * zi) % _P
    raw = bytearray(py.to_bytes(32, "little"))
    raw[31] |= (px & 1) << 7
    return bytes(raw)


def _pt_dec(encoded: bytes) -> ExtPoint:
    if len(encoded) != 32:
        raise ValueError("Invalid Ed25519 point")
    y = int.from_bytes(encoded, "little") & ((1 << 255) - 1)
    if y >= _P:
        raise ValueError("Out of range")
    x_sign = (encoded[31] >> 7) & 1
    y2 = (y * y) % _P
    u = (y2 - 1) % _P
    v = (_D * y2 + 1) % _P
    v3 = pow(v, 3, _P)
    v7 = (v3 * v3 % _P) * v % _P
    x = (u * v3 % _P) * pow(u * v7 % _P, (_P - 5) // 8, _P) % _P
    vx2 = (v * x * x) % _P
    if vx2 == u:
        pass
    elif vx2 == (_P - u) % _P:
        x = (x * _I) % _P
    else:
        raise ValueError("Point not on curve")
    if x == 0 and x_sign == 1:
        raise ValueError("Invalid zero sign")
    if (x & 1) != x_sign:
        x = _P - x
    return (x, y, 1, (x * y) % _P)


def verify_ed25519(message: bytes, signature_hex: str, public_hex: str) -> bool:
    """Verify Ed25519 signature hex using stdlib hashlib.sha512 only."""
    try:
        sig = bytes.fromhex(signature_hex.strip())
        pub = bytes.fromhex(public_hex.strip())
        if len(sig) != 64 or len(pub) != 32:
            return False
        r_pt = _pt_dec(sig[:32])
        a_pt = _pt_dec(pub)
        s = int.from_bytes(sig[32:], "little")
        if s >= _L:
            return False
        k = int.from_bytes(hashlib.sha512(sig[:32] + pub + message).digest(), "little") % _L
        return _pt_enc(_pt_mul(s, _B)) == _pt_enc(_pt_add(r_pt, _pt_mul(k, a_pt)))
    except Exception:
        return False


def load_trusted_keys(keys_path: Path | None = None) -> tuple[bool, dict[str, str]]:
    """Return (require_signature, {key_id: public_key_hex}) from trusted_keys.json."""
    env_override = os.environ.get("RELEASE_HUB_TRUSTED_KEYS", "").strip()
    default_path = Path(env_override) if env_override else (_SITE_DIR / "trusted_keys.json")
    resolved = keys_path or default_path
    if not resolved.is_file():
        return False, {}
    doc = json.loads(resolved.read_text(encoding="utf-8"))
    require_sig = bool(doc.get("require_signature", False))
    raw_keys = doc.get("keys", {})
    trusted: dict[str, str] = {}
    for kid, val in raw_keys.items():
        pub = val.get("public_key") if isinstance(val, dict) else str(val)
        if pub:
            trusted[str(kid)] = str(pub)
    return require_sig, trusted


def verify_signature_field(
    message: bytes,
    raw_sig: str | None,
    trusted_keys: dict[str, str],
    require_signature: bool = False,
) -> None:
    """Verify signature if required or if trusted_keys + raw_sig are present."""
    sig_clean = (raw_sig or "").strip()
    if not sig_clean:
        if require_signature or trusted_keys:
            if require_signature:
                raise SiteError("E-SIGN", "Missing required digital signature")
        return

    if not trusted_keys:
        raise SiteError(
            "E-SIGN", "Artifact carries signature but no trusted public keys configured"
        )

    if ":" in sig_clean:
        key_id, sig_hex = sig_clean.split(":", 1)
        pub_hex = trusted_keys.get(key_id)
        if not pub_hex or not verify_ed25519(message, sig_hex, pub_hex):
            raise SiteError("E-SIGN", f"Invalid Ed25519 signature for key '{key_id}'")
        return

    if not any(verify_ed25519(message, sig_clean, pub) for pub in trusted_keys.values()):
        raise SiteError("E-SIGN", "Invalid Ed25519 signature")


def _is_url(store_ref: str | Path) -> bool:
    s = str(store_ref)
    return s.startswith(("http://", "https://", "file://"))


def _fetch_bytes(store_ref: str | Path, rel_path: str) -> bytes:
    rel_clean = rel_path.lstrip("/")
    if _is_url(store_ref):
        url = str(store_ref).rstrip("/") + "/" + rel_clean
        try:
            with urllib.request.urlopen(url, timeout=15.0) as resp:
                return resp.read()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise SiteError("E-STORE", f"Cannot fetch {url}: {exc}") from exc

    full_path = Path(store_ref) / Path(*rel_clean.split("/"))
    if not full_path.is_file():
        raise SiteError("E-STORE", f"Store file unreachable or missing: {full_path}")
    try:
        return full_path.read_bytes()
    except OSError as exc:
        raise SiteError("E-STORE", f"Error reading {full_path}: {exc}") from exc


def read_channel(
    store_ref: str | Path,
    app_name: str,
    channel: str,
    trusted_keys: dict[str, str] | None = None,
    require_signature: bool = False,
) -> dict[str, Any]:
    """Fetch and validate apps/<app>/channels/<channel>.json with NFR-14 forward tolerance."""
    raw = _fetch_bytes(store_ref, f"apps/{app_name}/channels/{channel}.json")
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SiteError("E-STORE", f"Malformed channel JSON: {exc}") from exc

    if not isinstance(doc, dict):
        raise SiteError("E-STORE", "Channel document must be a JSON object")

    schema_ver = doc.get("schema")
    if not isinstance(schema_ver, int) or schema_ver < 1:
        raise SiteError("E-STORE", f"Invalid channel schema field: {schema_ver}")
    if schema_ver > SUPPORTED_SCHEMA_MAJOR:
        raise SiteError(
            "E-SCHEMA",
            f"Channel schema {schema_ver} is newer than supported schema {SUPPORTED_SCHEMA_MAJOR}",
        )

    required_fields = (
        "app",
        "channel",
        "version",
        "bundle",
        "sha256",
        "published_at",
        "published_by",
    )
    for field in required_fields:
        if field not in doc:
            raise SiteError("E-STORE", f"Channel JSON missing required field '{field}'")

    if trusted_keys is not None or require_signature:
        filtered = {k: v for k, v in doc.items() if k != "signature"}
        canonical = json.dumps(
            filtered, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        verify_signature_field(
            canonical,
            doc.get("signature"),
            trusted_keys or {},
            require_signature=require_signature,
        )

    return doc


def download_bundle(
    store_ref: str | Path,
    app_name: str,
    bundle_rel: str,
    downloads_dir: Path,
    trusted_keys: dict[str, str] | None = None,
    require_signature: bool = False,
) -> Path:
    """Copy bundle, .sha256 (and optional .sig) from store into <root>/downloads/."""
    downloads_dir.mkdir(parents=True, exist_ok=True)
    rel_clean = bundle_rel.replace("\\", "/").lstrip("/")
    filename = rel_clean.rsplit("/", 1)[-1]
    dest_bundle = downloads_dir / filename
    dest_sha = Path(f"{dest_bundle}.sha256")

    bundle_bytes = _fetch_bytes(store_ref, f"apps/{app_name}/{rel_clean}")
    sha_bytes = _fetch_bytes(store_ref, f"apps/{app_name}/{rel_clean}.sha256")
    dest_bundle.write_bytes(bundle_bytes)
    dest_sha.write_bytes(sha_bytes)

    sig_bytes: bytes | None = None
    try:
        sig_bytes = _fetch_bytes(store_ref, f"apps/{app_name}/{rel_clean}.sig")
    except SiteError:
        sig_bytes = None

    if sig_bytes is not None:
        Path(f"{dest_bundle}.sig").write_bytes(sig_bytes)

    if trusted_keys is not None or require_signature:
        raw_sig = sig_bytes.decode("utf-8").strip() if sig_bytes is not None else None
        digest_ascii = sha256_file(dest_bundle).encode("ascii")
        verify_signature_field(
            digest_ascii,
            raw_sig,
            trusted_keys or {},
            require_signature=require_signature,
        )

    return dest_bundle


def _write_create_only(dest_file: Path, payload: dict[str, Any]) -> None:
    """Create a new report JSON file exclusively (never modifies or overwrites existing files)."""
    dest_file.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    target = dest_file
    seq = 1
    while True:
        try:
            fd = os.open(str(target), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, encoded)
                os.fsync(fd)
            finally:
                os.close(fd)
            # Mark submitted report read-only so site accounts cannot modify it retroactively
            try:
                os.chmod(target, stat.S_IREAD)
            except OSError:
                pass
            return
        except FileExistsError:
            target = dest_file.with_name(f"{dest_file.stem}_{seq:02d}{dest_file.suffix}")
            seq += 1


def flush_pending_reports(store_ref: str | Path, root: Path, site_name: str) -> int:
    """Attempt to push queued reports from <root>/reports-pending/ to Release Store."""
    pending_dir = root / "reports-pending"
    if not pending_dir.is_dir() or _is_url(store_ref):
        return 0
    store_root = Path(store_ref)
    if not store_root.is_dir():
        return 0

    sent = 0
    for pending_file in sorted(pending_dir.glob("*.json")):
        try:
            doc = json.loads(pending_file.read_text(encoding="utf-8"))
            dest = store_root / "reports" / site_name / pending_file.name
            _write_create_only(dest, doc)
            pending_file.unlink()
            sent += 1
        except OSError:
            break
    return sent


def write_report(
    store_ref: str | Path | None,
    root: Path,
    report_doc: dict[str, Any],
) -> bool:
    """Write execution report to Release Store; fall back to reports-pending/ if offline."""
    site_name = str(report_doc["site"])
    report_id = str(report_doc["report_id"])
    filename = f"{report_id}.json"

    if store_ref and not _is_url(store_ref):
        store_path = Path(store_ref)
        try:
            if store_path.is_dir():
                flush_pending_reports(store_path, root, site_name)
                dest = store_path / "reports" / site_name / filename
                _write_create_only(dest, report_doc)
                return True
        except OSError:
            pass

    pending_file = root / "reports-pending" / filename
    atomic_write_json(pending_file, report_doc)
    return False
