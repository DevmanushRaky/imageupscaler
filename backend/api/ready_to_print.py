"""Tool 1 · Ready to Print: Gemini restores + enhances, then the result is sized to scale x input.

POST /api/ready-to-print
  form: file, scale=1-4, creativity=0-100, resemblance=0-100, prompt,
        output_format=png|jpg, dpi (leave empty to keep the input's DPI)
"""
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from PIL import ImageOps

from .. import prompts
from ..common import runtime
from ..common.images import receive_upload, send_result
from ..common.sizing import fit_to_size, output_dpi, restore_alpha
from ..config import MAX_OUTPUT_PIXELS

router = APIRouter(tags=["Ready to Print"])


@router.post("/ready-to-print")
async def ready_to_print(
    file: UploadFile = File(...),
    scale: int = Form(2, ge=1, le=4),
    creativity: int = Form(35, ge=0, le=100),
    resemblance: int = Form(60, ge=0, le=100),
    prompt: str = Form(""),
    output_format: str = Form("png", pattern="^(png|jpg)$"),
    dpi: int | None = Form(None, ge=10, le=1200),
):
    img, name = await receive_upload(file)
    w, h = ImageOps.exif_transpose(img).size
    target = (w * scale, h * scale)
    if target[0] * target[1] > MAX_OUTPUT_PIXELS:
        raise HTTPException(413, f"{scale}x of {w}x{h} is {target[0]*target[1]/1e6:.0f} MP "
                                 f"(max {MAX_OUTPUT_PIXELS/1e6:.0f} MP). Choose a smaller scale.")

    result = await runtime.gemini_edit(
        img, prompts.ready_to_print(creativity, resemblance, prompt), prompts.ready_temperature(creativity))
    try:
        out = await runtime.on_gpu(fit_to_size, result.image, target)
    except Exception as e:
        raise HTTPException(500, f"Resizing failed: {type(e).__name__}")
    if output_format == "png":
        out = await runtime.on_gpu(restore_alpha, out, img)

    return await send_result(out, f"{name}_ready_{scale}x.{output_format}", output_format,
                             output_dpi(dpi, img), headers={"X-Model": result.model})
