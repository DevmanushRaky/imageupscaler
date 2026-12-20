"""Shared helpers for the tile pipelines (Tile refine and Detail mode).

Both cut an image into overlapping tiles, process each tile, and blend the tiles back
with smooth (raised-cosine) weights. The weights are separable (row weight x column
weight), so the sum of all weights at a pixel is (row sum) x (column sum): normalising
needs two small 1D arrays instead of a full-size weight image.
"""
from __future__ import annotations

import numpy as np


def starts(total: int, tile: int, overlap: int) -> list[int]:
    """Tile start positions along one axis; the last tile is pulled back to end exactly at `total`."""
    if total <= tile:
        return [0]
    step = tile - overlap
    return list(range(0, total - tile, step)) + [total - tile]


def ramp(start: int, length: int, total: int, overlap: int) -> np.ndarray:
    """1D feather weight of a tile [start, start+length): smooth 0→1 over the shared edge,
    1 on edges that touch the image border."""
    w = np.ones(length, dtype=np.float32)
    r = min(overlap, length // 2)
    t = (np.arange(r, dtype=np.float32) + 0.5) / r
    up = 0.5 - 0.5 * np.cos(np.pi * t)
    if start > 0:
        w[:r] = up
    if start + length < total:
        w[-r:] = up[::-1]
    return w


def weight_sum(positions: list[int], length: int, total: int, overlap: int) -> np.ndarray:
    """Sum of all tiles' feather weights along one axis (for exact normalising)."""
    s = np.zeros(total, dtype=np.float32)
    for p in positions:
        s[p:p + length] += ramp(p, length, total, overlap)
    return s


def luma(rgb: np.ndarray) -> np.ndarray:
    """Brightness (BT.601) of a float RGB array."""
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def blur(a: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian blur of a 2D float array (edges repeated). PIL cannot blur floats.

    Small radii: direct separable sum. Large radii (sigma > 4): multiply in the frequency
    domain, which costs the same for any radius.
    """
    r = int(3 * sigma + 0.5)
    if sigma > 4:
        p = np.pad(a, r, mode="edge")
        ky = np.fft.fftfreq(p.shape[0])[:, None]
        kx = np.fft.rfftfreq(p.shape[1])[None, :]
        gauss = np.exp(-2 * (np.pi * sigma) ** 2 * (ky ** 2 + kx ** 2))
        return np.fft.irfft2(np.fft.rfft2(p) * gauss, s=p.shape)[r:-r, r:-r].astype(np.float32)
    k = np.exp(-0.5 * (np.arange(-r, r + 1, dtype=np.float32) / sigma) ** 2)
    k /= k.sum()
    p = np.pad(a, r, mode="edge")
    h, w = a.shape
    tmp = np.zeros((h + 2 * r, w), dtype=np.float32)
    for i in range(2 * r + 1):
        tmp += k[i] * p[:, i:i + w]
    out = np.zeros((h, w), dtype=np.float32)
    for i in range(2 * r + 1):
        out += k[i] * tmp[i:i + h]
    return out
