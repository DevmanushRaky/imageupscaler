"""Engine: Real-ESRGAN x4 upscaler (spandrel + PyTorch, tiled, FP16 on GPU).

Used by Anti Blur, Super Scaler and the sizing step of Ready to Print.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageFilter, ImageOps
from spandrel import ImageModelDescriptor, ModelLoader

from ..config import REALESRGAN_WEIGHTS as DEFAULT_MODEL


class Upscaler:
    def __init__(self, model_path: Path | str = DEFAULT_MODEL, tile: int = 256, overlap: int = 16):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.half = self.device.type == "cuda"
        self.tile, self.overlap = tile, overlap
        model = ModelLoader().load_from_file(str(model_path))
        assert isinstance(model, ImageModelDescriptor)
        self.scale = model.scale
        self.model = model.model.eval().to(self.device)
        if self.half:
            self.model.half()

    @torch.inference_mode()
    def _run_tiles(self, x: torch.Tensor, tile: int) -> torch.Tensor:
        _, c, h, w = x.shape
        s, o = self.scale, self.overlap
        out = torch.zeros((1, c, h * s, w * s), dtype=x.dtype, device="cpu")
        step = tile - 2 * o
        for y0 in range(0, h, step):
            for x0 in range(0, w, step):
                # padded input window (clamped to image)
                ya, yb = max(y0 - o, 0), min(y0 + step + o, h)
                xa, xb = max(x0 - o, 0), min(x0 + step + o, w)
                patch = x[:, :, ya:yb, xa:xb].to(self.device)
                res = self.model(patch)
                if self.half and not torch.isfinite(res).all():
                    # FP16 overflow on this tile: redo it in FP32
                    self.model.float()
                    try:
                        res = self.model(patch.float()).to(x.dtype)
                    finally:
                        self.model.half()
                res = res.cpu()
                # crop the overlap margin back off
                ty0, tx0 = (y0 - ya) * s, (x0 - xa) * s
                ty1 = ty0 + (min(y0 + step, h) - y0) * s
                tx1 = tx0 + (min(x0 + step, w) - x0) * s
                out[:, :, y0 * s:min(y0 + step, h) * s, x0 * s:min(x0 + step, w) * s] = res[:, :, ty0:ty1, tx0:tx1]
        return out

    def _sr(self, rgb: Image.Image) -> Image.Image:
        """One raw 4x AI pass on an RGB image."""
        arr = np.asarray(rgb, dtype=np.float32) / 255.0
        x = torch.from_numpy(arr).permute(2, 0, 1).unsqueeze(0)
        if self.half:
            x = x.half()
        tile = self.tile
        while True:
            try:
                y = self._run_tiles(x, tile)
                break
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                if tile <= 64:
                    raise
                tile //= 2
        out = (y.squeeze(0).permute(1, 2, 0).float().clamp_(0, 1).numpy() * 255.0).round().astype(np.uint8)
        return Image.fromarray(out)

    def upscale_to(self, img: Image.Image, size: tuple[int, int],
                   strip_pixels: int = 1_500_000, pad: int = 48) -> Image.Image:
        """One AI 4x pass, resized to exactly `size` (any size up to 4x; smaller = Anti Blur).

        Big images are processed in horizontal strips: each strip (with `pad` rows of
        overlap) gets the AI 4x pass and is immediately resized into its rows of the
        output. Memory stays bounded by the strip, not the whole 4x image, and resizing
        with exact source boxes means no visible seams.
        """
        img = ImageOps.exif_transpose(img)  # phone photos: honour rotation
        alpha = img.getchannel("A") if img.mode in ("RGBA", "LA") else None
        rgb = img.convert("RGB")
        w, h = rgb.size
        W, H = size
        s = self.scale
        out = Image.new("RGB", size)
        rows = max(32, strip_pixels // w)  # input rows per strip
        for y0 in range(0, h, rows):
            y1 = min(h, y0 + rows)
            a, b = max(0, y0 - pad), min(h, y1 + pad)
            sr = self._sr(rgb.crop((0, a, w, b)))
            oy0, oy1 = round(y0 * H / h), round(y1 * H / h)
            box = (0, (oy0 * h / H - a) * s, w * s, (oy1 * h / H - a) * s)  # these output rows, in sr pixels
            out.paste(sr.resize((W, oy1 - oy0), Image.LANCZOS, box=box), (0, oy0))
        if alpha is not None:
            out.putalpha(alpha.resize(size, Image.LANCZOS))
        return out

    def upscale(self, img: Image.Image, scale: int = 4) -> Image.Image:
        """scale=4: AI 4x. scale=1: Anti Blur (AI 4x pass, back to the original size)."""
        w, h = ImageOps.exif_transpose(img).size
        return self.upscale_to(img, (w * scale, h * scale))


def resize_for_print(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Mathematically resize an (already AI-upscaled) image to an exact print size.

    AI adds real detail up to 4x. Beyond that, a big banner/hoarding is viewed from
    far away, so we fill the remaining pixels with Lanczos interpolation (smooth,
    no blocky "pixel break") and add a light unsharp mask, scaled to the enlargement,
    to restore the edge contrast interpolation softens.
    """
    alpha = img.getchannel("A") if img.mode == "RGBA" else None
    rgb = img.convert("RGB")
    out = rgb.resize(size, Image.LANCZOS)
    k = size[0] / rgb.width
    if k > 1.2:
        out = out.filter(ImageFilter.UnsharpMask(radius=min(4.0, 0.6 * k), percent=60, threshold=2))
    if alpha is not None:
        out.putalpha(alpha.resize(size, Image.LANCZOS))
    return out
