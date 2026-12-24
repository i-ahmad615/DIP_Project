"""HTTP routes. The browser talks to the image code only through this file."""

from __future__ import annotations

import mimetypes
import re
import time
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote

import cv2
from fastapi import FastAPI, HTTPException, Query, Response, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import imaging
from .operations import OPERATIONS, OperationError
from .store import ImageStore, StoredImage

APP_DIR = Path(__file__).resolve().parent
SAMPLES_DIR = APP_DIR / "samples"
STATIC_DIR = APP_DIR / "static"

SAMPLES = {
    "coffee": "Coffee cup",
    "cat": "Cat, low contrast",
    "coins": "Coins",
    "horse": "Horse, binary",
}

# Images never change once stored, so the browser may keep them.
CACHE = {"Cache-Control": "private, max-age=86400, immutable"}

# Windows can report the wrong type for these files, and the page then stays blank.
for suffix, media_type in {
    ".js": "text/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
}.items():
    mimetypes.add_type(media_type, suffix)

app = FastAPI(title="Digital Image Enhancement and Analysis System")
store = ImageStore()


class ProcessRequest(BaseModel):
    operation: str
    image_id: str
    second_image_id: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


def _find(image_id: str) -> StoredImage:
    image = store.get(image_id)
    if image is None:
        raise HTTPException(
            404, "This image is no longer in memory. Upload it again to continue."
        )
    return image


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")


def _base_name(image: StoredImage) -> str:
    """File name without extension. Results are stored without one."""
    name = Path(image.name).stem if image.file else image.name
    return name[-120:] or "image"


def _add_upload(name: str, data: bytes) -> dict:
    try:
        pixels, info = imaging.read_image(data)
    except imaging.ImageError as error:
        raise HTTPException(422, str(error)) from error
    images, dropped = store.add_all([(name, pixels, info)])
    return {"image": images[0].describe(), "dropped": dropped}


@app.get("/api/operations")
def list_operations() -> list[dict]:
    return [operation.describe() for operation in OPERATIONS.values()]


@app.get("/api/samples")
def list_samples() -> list[dict]:
    return [{"id": key, "name": name} for key, name in SAMPLES.items()]


@app.get("/api/samples/{sample_id}/view")
def view_sample(sample_id: str) -> Response:
    return Response(_read_sample(sample_id), media_type="image/png")


@app.post("/api/samples/{sample_id}", status_code=201)
def open_sample(sample_id: str) -> dict:
    return _add_upload(f"{sample_id}.png", _read_sample(sample_id))


def _read_sample(sample_id: str) -> bytes:
    if sample_id not in SAMPLES:
        raise HTTPException(404, "There is no such sample image.")
    return (SAMPLES_DIR / f"{sample_id}.png").read_bytes()


@app.get("/api/images")
def list_images() -> list[str]:
    """Ids still in memory, so a reloaded page knows what it can still show."""
    return store.ids()


@app.post("/api/images", status_code=201)
def upload_image(file: UploadFile) -> dict:
    # Read one byte past the limit so an oversized file is noticed but not loaded.
    data = file.file.read(imaging.MAX_UPLOAD_BYTES + 1)
    return _add_upload(Path(file.filename or "image").name, data)


@app.delete("/api/images/{image_id}", status_code=204)
def delete_image(image_id: str) -> None:
    store.remove(image_id)


@app.get("/api/images/{image_id}/view")
def view_image(
    image_id: str, size: Annotated[int | None, Query(ge=32, le=4096)] = None
) -> Response:
    try:
        data = _find(image_id).view(size)
    except imaging.ImageError as error:
        raise HTTPException(422, str(error)) from error
    return Response(data, media_type="image/png", headers=CACHE)


@app.get("/api/images/{image_id}/histogram")
def image_histogram(image_id: str) -> dict[str, list[int]]:
    return imaging.histogram(_find(image_id).pixels)


@app.get("/api/images/{image_id}/download")
def download_image(
    image_id: str,
    format: str = "png",
    quality: Annotated[int, Query(ge=1, le=100)] = 95,
) -> Response:
    image = _find(image_id)
    try:
        data = imaging.encode(image.pixels, format, quality)
    except imaging.ImageError as error:
        raise HTTPException(422, str(error)) from error
    extension, media_type = imaging.SAVE_FORMATS[format]
    filename = quote(f"{_base_name(image)}{extension}", safe="")
    return Response(
        data,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@app.post("/api/process")
def process(request: ProcessRequest) -> dict:
    operation = OPERATIONS.get(request.operation)
    if operation is None:
        raise HTTPException(404, "There is no such technique.")
    image = _find(request.image_id)

    try:
        params = operation.read_params(request.params)
        arguments = dict(params)
        if operation.needs_second(params):
            if request.second_image_id is None:
                raise OperationError(f"{operation.name} needs a second image.")
            arguments["second"] = _find(request.second_image_id).pixels
        started = time.perf_counter()
        result = operation.run(image.pixels, **arguments)
        elapsed = (time.perf_counter() - started) * 1000
    except OperationError as error:
        raise HTTPException(422, str(error)) from error
    except (cv2.error, MemoryError) as error:
        raise HTTPException(
            500, f"{operation.name} could not process this image."
        ) from error

    base = _base_name(image)
    images, dropped = store.add_all(
        [
            (f"{base}-{_slug(label)}", pixels, None)
            for label, pixels in result.images
        ]
    )
    return {
        "outputs": [
            {"label": label, "image": stored.describe()}
            for (label, _), stored in zip(result.images, images)
        ],
        "notes": result.notes,
        "params": params,
        "elapsed_ms": round(elapsed, 1),
        "dropped": dropped,
    }


# The built interface. Added last so that it does not hide the API routes.
if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="interface")
