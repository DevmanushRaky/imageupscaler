"""Tool 2 · Anti Blur: remove blur, noise and compression damage. Output is the same size as the input.

POST /api/anti-blur
  form: file
        model = pro | legacy          (default pro)
        style = neutral | creative    (Pro only; default neutral)
        dpi                           (leave empty to keep the input's DPI)

  Pro     · Gemini. Neutral = sharpen and clean only; Creative+ = also adds crisp new fine detail.
  Legacy  · Real-ESRGAN on our GPU (4x pass, then Lanczos back to the original size). Fast and free.
"""
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from PIL import ImageOps

from .. import prompts
from ..common import runtime
from ..common.images import receive_upload, send_result
from ..common.sizing import fit_to_size, output_dpi, restore_alpha

router = APIRouter(tags=["Anti Blur"])


@router.post("/anti-blur")
async def anti_blur(
    file: UploadFile = File(...),
    model: str = Form("pro", pattern="^(pro|legacy)$"),
    style: str = Form("neutral", pattern="^(neutral|creative)$"),
    dpi: int | None = Form(None, ge=10, le=1200),
):
    img, name = await receive_upload(file)

    if model == "legacy":
        try:
            out = await runtime.on_gpu(runtime.upscaler().upscale, img, 1)
        except Exception as e:  # e.g. GPU out of memory even at the smallest tile
            raise HTTPException(500, f"Processing failed: {type(e).__name__}")
        used, tag = "Real-ESRGAN x4plus", "legacy"
    else:
        result = await runtime.gemini_edit(img, prompts.anti_blur(style), prompts.anti_blur_temperature(style))
        try:
            out = await runtime.on_gpu(fit_to_size, result.image, ImageOps.exif_transpose(img).size)
        except Exception as e:
            raise HTTPException(500, f"Resizing failed: {type(e).__name__}")
        out = await runtime.on_gpu(restore_alpha, out, img)
        used, tag = result.model, f"pro-{style}"

    return await send_result(out, f"{name}_antiblur_{tag}.png", "png", output_dpi(dpi, img),
                             headers={"X-Model": used})
