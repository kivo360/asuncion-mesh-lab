"""Minimal fast RGB 8-bit non-interlaced PNG writer (zlib + struct, stdlib only).

No Pillow dependency: encodes a (H, W, 3) uint8 array into PNG bytes.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np


def _chunk(kind: bytes, payload: bytes) -> bytes:
    return (
        struct.pack(">I", len(payload))
        + kind
        + payload
        + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
    )


def encode_rgb_png(pixels: np.ndarray) -> bytes:
    """Encode an (H, W, 3) uint8 array as RGB 8-bit non-interlaced PNG bytes."""
    if pixels.dtype != np.uint8 or pixels.ndim != 3 or pixels.shape[2] != 3:
        raise ValueError(f"expected (H, W, 3) uint8 array, got {pixels.shape} {pixels.dtype}")
    height, width = pixels.shape[:2]
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # RGB, no interlace
    raw = b"".join(
        b"\x00" + pixels[y].tobytes() for y in range(height)  # filter type 0 per scanline
    )
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw, 6))
        + _chunk(b"IEND", b"")
    )


def write_rgb_png(path, pixels: np.ndarray) -> None:
    """Write an (H, W, 3) uint8 array as a PNG file."""
    Path(path).write_bytes(encode_rgb_png(pixels))
