"""Shared post-processing for Gemini results: exact output size, transparency, DPI."""
from PIL import Image, ImageOps

from ..engines.realesrgan import resize_for_print
from . import runtime


def fit_to_size(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Bring Gemini's ~4K result to an exact size. Call it through runtime.on_gpu.

    Smaller: Lanczos down. Up to 4x bigger: Real-ESRGAN (in strips). Beyond 4x:
    Real-ESRGAN 4x, then Lanczos + unsharp (resize_for_print).
    """
    if size[0] <= img.width:
        return img if size == img.size else img.resize(size, Image.LANCZOS)
    up = runtime.upscaler()
    if size[0] <= 4 * img.width:
        return up.upscale_to(img, size)
    return resize_for_print(up.upscale(img, 4), size)


def has_alpha(img: Image.Image) -> bool:
    return img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info


def restore_alpha(out: Image.Image, src: Image.Image) -> Image.Image:
    """Gemini cannot return transparency: put the original alpha channel back.

    The alpha mask is sharpened with one Real-ESRGAN pass first, otherwise a blurry
    original mask would blur the edges of the sharp Gemini result again.
    Call it through runtime.on_gpu.
    """
    src = ImageOps.exif_transpose(src)
    if not has_alpha(src):
        return out
    alpha = src.convert("RGBA").getchannel("A").convert("RGB")
    if out.width <= 4 * alpha.width:
        alpha = runtime.upscaler().upscale_to(alpha, out.size).convert("L")
    else:
        alpha = alpha.convert("L").resize(out.size, Image.LANCZOS)
    out = out.convert("RGB")
    out.putalpha(alpha)
    return out


DEFAULT_DPI = 300  # used when "Keep as is" is on but the original has no (usable) DPI


def output_dpi(dpi: int | None, src: Image.Image) -> int:
    """The DPI the user chose, or (Keep as is) the original file's DPI, else 300.

    Many images (WhatsApp, screenshots, web) carry no DPI; without one, software assumes
    72 DPI and print shops misjudge the print size. So the output always gets a DPI.
    The web app (readDpi in page.js) uses the same rule to show the print size.
    """
    if dpi:
        return dpi
    keep = src.info.get("dpi")
    return round(keep[0]) if keep and keep[0] >= 10 else DEFAULT_DPI
