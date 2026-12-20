"""Tile Refine: sharpen an already-upscaled image tile by tile, without any AI.

Why tiles: every part of a print image needs a different amount of sharpening.
Busy areas (feathers, carving, text) can take strong sharpening; flat areas (sky, skin,
plain background) only get their noise and JPEG blocks amplified. So the image is cut
into overlapping tiles, each tile is measured, gets the strength that suits it, and the
tiles are blended back with smooth (feathered) weights, so there is no visible seam
even where two neighbouring tiles got different strengths.

What happens to the pixels in each tile (on brightness only, colours stay untouched,
so no colour fringes):
  1. Two detail layers (fine and coarse) = image minus its blur, sized for a 4x upscale.
  2. A soft noise gate: tiny differences (grain, JPEG noise) are not boosted.
  3. The details are added back, scaled by the tile's strength.
  4. Halo guard: each pixel may only go a little beyond the darkest/brightest pixel
     around it, so edges get crisp without white/black outlines.
The whole image is first measured: a soft, blurry upscale gets the full preset, an image
that is already crisp (e.g. Real-ESRGAN output) gets a much lighter touch.

This cannot invent detail that is not in the pixels (only generative AI can); it makes
the detail Real-ESRGAN produced clearly visible, the way print shops sharpen for print.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from .tiles import blur, luma, ramp, starts, weight_sum

TILE = 512          # tile size in pixels (output image)
OVERLAP = 64        # pixels shared by neighbouring tiles; blended with a smooth ramp
MARGIN = 24         # extra context read around each tile so filters see across the edge

# (fine radius, coarse radius, fine gain, coarse gain, halo-guard window, overshoot)
# Radii are for a 4x upscale, where a soft edge is ~6-10 px wide, so the detail layers
# must be wider than a normal 1 px sharpen. Tuned by eye on a 4x print (peacock wall).
STRENGTH = {
    "soft":   (1.5, 3.5, 1.2, 0.8, 5, 3.0),
    "medium": (2.0, 4.0, 1.5, 1.0, 7, 2.0),
    "strong": (2.0, 5.0, 2.0, 1.4, 7, 2.0),
}


def _local_minmax(y: np.ndarray, win: int) -> tuple[np.ndarray, np.ndarray]:
    img = Image.fromarray(np.clip(y, 0, 255).astype(np.uint8))
    lo = np.asarray(img.filter(ImageFilter.MinFilter(win)), dtype=np.float32)
    hi = np.asarray(img.filter(ImageFilter.MaxFilter(win)), dtype=np.float32)
    return lo, hi


def _edge_energy(y: np.ndarray) -> float:
    """Mean brightness step between neighbouring pixels: low = flat area, high = busy detail."""
    return float((np.abs(np.diff(y, axis=1)).mean() + np.abs(np.diff(y, axis=0)).mean()) / 2)


def _tile_strength(energy: float, typical: float) -> float:
    """1.0 for tiles with normal or more detail, down to 0.3 for flat ones (sky, plain wall).

    Measured against this image's own typical tile, so it works for soft and crisp images alike.
    """
    return float(np.clip(energy / max(typical, 1e-3), 0.3, 1.0))


def _softness(tiles: list[np.ndarray]) -> float:
    """1.0 for a soft, blurry image … 0.0 for one that is already crisp.

    Compares fine detail (radius 1) with coarser detail (radius 4) in the busiest tiles.
    A blurry 4x (plain resize) scores ~0.12, a Real-ESRGAN 4x ~0.36; crisp images need far
    less sharpening, otherwise edges get a glow and textures turn crunchy.
    """
    shares = []
    for t in tiles:
        c = np.abs(t - blur(t, 4.0)).mean()
        if c > 2:
            shares.append(np.abs(t - blur(t, 1.0)).mean() / c)
    if not shares:
        return 0.5
    return float(np.clip((0.40 - np.median(shares)) / 0.28, 0.0, 1.0))


def _adapt(preset: tuple, soft: float) -> tuple:
    """Shrink the preset for crisp images: smaller radii, tighter halo guard, lower gain."""
    s1, s2, g1, g2, win, over = preset
    r = 0.5 + 0.5 * soft
    g = max(soft, 0.25)
    win = 3 + 2 * round(soft * (win - 3) / 2)
    return (s1 * r, s2 * r, g1 * g, g2 * g, win, over if soft > 0.5 else 1.0)


def _gate(d: np.ndarray, t: float) -> np.ndarray:
    """Soft noise gate: ~0 for differences below t (grain, JPEG noise), ~d above."""
    return d * (1 - np.exp(-(d / t) ** 2))


def _refine_tile(y: np.ndarray, preset: tuple, k: float = 1.0) -> np.ndarray:
    s1, s2, g1, g2, win, over = preset
    out = y + k * (g1 * _gate(y - blur(y, s1), 2.0) + g2 * _gate(y - blur(y, s2), 3.0))
    lo, hi = _local_minmax(y, win)
    return np.clip(out, lo - over, hi + over)  # crisp edges, but no white/black halo


def tile_refine(img: Image.Image, strength: str = "medium") -> Image.Image:
    """Sharpen `img` tile by tile (no AI). Same size and colours; alpha is kept.

    Works one row of tiles at a time, so memory stays small even for 200 MP prints:
    a row's finished pixels are written out as soon as no later tile overlaps them.
    """
    preset = STRENGTH[strength]
    alpha = img.getchannel("A") if img.mode == "RGBA" else None
    src = img.convert("RGB")
    W, H = src.size
    xs, ys = starts(W, TILE, OVERLAP), starts(H, TILE, OVERLAP)
    th, tw = min(TILE, H), min(TILE, W)

    # feather weights per axis; separable, so normalising needs only their 1D sums
    wxs = {x0: ramp(x0, tw, W, OVERLAP) for x0 in xs}
    wys = {y0: ramp(y0, th, H, OVERLAP) for y0 in ys}
    wx_sum = weight_sum(xs, tw, W, OVERLAP)
    wy_sum = weight_sum(ys, th, H, OVERLAP)

    def band(a: int, b: int) -> np.ndarray:
        return np.asarray(src.crop((0, a, W, b)), dtype=np.float32)

    # pass 1: how much detail each tile has, and what is typical for this image
    energy = {}
    for y0 in ys:
        y = luma(band(y0, y0 + th))
        for x0 in xs:
            energy[y0, x0] = _edge_energy(y[:, x0:x0 + tw])
    typical = float(np.median(list(energy.values())))
    # how soft is the image as a whole? (sampled on its 12 busiest tiles)
    busiest = sorted(energy, key=energy.get, reverse=True)[:12]
    sample = [luma(np.asarray(src.crop((x0, y0, x0 + tw, y0 + th)), dtype=np.float32))
              for y0, x0 in busiest]
    preset = _adapt(preset, _softness(sample))

    # pass 2: refine every tile, blend, write finished rows
    out = Image.new("RGB", (W, H))
    carry = None  # blended rows shared with the next row of tiles
    for i, y0 in enumerate(ys):
        ya, yb = max(0, y0 - MARGIN), min(H, y0 + th + MARGIN)
        rgb = band(ya, yb)
        y = luma(rgb)
        acc = np.zeros((th, W), dtype=np.float32)
        for x0 in xs:
            # read the tile with a margin of context, refine, crop the margin off
            xa, xb = max(0, x0 - MARGIN), min(W, x0 + tw + MARGIN)
            res = _refine_tile(y[:, xa:xb], preset, _tile_strength(energy[y0, x0], typical))
            res = res[y0 - ya:y0 - ya + th, x0 - xa:x0 - xa + tw]
            acc[:, x0:x0 + tw] += res * wys[y0][:, None] * wxs[x0][None, :]
        if carry is not None:
            acc[:len(carry)] += carry
        done = (ys[i + 1] if i + 1 < len(ys) else H) - y0  # rows no later tile touches
        carry = acc[done:]
        rows = slice(y0 - ya, y0 - ya + done)
        new_y = acc[:done] / (wy_sum[y0:y0 + done, None] * wx_sum[None, :])
        # add the brightness change to R, G and B alike: hue and saturation stay as they were
        d = (new_y - y[rows])[:, :, None]
        out.paste(Image.fromarray(np.clip(rgb[rows] + d + 0.5, 0, 255).astype(np.uint8)), (0, y0))

    if alpha is not None:
        out.putalpha(alpha)
    return out
