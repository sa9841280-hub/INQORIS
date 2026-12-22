"""Ed25519 signatures (RFC 8032) with no third-party dependency.

This module is deliberately small and slow-path only. It exists so that an
approval can be verified without adding a package: the project has no runtime
dependencies and the trust anchor must not be invented by the tool.

Scope: key derivation from a 32-byte seed, signing, verification, and a stable
key identifier. It does not do key storage, encryption or key exchange.

The test suite checks the published RFC 8032 test vector, so a silent
regression in the arithmetic fails loudly.
"""

from __future__ import annotations

import hashlib
from typing import Optional, Tuple

P = 2 ** 255 - 19
L = 2 ** 252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, P - 2, P)) % P
_D2 = (2 * _D) % P
_SQRT_M1 = pow(2, (P - 1) // 4, P)
_ONE = (0, 1, 1, 0)


class Ed25519Error(ValueError):
    """Raised for malformed keys, signatures or seeds."""


def _inv(x: int) -> int:
    return pow(x, P - 2, P)


def _recover_x(y: int, sign: int) -> Optional[int]:
    if y >= P:
        return None
    x2 = ((y * y - 1) * _inv(_D * y * y + 1)) % P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (P + 3) // 8, P)
    if (x * x - x2) % P != 0:
        x = (x * _SQRT_M1) % P
    if (x * x - x2) % P != 0:
        return None
    if (x & 1) != sign:
        x = P - x
    return x


def _decode_point(data: bytes) -> Optional[Tuple[int, int, int, int]]:
    if len(data) != 32:
        return None
    value = int.from_bytes(data, "little")
    y = value & ((1 << 255) - 1)
    sign = value >> 255
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, (x * y) % P)


def _encode_point(point: Tuple[int, int, int, int]) -> bytes:
    x, y, z, _ = point
    zi = _inv(z)
    x = (x * zi) % P
    y = (y * zi) % P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _add(p, q):
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = ((y1 - x1) * (y2 - x2)) % P
    b = ((y1 + x1) * (y2 + x2)) % P
    c = (t1 * _D2 * t2) % P
    d = (z1 * 2 * z2) % P
    e = b - a
    f = d - c
    g = d + c
    h = b + a
    return ((e * f) % P, (g * h) % P, (f * g) % P, (e * h) % P)


def _double(p):
    x1, y1, z1, _ = p
    a = (x1 * x1) % P
    b = (y1 * y1) % P
    c = (2 * z1 * z1) % P
    d = (-a) % P
    e = (((x1 + y1) ** 2) - a - b) % P
    g = (d + b) % P
    f = (g - c) % P
    h = (d - b) % P
    return ((e * f) % P, (g * h) % P, (f * g) % P, (e * h) % P)


def _mul(point, scalar: int):
    result = _ONE
    addend = point
    while scalar > 0:
        if scalar & 1:
            result = _add(result, addend)
        addend = _double(addend)
        scalar >>= 1
    return result


def _base_point():
    y = (4 * _inv(5)) % P
    x = _recover_x(y, 0)
    if x is None:  # pragma: no cover - arithmetic invariant
        raise Ed25519Error("base point is invalid")
    return (x, y, 1, (x * y) % P)


_BASE = _base_point()


def _clamp(seed: bytes) -> Tuple[int, bytes]:
    if not isinstance(seed, (bytes, bytearray)) or len(seed) != 32:
        raise Ed25519Error("seed must be 32 bytes")
    digest = hashlib.sha512(bytes(seed)).digest()
    scalar = int.from_bytes(digest[:32], "little")
    scalar &= (1 << 254) - 8
    scalar |= 1 << 254
    return scalar, digest[32:]


def public_key(seed: bytes) -> bytes:
    """Derive the 32-byte public key from a 32-byte private seed."""
    scalar, _ = _clamp(seed)
    return _encode_point(_mul(_BASE, scalar))


def sign(seed: bytes, message: bytes) -> bytes:
    """Return the 64-byte signature of ``message`` under ``seed``."""
    if not isinstance(message, (bytes, bytearray)):
        raise Ed25519Error("message must be bytes")
    scalar, prefix = _clamp(seed)
    public = _encode_point(_mul(_BASE, scalar))
    r = int.from_bytes(
        hashlib.sha512(prefix + bytes(message)).digest(), "little") % L
    encoded_r = _encode_point(_mul(_BASE, r))
    k = int.from_bytes(
        hashlib.sha512(encoded_r + public + bytes(message)).digest(),
        "little") % L
    s = (r + k * scalar) % L
    return encoded_r + s.to_bytes(32, "little")


def verify(public: bytes, message: bytes, signature: bytes) -> bool:
    """Return True only for a valid signature. Never raises on bad input."""
    try:
        if not isinstance(public, (bytes, bytearray)) or len(public) != 32:
            return False
        if not isinstance(message, (bytes, bytearray)):
            return False
        if not isinstance(signature, (bytes, bytearray)) or len(signature) != 64:
            return False
        a = _decode_point(bytes(public))
        r_point = _decode_point(bytes(signature[:32]))
        if a is None or r_point is None:
            return False
        s = int.from_bytes(bytes(signature[32:]), "little")
        if s >= L:
            return False
        k = int.from_bytes(
            hashlib.sha512(bytes(signature[:32]) + bytes(public)
                           + bytes(message)).digest(), "little") % L
        left = _mul(_BASE, s)
        right = _add(r_point, _mul(a, k))
        return _encode_point(left) == _encode_point(right)
    except (Ed25519Error, ValueError, TypeError, OverflowError):
        return False


def key_id(public: bytes) -> str:
    """Stable identifier for a public key: the SHA-256 of its 32 bytes."""
    if not isinstance(public, (bytes, bytearray)) or len(public) != 32:
        raise Ed25519Error("public key must be 32 bytes")
    return hashlib.sha256(bytes(public)).hexdigest()
