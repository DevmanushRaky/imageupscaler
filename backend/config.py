"""All settings in one place: folders, size limits, AI model names, timeouts."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")  # GOOGLE_API_KEY, GEMINI_IMAGE_MODEL

# ---- Folders ----
ASSETS = ROOT / "assets"
INPUT_DIR = ASSETS / "input"     # every uploaded original, untouched
OUTPUT_DIR = ASSETS / "output"   # every generated result
for _d in (INPUT_DIR, OUTPUT_DIR):
    _d.mkdir(parents=True, exist_ok=True)
REALESRGAN_WEIGHTS = ROOT / "weights" / "RealESRGAN_x4plus.pth"

# ---- Limits ----
MAX_UPLOAD_BYTES = 60 * 1024 * 1024
MAX_INPUT_PIXELS = 4096 * 4096
MAX_OUTPUT_PIXELS = 200_000_000  # largest file we write (e.g. 50 ft x 10 ft at 40 DPI)

# ---- Gemini (Ready to Print) ----
GEMINI_MODEL = os.getenv("GEMINI_IMAGE_MODEL", "gemini-nano-banana-3")  # best colour restoration in tests
GEMINI_MAX_SEND_SIDE = 3072  # downscale very large inputs before sending (cost + upload size)
GEMINI_TIMEOUT_S = 240
GEMINI_PARALLEL = 2          # cap parallel paid calls

# ---- URL import ----
URL_TIMEOUT_S = 20

# ---- Web app ----
CORS_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]
