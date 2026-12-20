"""Shared runtime: the loaded Real-ESRGAN model and the queues that protect GPU and Gemini."""
import asyncio

from fastapi import HTTPException
from PIL import Image

from ..config import GEMINI_PARALLEL, GEMINI_TIMEOUT_S
from ..engines.gemini import GeminiError, GeminiResult, edit_image
from ..engines.realesrgan import Upscaler

gpu_lock = asyncio.Lock()                            # one GPU job at a time
gemini_slots = asyncio.Semaphore(GEMINI_PARALLEL)    # cap parallel paid Gemini calls
_upscaler: Upscaler | None = None


def load_models() -> None:
    global _upscaler
    _upscaler = Upscaler()


def upscaler() -> Upscaler:
    assert _upscaler is not None, "models not loaded"
    return _upscaler


async def on_gpu(fn, *args):
    """Run a blocking GPU function in a thread, one job at a time."""
    async with gpu_lock:
        return await asyncio.to_thread(fn, *args)


async def gemini_edit(img: Image.Image, prompt: str, temperature: float) -> GeminiResult:
    """One Gemini image edit (4K), queued and with a timeout; errors become HTTP errors."""
    async with gemini_slots:
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(edit_image, img, prompt, temperature, "4K"), GEMINI_TIMEOUT_S)
        except asyncio.TimeoutError:
            raise HTTPException(504, "Gemini took too long. Please try again.")
        except GeminiError as e:
            raise HTTPException(502, str(e))
