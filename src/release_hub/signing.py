"""Pure-Python RFC 8032 Ed25519 digital signature implementation (stdlib only).

Used by both `rhub sign` / `rhub verify` and embedded identically in `site/` so
factory floor Windows machines can verify bundle and channel signatures without
any third-party packages (FR-P8, FR-U12, NFR-5).
"""

from __future__ import annotations

import hashlib
import json
import secrets
from pathlib import Path
from typing import Any

from release_hub._io import ReleaseHubError, atomic_write_json, atomic_write_text, sha256_file

# Ed25519 curve constants (RFC 8032 Section 5.1)
_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)
_BY = 4 * pow(5, _P - 2, _P) % _P
_BX = 15112221349535400772501151409588531511454012693041857206046113283949847762202
_B = (_BX % _P, _BY % _P, 1, (_BX * _BY) % _P)

ExtPoint = tuple[int, int, int, int]


def _sha512(data: bytes) -> bytes:
    return hashlib.sha512(data).digest()


def _point_add(p1: ExtPoint, p2: ExtPoint) -> ExtPoint:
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


def _scalar_mult(scalar: int, pt: ExtPoint) -> ExtPoint:
    result: ExtPoint = (0, 1, 1, 0)
    addend = pt
    k = scalar
    while k > 0:
        if k & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        k >>= 1
    return result


def _point_encode(pt: ExtPoint) -> bytes:
    x, y, z, _ = pt
    zi = pow(z, _P - 2, _P)
    px = (x * zi) % _P
    py = (y * zi) % _P
    raw = bytearray(py.to_bytes(32, "little"))
    raw[31] |= (px & 1) << 7
    return bytes(raw)


def _point_decode(encoded: bytes) -> ExtPoint:
    if len(encoded) != 32:
        raise ValueError("Invalid Ed25519 point length")
    y = int.from_bytes(encoded, "little") & ((1 << 255) - 1)
    if y >= _P:
        raise ValueError("Ed25519 y coordinate out of range")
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
        raise ValueError("Invalid Ed25519 point")
    if x == 0 and x_sign == 1:
        raise ValueError("Invalid zero sign bit")
    if (x & 1) != x_sign:
        x = _P - x
    return (x, y, 1, (x * y) % _P)


def _clamp_secret(seed: bytes) -> tuple[int, bytes]:
    if len(seed) != 32:
        raise ValueError("Ed25519 private seed must be 32 bytes")
    h = bytearray(_sha512(seed))
    h[0] &= 248
    h[31] &= 127
    h[31] |= 64
    a = int.from_bytes(h[:32], "little")
    return a, bytes(h[32:])


def generate_keypair() -> tuple[str, str]:
    """Generate a new (private_seed_hex, public_key_hex) Ed25519 key pair."""
    seed = secrets.token_bytes(32)
    pub = public_key_from_private(seed.hex())
    return seed.hex(), pub


def public_key_from_private(private_hex: str) -> str:
    """Derive 32-byte hex public key from 32-byte hex private seed."""
    seed = bytes.fromhex(private_hex.strip())
    a, _ = _clamp_secret(seed)
    return _point_encode(_scalar_mult(a, _B)).hex()


def sign_bytes(message: bytes, private_hex: str) -> str:
    """Sign message bytes with Ed25519 private seed hex and return 64-byte hex signature."""
    seed = bytes.fromhex(private_hex.strip())
    a, prefix = _clamp_secret(seed)
    pub_bytes = _point_encode(_scalar_mult(a, _B))
    r = int.from_bytes(_sha512(prefix + message), "little") % _L
    r_bytes = _point_encode(_scalar_mult(r, _B))
    k = int.from_bytes(_sha512(r_bytes + pub_bytes + message), "little") % _L
    s = (r + k * a) % _L
    return (r_bytes + s.to_bytes(32, "little")).hex()


def verify_bytes(message: bytes, signature_hex: str, public_hex: str) -> bool:
    """Verify Ed25519 signature hex over message bytes against public_hex."""
    try:
        sig = bytes.fromhex(signature_hex.strip())
        pub = bytes.fromhex(public_hex.strip())
        if len(sig) != 64 or len(pub) != 32:
            return False
        r_pt = _point_decode(sig[:32])
        a_pt = _point_decode(pub)
        s = int.from_bytes(sig[32:], "little")
        if s >= _L:
            return False
        k = int.from_bytes(_sha512(sig[:32] + pub + message), "little") % _L
        lhs = _scalar_mult(s, _B)
        rhs = _point_add(r_pt, _scalar_mult(k, a_pt))
        return _point_encode(lhs) == _point_encode(rhs)
    except Exception:
        return False


def canonical_channel_bytes(channel_payload: dict[str, Any]) -> bytes:
    """Serialize channel JSON without 'signature' field for deterministic signing."""
    filtered = {k: v for k, v in channel_payload.items() if k != "signature"}
    return json.dumps(filtered, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def sign_artifact(target: Path, private_hex: str, key_id: str = "primary") -> Path:
    """Sign either a .tar.gz bundle (writes <bundle>.sig) or a channel .json file (in-place)."""
    if not target.is_file():
        raise ReleaseHubError(f"Target file to sign does not exist: {target}")

    if target.name.endswith(".tar.gz"):
        digest = sha256_file(target)
        sig_hex = sign_bytes(digest.encode("ascii"), private_hex)
        sig_path = Path(f"{target}.sig")
        atomic_write_text(sig_path, f"{key_id}:{sig_hex}\n")
        return sig_path

    if target.suffix == ".json":
        payload = json.loads(target.read_text(encoding="utf-8"))
        sig_hex = sign_bytes(canonical_channel_bytes(payload), private_hex)
        payload["signature"] = f"{key_id}:{sig_hex}"
        atomic_write_json(target, payload)
        return target

    raise ReleaseHubError(f"Unsupported artifact type for signing: {target.name}")


def verify_artifact(target: Path, trusted_keys: dict[str, str]) -> bool:
    """Verify signature of a .tar.gz bundle or channel .json against {key_id: pub_hex}."""
    if not target.is_file():
        raise ReleaseHubError(f"Artifact not found: {target}")

    if target.name.endswith(".tar.gz"):
        sig_path = Path(f"{target}.sig")
        if not sig_path.is_file():
            return False
        raw_sig = sig_path.read_text(encoding="utf-8").strip()
        msg = sha256_file(target).encode("ascii")
    elif target.suffix == ".json":
        payload = json.loads(target.read_text(encoding="utf-8"))
        raw_sig = str(payload.get("signature") or "").strip()
        if not raw_sig:
            return False
        msg = canonical_channel_bytes(payload)
    else:
        raise ReleaseHubError(f"Unsupported artifact type for verification: {target.name}")

    if ":" in raw_sig:
        key_id, sig_hex = raw_sig.split(":", 1)
        pub_hex = trusted_keys.get(key_id)
        if not pub_hex:
            return False
        return verify_bytes(msg, sig_hex, pub_hex)

    return any(verify_bytes(msg, raw_sig, pub_hex) for pub_hex in trusted_keys.values())
