"""Tool 3 · Super Scaler: make the image 2x / 4x / 8x bigger for print.

POST /api/super-scaler
  form: file
        mode    = neutral | creative | detail
                                          Neutral: Real-ESRGAN on our GPU (faithful, free)
                                          Creative: Gemini adds new fine detail (paid, ~30-60 s)
                                          Detail: Real-ESRGAN, then Gemini redraws the image tile by
                                          tile (~1536 px tiles) and the tiles are aligned, locked to the
                                          original colours/shapes and blended (paid, one call per tile)
        colour  = pure | prism            Pure Match: colours matched to the original
                                          Prism Shift: richer, more vivid colours
        quality = keep | enlarge          Enlarge to 1100px: small images are first enlarged so the
                                          long side is 1100 px, then scaled (bigger, more detailed result)
        size    = 2 | 4 | 8               output size relative to the (enlarged) input
        refine  = off | soft | medium | strong
                                          Tile Refine (no AI): after scaling, the image is cut into
                                          overlapping tiles, each tile is sharpened as much as its own
                                          detail allows, and the tiles are blended back seamlessly
        dpi                               leave empty to keep the input's DPI

How each size is made (Neutral): one AI 4x pass, then
  2x = Lanczos down · 4x = as is · 8x = Lanczos up with edge sharpening (no second AI pass,
  which made faces look over-done in earlier tests).
"""
import asyncio

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from PIL import Image, ImageOps

from .. import prompts
from ..common import runtime
from ..common.colour import prism_shift, pure_match
from ..common.images import receive_upload, send_result
from ..common.tile_detail import gemini_detail
from ..common.tile_refine import tile_refine
from ..common.sizing import fit_to_size, has_alpha, output_dpi, restore_alpha
from ..config import MAX_OUTPUT_PIXELS
from ..engines.realesrgan import resize_for_print

router = APIRouter(tags=["Super Scaler"])
ENLARGE_TO = 1100


def neutral_scale(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Real-ESRGAN (in strips) to the exact size; beyond 4x, Lanczos + sharpening. Runs under the GPU lock."""
    up = runtime.upscaler()
    if size[0] <= 4 * img.width:
        return up.upscale_to(img, size)
    return resize_for_print(up.upscale(img, 4), size)


@router.post("/super-scaler")
async def super_scaler(
    file: UploadFile = File(...),
    mode: str = Form("neutral", pattern="^(neutral|creative|detail)$"),
    colour: str = Form("pure", pattern="^(pure|prism)$"),
    quality: str = Form("keep", pattern="^(keep|enlarge)$"),
    size: int = Form(2),
    refine: str = Form("off", pattern="^(off|soft|medium|strong)$"),
    dpi: int | None = Form(None, ge=10, le=1200),
):
    if size not in (2, 4, 8):
        raise HTTPException(400, "size must be 2, 4 or 8")
    img, name = await receive_upload(file)
    src = ImageOps.exif_transpose(img)

    if quality == "enlarge" and max(src.size) < ENLARGE_TO:  # Enlarge to 1100px first
        k = ENLARGE_TO / max(src.size)
        src = src.resize((round(src.width * k), round(src.height * k)), Image.LANCZOS)

    target = (src.width * size, src.height * size)
    if target[0] * target[1] > MAX_OUTPUT_PIXELS:
        raise HTTPException(413, f"{size}x of {src.width}x{src.height} is {target[0]*target[1]/1e6:.0f} MP "
                                 f"(max {MAX_OUTPUT_PIXELS/1e6:.0f} MP). Choose a smaller size.")

    try:
        if mode == "neutral":
            out = await runtime.on_gpu(neutral_scale, src, target)
            used = "Real-ESRGAN x4plus"
        elif mode == "detail":
            base = await runtime.on_gpu(neutral_scale, src, target)
            out, info = await gemini_detail(base)
            if has_alpha(src):
                out = await runtime.on_gpu(restore_alpha, out, src)
            used = f"Real-ESRGAN x4plus + Gemini tiles ({info['redrawn']}/{info['tiles']} redrawn)"
        else:
            result = await runtime.gemini_edit(src, prompts.super_scaler(colour), 0.6)
            out = await runtime.on_gpu(fit_to_size, result.image, target)
            if has_alpha(src):
                out = await runtime.on_gpu(restore_alpha, out, src)
            used = result.model
    except HTTPException:
        raise
    except MemoryError:
        raise HTTPException(500, "Not enough memory for this size. Choose a smaller size.")
    except Exception as e:  # e.g. GPU out of memory even at the smallest tile
        raise HTTPException(500, f"Processing failed: {type(e).__name__}")

    out = pure_match(out, src) if colour == "pure" else (prism_shift(out) if mode != "creative" else out)
    if refine != "off":  # after the colour step, so Pure Match does not soften the sharpening
        try:
            out = await asyncio.to_thread(tile_refine, out, refine)  # CPU only, no GPU lock needed
        except MemoryError:
            raise HTTPException(500, "Not enough memory for Tile Refine at this size. Choose a smaller size.")
    tag = f"{size}x_{mode}_{colour}" + ("_1100" if quality == "enlarge" else "")
    tag += "" if refine == "off" else f"_refine-{refine}"
    return await send_result(out, f"{name}_superscaler_{tag}.png", "png", output_dpi(dpi, img),
                             headers={"X-Model": used})
