"""PNG encoder round-trip tests: exactness, odd widths, terrarium values."""

from __future__ import annotations

import numpy as np
import pytest
import rasterio

from asuncion_mesh.tiles.png_encoder import encode_rgb_png, write_rgb_png


def read_pixels(path) -> np.ndarray:
    with rasterio.open(path) as src:
        return src.read()  # (3, H, W)


def test_roundtrip_exact(tmp_path):
    rng = np.random.default_rng(7)
    pixels = rng.integers(0, 256, size=(17, 31, 3), dtype=np.uint8)
    out = tmp_path / "t.png"
    write_rgb_png(out, pixels)
    np.testing.assert_array_equal(read_pixels(out), pixels.transpose(2, 0, 1))


def test_odd_width_and_single_row(tmp_path):
    pixels = np.zeros((1, 7, 3), dtype=np.uint8)
    pixels[:, :, 1] = 200
    out = tmp_path / "t.png"
    write_rgb_png(out, pixels)
    np.testing.assert_array_equal(read_pixels(out), pixels.transpose(2, 0, 1))


@pytest.mark.parametrize(
    "elev",
    [0.0, -12.0, 4523.0, 327.25, 32767.75],
)
def test_terrarium_values(elev, tmp_path):
    """Terrarium decode: elev = R*256 + G + B/256 - 32768."""
    v = elev + 32768.0
    r = int(np.floor(v / 256.0))
    g = int(np.floor(v % 256.0))
    b = int(np.floor((v - np.floor(v)) * 256.0))
    pixels = np.full((2, 2, 3), [r, g, b], dtype=np.uint8)
    out = tmp_path / f"t_{elev}.png"
    write_rgb_png(out, pixels)
    img = read_pixels(out)
    decoded = (
        img[0, 0, 0] * 256.0 + img[1, 0, 0] + img[2, 0, 0] / 256.0 - 32768.0
    )
    assert abs(decoded - elev) <= 1.0 / 256.0
    np.testing.assert_array_equal(img, pixels.transpose(2, 0, 1))


def test_magic_and_iend(tmp_path):
    data = encode_rgb_png(np.zeros((3, 3, 3), dtype=np.uint8))
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert data[-8:-4] == b"IEND"
