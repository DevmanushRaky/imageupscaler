"""Colour options for Super Scaler: Pure Match (same colours as the original) and Prism Shift (more vivid)."""
from PIL import Image, ImageEnhance, ImageStat


def pure_match(out: Image.Image, original: Image.Image) -> Image.Image:
    """Shift each RGB channel so its mean and spread match the original's.

    AI upscalers can drift colours slightly; this pulls them back. Stats come from
    small thumbnails, the correction is a per-channel lookup table (fast on big images).
    """
    probe = (512, 512)
    ref = original.convert("RGB").copy()
    ref.thumbnail(probe)
    cur = out.convert("RGB").copy()
    cur.thumbnail(probe)
    rs, cs = ImageStat.Stat(ref), ImageStat.Stat(cur)
    luts = []
    for m_ref, s_ref, m_cur, s_cur in zip(rs.mean, rs.stddev, cs.mean, cs.stddev):
        k = min(1.5, max(0.67, s_ref / s_cur)) if s_cur > 1 else 1.0
        luts += [max(0, min(255, round((v - m_cur) * k + m_ref))) for v in range(256)]
    alpha = out.getchannel("A") if out.mode == "RGBA" else None
    res = out.convert("RGB").point(luts)
    if alpha is not None:
        res.putalpha(alpha)
    return res


def prism_shift(out: Image.Image, saturation: float = 1.18, contrast: float = 1.06) -> Image.Image:
    """Richer, more vivid colours with a touch more contrast; hues stay the same."""
    alpha = out.getchannel("A") if out.mode == "RGBA" else None
    res = ImageEnhance.Contrast(ImageEnhance.Color(out.convert("RGB")).enhance(saturation)).enhance(contrast)
    if alpha is not None:
        res.putalpha(alpha)
    return res
