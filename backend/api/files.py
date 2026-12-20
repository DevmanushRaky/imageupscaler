"""Files: download results, and import an image from a pasted link.

GET /api/files/{name}        download a file from assets/output
GET /api/fetch-image?url=    download an image from a public link (used by "Paste image URL")
"""
import asyncio
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, Response

from ..common import url_import
from ..common.images import EXT, open_image
from ..config import OUTPUT_DIR

router = APIRouter(tags=["Files"])


@router.get("/files/{name}")
def get_file(name: str):
    path = (OUTPUT_DIR / Path(name).name).resolve()
    if path.parent != OUTPUT_DIR.resolve() or not path.is_file():
        raise HTTPException(404, "File not found")
    return FileResponse(path, filename=path.name)  # served as an attachment download


@router.get("/fetch-image")
async def fetch_image(url: str = Query(..., max_length=2000)):
    data, filename = await asyncio.to_thread(url_import.download, url)
    img = open_image(data)  # validates it really is an image
    ext = EXT.get(img.format, "png")
    media = {"jpg": "image/jpeg", "tif": "image/tiff"}.get(ext, f"image/{ext}")
    return Response(data, media_type=media, headers={"X-Filename": f"{Path(filename).stem or 'image'}.{ext}"})
