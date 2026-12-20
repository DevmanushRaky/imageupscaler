"""Engine: Gemini image editing ("Nano Banana"). Generic: image + prompt in, image out.

The prompt itself lives with the tool that uses it (backend/prompts.py).
The API key is read from .env (GOOGLE_API_KEY) and never leaves the server.
"""
from __future__ import annotations

import io
import os
from dataclasses import dataclass

from PIL import Image, ImageOps

from ..config import GEMINI_MAX_SEND_SIDE, GEMINI_MODEL


class GeminiError(Exception):
    """A user-facing error from Gemini."""


@dataclass
class GeminiResult:
    image: Image.Image
    model: str
    note: str  # any text the model returned alongside the image


def edit_image(img: Image.Image, prompt: str, temperature: float = 1.0,
               quality: str = "4K", model: str | None = None) -> GeminiResult:
    """Send one image + prompt; returns the edited image in the original aspect ratio."""
    from google import genai
    from google.genai import errors, types

    if not os.getenv("GOOGLE_API_KEY"):
        raise GeminiError("GOOGLE_API_KEY is missing in .env")
    model = model or GEMINI_MODEL

    src = ImageOps.exif_transpose(img).convert("RGB")
    send = src.copy()
    if max(send.size) > GEMINI_MAX_SEND_SIDE:
        send.thumbnail((GEMINI_MAX_SEND_SIDE, GEMINI_MAX_SEND_SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    send.save(buf, "PNG")

    client = genai.Client()
    try:
        resp = client.models.generate_content(
            model=model,
            contents=[types.Part.from_bytes(data=buf.getvalue(), mime_type="image/png"), prompt],
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE", "TEXT"],
                temperature=temperature,
                image_config=types.ImageConfig(image_size=quality),
            ),
        )
    except errors.APIError as e:
        code = getattr(e, "code", None)
        if code in (401, 403):
            raise GeminiError("Gemini rejected the API key (check GOOGLE_API_KEY and its restrictions).")
        if code == 429:
            raise GeminiError("Gemini quota or rate limit reached. Try again in a minute or check billing.")
        raise GeminiError(f"Gemini error {code}: {getattr(e, 'message', '') or 'request failed'}")

    out, notes = None, []
    for cand in resp.candidates or []:
        for part in (cand.content.parts if cand.content else []) or []:
            if part.inline_data and part.inline_data.data:
                out = Image.open(io.BytesIO(part.inline_data.data))
                out.load()
            elif part.text:
                notes.append(part.text.strip())
    if out is None:
        reason = ""
        if resp.candidates and resp.candidates[0].finish_reason:
            reason = f" ({resp.candidates[0].finish_reason})"
        raise GeminiError("Gemini returned no image" + reason + ". Try again, or change the instructions.")

    out = out.convert("RGB")
    # Keep the exact original aspect ratio (the model may return a near-but-not-exact frame)
    want = src.width / src.height
    if abs(out.width / out.height - want) > 0.002:
        out = out.resize((out.width, max(1, round(out.width / want))), Image.LANCZOS)
    return GeminiResult(out, model, " ".join(notes)[:500])
