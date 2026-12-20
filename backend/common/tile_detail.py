"""Detail mode: Gemini redraws the upscaled image tile by tile, for rich fine detail.

One Gemini call on a whole wide image only gets ~4K pixels to draw with, so fine detail
(feathers, carving, petals) stays soft at print size. Here the image is first scaled
with Real-ESRGAN, cut into overlapping ~1536 px tiles, and Gemini redraws each tile at
its full 4K resolution. Each tile is then:
  1. resized back to its place in the big image,
  2. aligned: Gemini can shift content by a few pixels; phase correlation finds the
     shift and undoes it, otherwise the overlaps would show double edges,
  3. locked to the original design: only Gemini's fine detail is kept; everything
     coarser (shapes, colour, shading) comes from the Real-ESRGAN image, so design and
     colours cannot drift and neighbouring tiles always agree,
  4. blended into the result with smooth (feathered) overlaps, so there are no seams.
A tile that fails at Gemini (twice) or comes back shifted too far keeps its Real-ESRGAN pixels.
"""
from __future__ import annotations

import asyncio

import numpy as np
from fastapi import HTTPException
from PIL import Image

from . import runtime
from .tiles import blur, luma, ramp, starts, weight_sum

TILE = 1536          # tile size in the upscaled image
OVERLAP = 192        # pixels shared by neighbouring tiles
MAX_TILES = 40       # cost guard: at most this many paid Gemini calls per image
DETAIL_SIGMA = 10.0  # detail finer than this (px) comes from Gemini; tone and colour from the original
MAX_SHIFT = 24       # largest Gemini shift we correct (px); a bigger one means the tile was redrawn wrongly
TEMPERATURE = 0.4

PROMPT = """This image is one tile cut from a larger artwork; its content continues past every edge.
Redraw it at high resolution with crisp, rich fine detail: sharp outlines, fine linework, \
feather and leaf texture, carving, petals and ornament detail, clean flat colour areas.
Remove blur, smudging, noise, pixelation and JPEG blotches.

Always:
- Exactly the same composition: every shape, edge and object stays at the same position and size.
- Do not add, remove, move or crop anything. No borders, no frame, no vignette, no text, no watermark.
- Same colours, same art style and medium (a painting stays a painting, a textile print stays a print).

Output: the redrawn tile only."""


def _shift(ref: np.ndarray, mov: np.ndarray) -> tuple[float, float]:
    """(dy, dx) to move `mov` by so it lines up with `ref`, to a fraction of a pixel.

    Phase correlation on brightness; the peak is refined with a parabola fit, because even
    half a pixel of misalignment makes fine texture look doubled where tiles overlap.
    """
    a, b = luma(ref), luma(mov)
    win = np.outer(np.hanning(a.shape[0]), np.hanning(a.shape[1])).astype(np.float32)
    fa = np.fft.rfft2((a - a.mean()) * win)
    fb = np.fft.rfft2((b - b.mean()) * win)
    cross = fa * np.conj(fb)
    corr = np.fft.irfft2(cross / (np.abs(cross) + 1e-6), s=a.shape)
    h, w = a.shape
    py, px = np.unravel_index(np.argmax(corr), corr.shape)

    def refine(c_minus: float, c0: float, c_plus: float) -> float:
        den = c_minus - 2 * c0 + c_plus
        return 0.0 if den >= 0 else float(np.clip(0.5 * (c_minus - c_plus) / den, -0.5, 0.5))

    dy = py + refine(corr[py - 1, px], corr[py, px], corr[(py + 1) % h, px])
    dx = px + refine(corr[py, px - 1], corr[py, px], corr[py, (px + 1) % w])
    return (dy - h if dy > h / 2 else dy), (dx - w if dx > w / 2 else dx)


def _move(img: np.ndarray, dy: float, dx: float) -> np.ndarray:
    """Shift a float RGB image by a fractional (dy, dx) (Fourier shift, per channel)."""
    h, w = img.shape[:2]
    ky = np.fft.fftfreq(h)[:, None]
    kx = np.fft.rfftfreq(w)[None, :]
    phase = np.exp(-2j * np.pi * (ky * dy + kx * dx))
    out = np.empty_like(img)
    for c in range(3):
        out[..., c] = np.fft.irfft2(np.fft.rfft2(img[..., c]) * phase, s=(h, w))
    return out


def _align(base: np.ndarray, gem: np.ndarray) -> np.ndarray | None:
    """`gem` moved onto `base`, or None if Gemini moved the content too far."""
    dy, dx = _shift(base, gem)
    if max(abs(dy), abs(dx)) > MAX_SHIFT:
        return None
    if abs(dy) < 0.05 and abs(dx) < 0.05:
        return gem
    gem = _move(gem, dy, dx)
    # the border that wrapped round from the other side is wrong: use the original there
    ey, ex = int(np.ceil(abs(dy))), int(np.ceil(abs(dx)))
    if dy > 0:
        gem[:ey] = base[:ey]
    elif dy < 0:
        gem[-ey:] = base[-ey:]
    if dx > 0:
        gem[:, :ex] = base[:, :ex]
    elif dx < 0:
        gem[:, -ex:] = base[:, -ex:]
    return gem


def _lock_to_original(base: np.ndarray, gem: np.ndarray) -> np.ndarray:
    """Tone, colour and shapes from `base`; fine detail from `gem` (per channel)."""
    out = np.empty_like(base)
    for c in range(3):
        out[..., c] = blur(base[..., c], DETAIL_SIGMA) + gem[..., c] - blur(gem[..., c], DETAIL_SIGMA)
    return out


def _merge_tile(base: np.ndarray, gem: np.ndarray | None) -> tuple[np.ndarray, bool]:
    """The tile to blend in, and whether Gemini's version was used."""
    if gem is None:
        return base, False
    aligned = _align(base, gem)
    if aligned is None:
        return base, False
    return _lock_to_original(base, aligned), True


async def gemini_detail(base: Image.Image) -> tuple[Image.Image, dict]:
    """Redraw `base` (already at its final size) tile by tile with Gemini."""
    rgb = base.convert("RGB")
    W, H = rgb.size
    xs, ys = starts(W, TILE, OVERLAP), starts(H, TILE, OVERLAP)
    if len(xs) * len(ys) > MAX_TILES:
        raise HTTPException(413, f"Detail mode would need {len(xs) * len(ys)} Gemini tiles "
                                 f"(max {MAX_TILES}). Choose a smaller size.")
    tw, th = min(TILE, W), min(TILE, H)
    boxes = [(x0, y0, x0 + tw, y0 + th) for y0 in ys for x0 in xs]

    async def redraw(box) -> np.ndarray | None:
        """Gemini's version of one tile at tile size (one retry), or None."""
        crop = rgb.crop(box)
        for attempt in range(2):
            try:
                img = (await runtime.gemini_edit(crop, PROMPT, TEMPERATURE)).image
                # shrink the 4K result right away: keeps memory at one tile size per tile
                return await asyncio.to_thread(
                    lambda: np.asarray(img.convert("RGB").resize((tw, th), Image.LANCZOS), dtype=np.float32))
            except HTTPException:
                if attempt:
                    return None

    gems = await asyncio.gather(*(redraw(b) for b in boxes))

    def assemble() -> tuple[Image.Image, int]:
        acc = np.zeros((H, W, 3), dtype=np.float32)
        used = 0
        for (x0, y0, x1, y1), gem in zip(boxes, gems):
            tile, ok = _merge_tile(np.asarray(rgb.crop((x0, y0, x1, y1)), dtype=np.float32), gem)
            used += ok
            w = ramp(y0, th, H, OVERLAP)[:, None] * ramp(x0, tw, W, OVERLAP)[None, :]
            acc[y0:y1, x0:x1] += tile * w[..., None]
        acc /= (weight_sum(ys, th, H, OVERLAP)[:, None] * weight_sum(xs, tw, W, OVERLAP)[None, :])[..., None]
        return Image.fromarray(np.clip(acc + 0.5, 0, 255).astype(np.uint8)), used

    out, used = await asyncio.to_thread(assemble)
    return out, {"tiles": len(boxes), "redrawn": used}
