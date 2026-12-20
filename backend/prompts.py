"""Prompts for the Gemini-based tools. Edit wording here; nothing else needs to change.

Ready to Print = restore + enhance for print. Two dials shape the prompt:
  creativity  (0-100): how much new fine detail the model may add
  resemblance (0-100): how closely the result must match the original
plus the user's optional prompt.
"""

READY_BASE = """Restore and enhance this image so it is clean, sharp and ready for high-quality printing.
- Remove blur, noise, pixelation, JPEG compression blotches, scratches, dust, stains and creases.
- Rebuild blurred, smudged or broken faces so they look natural, keeping each person's identity, expression and skin tone.
- Restore faded, washed-out or yellowed areas so their colours match the well-preserved parts, with no visible boundary.
- Fill holes, tears and missing patches by continuing the surrounding content, patterns and textures seamlessly."""

CREATIVITY = [  # (upper bound, instruction)
    (20, "Detail: add almost no new detail. Only sharpen and clean what is already there; do not invent texture."),
    (45, "Detail: add natural fine detail and texture where the image is soft, in the same style."),
    (75, "Detail: add rich, crisp fine detail and intricate texture throughout, in the same style."),
    (101, "Detail: re-render all fine detail freely with highly intricate texture, motifs and finish, in the same style."),
]

RESEMBLANCE = [
    (35, "Fidelity: keep the composition, subjects and design, but you may refresh the look: cleaner, brighter colours and a crisper, more polished rendering."),
    (70, "Fidelity: keep the composition, subjects, colours, patterns, text and art style the same. Small detail-level differences are fine."),
    (101, "Fidelity: stay extremely faithful to the original. Identical composition, shapes, colours, patterns, faces and text; change nothing except removing damage and adding fine detail."),
]

READY_TEMPLATE = """{base}

{creativity}
{resemblance}

Always:
- Same framing, crop and aspect ratio. No zooming, no borders, no watermark.
- Same art style and medium: a painting stays a painting, a photo stays a photo, a textile design stays a textile design.
{note}
Output: the enhanced image only."""


def _pick(table: list[tuple[int, str]], value: int) -> str:
    return next(text for bound, text in table if value < bound)


def ready_to_print(creativity: int = 35, resemblance: int = 60, user_prompt: str = "") -> str:
    user_prompt = " ".join(user_prompt.split())[:500]  # one line, max 500 chars
    note = f'- The user asks: "{user_prompt}"\n' if user_prompt else ""
    return READY_TEMPLATE.format(
        base=READY_BASE, creativity=_pick(CREATIVITY, creativity),
        resemblance=_pick(RESEMBLANCE, resemblance), note=note)


def ready_temperature(creativity: int) -> float:
    """More creativity, more variation."""
    return round(0.3 + 0.9 * creativity / 100, 2)


# ---------------------------------------------------------------------------
# Anti Blur · Pro mode. Same size as the input; only the style line changes.
# ---------------------------------------------------------------------------

ANTI_BLUR_TEMPLATE = """Remove the blur from this image and make it sharp and clean.
- Fix motion blur, out-of-focus blur, softness, noise, pixelation and JPEG compression blotches.
- Make edges, lines, outlines, text and pattern repeats crisp and well defined.
{style}

Always:
- Same composition, framing, crop and aspect ratio. No zooming, no borders, no watermark.
- Same colours, subjects, faces, patterns, motifs and text. Do not add, remove or move anything.
- Same art style and medium: a painting stays a painting, a photo stays a photo, a textile design stays a textile design.

Output: the sharpened image only."""

ANTI_BLUR_STYLE = {
    "neutral": "- Neutral: only recover what is already there. Do not invent new texture or detail.",
    "creative": "- Creative+: where detail is lost, re-create rich, crisp fine detail and texture (fabric weave, "
                "hair, foliage, ornament, print texture) that fits the image naturally.",
}
ANTI_BLUR_TEMPERATURE = {"neutral": 0.2, "creative": 0.9}


def anti_blur(style: str = "neutral") -> str:
    return ANTI_BLUR_TEMPLATE.format(style=ANTI_BLUR_STYLE[style])


def anti_blur_temperature(style: str = "neutral") -> float:
    return ANTI_BLUR_TEMPERATURE[style]


# ---------------------------------------------------------------------------
# Super Scaler · Creative mode (Gemini). Output is sized to 2x/4x/8x afterwards.
# ---------------------------------------------------------------------------

SCALER_TEMPLATE = """Upscale this image for large-format printing.
- Make it high resolution: crisp edges, clean lines and rich, natural fine detail and texture everywhere.
- Remove blur, noise, pixelation and JPEG compression blotches.
{colour}

Always:
- Same composition, framing, crop and aspect ratio. No zooming, no borders, no watermark.
- Same subjects, faces, patterns, motifs and text. Do not add, remove or move anything.
- Same art style and medium: a painting stays a painting, a photo stays a photo, a textile design stays a textile design.

Output: the upscaled image only."""

SCALER_COLOUR = {
    "pure": "- Colours: keep exactly the same colours, brightness and contrast as the original.",
    "prism": "- Colours: make the colours richer, cleaner and more vivid, with slightly more contrast, keeping the same hues.",
}


def super_scaler(colour: str = "pure") -> str:
    return SCALER_TEMPLATE.format(colour=SCALER_COLOUR[colour])
