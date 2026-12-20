"""Shared image helpers used by every tool: validate, name, save and encode."""
import asyncio
import io
import re
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image

from ..config import INPUT_DIR, MAX_INPUT_PIXELS, MAX_UPLOAD_BYTES, OUTPUT_DIR

EXT = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "BMP": "bmp", "TIFF": "tif", "GIF": "gif"}
MEDIA = {"png": "image/png", "jpg": "image/jpeg", "tif": "image/tiff"}


def job_name(filename: str | None) -> str:
    """20261201-163012_ab12cd_my-photo  (sortable, unique, filesystem-safe)."""
    stem = Path(filename or "image").stem
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-.")[:60] or "image"
    return f"{datetime.now():%Y%m%d-%H%M%S}_{uuid.uuid4().hex[:6]}_{stem}"


def open_image(data: bytes) -> Image.Image:
    """Decode and check an uploaded image (size, pixels, not corrupted)."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File too large (max 60 MB)")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        raise HTTPException(400, "Invalid, unsupported or corrupted image")
    if img.width * img.height > MAX_INPUT_PIXELS:
        raise HTTPException(413, f"Image too large ({img.width}x{img.height}); max is 4096x4096")
    return img


async def receive_upload(file: UploadFile) -> tuple[Image.Image, str]:
    """Read, validate and archive an upload to assets/input. Returns (image, job name)."""
    data = await file.read()
    img = open_image(data)
    name = job_name(file.filename)
    (INPUT_DIR / f"{name}.{EXT.get(img.format, 'img')}").write_bytes(data)  # original bytes, untouched
    return img, name


def encode(img: Image.Image, fmt: str = "png", dpi: int | None = None) -> bytes:
    """png / jpg / tif bytes, with the DPI written into the file when given."""
    buf = io.BytesIO()
    extra = {"dpi": (dpi, dpi)} if dpi else {}
    if fmt == "jpg":
        img.convert("RGB").save(buf, "JPEG", quality=95, subsampling=0, **extra)
    elif fmt == "tif":
        img.save(buf, "TIFF", compression="tiff_lzw", **extra)
    else:
        img.save(buf, "PNG", compress_level=3, **extra)
    return buf.getvalue()


PREVIEW_MAX_PIXELS = 40_000_000  # bigger results are sent to the browser as a smaller preview


async def send_result(img: Image.Image, out_name: str, fmt: str = "png", dpi: int | None = None,
                      headers: dict | None = None) -> Response:
    """Encode, save to assets/output and return the image as the HTTP response.

    Very large results (e.g. 8x) are saved in full, but the browser gets a lighter preview;
    the header X-Full-Size then carries the real size. Downloads use /api/files/{name}.
    """
    body = await asyncio.to_thread(encode, img, fmt, dpi)
    await asyncio.to_thread((OUTPUT_DIR / out_name).write_bytes, body)
    headers = {"X-Output-File": out_name, "X-Full-Size": f"{img.width}x{img.height}", **(headers or {})}
    if img.width * img.height > PREVIEW_MAX_PIXELS:
        k = (PREVIEW_MAX_PIXELS / (img.width * img.height)) ** 0.5
        small = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
        return Response(await asyncio.to_thread(encode, small, "png"), media_type="image/png", headers=headers)
    return Response(body, media_type=MEDIA[fmt], headers=headers)
