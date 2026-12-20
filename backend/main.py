"""AI Image Studio API. Each tool is its own router in backend/api/.

  POST /api/ready-to-print   Tool 1 · Gemini restore + enhance      (api/ready_to_print.py)
  POST /api/anti-blur        Tool 2 · same-size blur/noise removal  (api/anti_blur.py)
  POST /api/super-scaler     Tool 3 · 2x / 4x / 8x for print         (api/super_scaler.py)
  GET  /api/files/{name}     download a result                      (api/files.py)
  GET  /api/fetch-image      import an image from a link            (api/files.py)
  GET  /api/health

Run from the project root:  uvicorn backend.main:app --port 8000
Interactive docs:           http://localhost:8000/docs
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import anti_blur, files, ready_to_print, super_scaler
from .common import runtime
from .config import CORS_ORIGINS


@asynccontextmanager
async def lifespan(_):
    runtime.load_models()
    yield


app = FastAPI(title="AI Image Studio", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Output-File", "X-Full-Size", "X-Model", "X-Filename"],
)

for module in (ready_to_print, anti_blur, super_scaler, files):
    app.include_router(module.router, prefix="/api")


@app.get("/api/health", tags=["Health"])
def health():
    return {"ok": True, "device": str(runtime.upscaler().device)}
