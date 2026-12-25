"""Reading, describing, and writing images.

Inside the application every image is a NumPy ``uint8`` array: two dimensions
for grayscale and binary images, three dimensions in OpenCV's BGR order for
color images.
"""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

MAX_UPLOAD_BYTES = 40 * 1024 * 1024
MAX_PIXELS = 50_000_000

READABLE_FORMATS = {"JPEG", "MPO", "PNG", "BMP", "TIFF", "WEBP"}
GRAY_MODES = {"1", "L", "LA", "I", "F"}

# File extension -> (OpenCV extension, MIME type)
SAVE_FORMATS = {
    "png": (".png", "image/png"),
    "jpg": (".jpg", "image/jpeg"),
    "bmp": (".bmp", "image/bmp"),
    "tiff": (".tiff", "image/tiff"),
}


class ImageError(ValueError):
    """An image could not be read or written. The message is shown to the user."""


@dataclass(frozen=True)
class FileInfo:
    """What the uploaded file said about itself."""

    format: str
    size_bytes: int
    channels: int
    bit_depth: int
    dpi: tuple[int, int] | None


def read_image(data: bytes) -> tuple[np.ndarray, FileInfo]:
    """Decode an uploaded file into an 8-bit grayscale or BGR array."""
    if not data:
        raise ImageError("The file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ImageError(f"The file is larger than {MAX_UPLOAD_BYTES // 1024 // 1024} MB.")

    header, has_alpha = _read_header(data)
    buffer = np.frombuffer(data, np.uint8)
    if has_alpha:
        flags = cv2.IMREAD_UNCHANGED
    elif header.channels == 1:
        flags = cv2.IMREAD_GRAYSCALE | cv2.IMREAD_ANYDEPTH
    else:
        # Unlike IMREAD_UNCHANGED, this also applies the camera's rotation tag.
        flags = cv2.IMREAD_COLOR | cv2.IMREAD_ANYDEPTH

    try:
        pixels = cv2.imdecode(buffer, flags)
    except cv2.error:
        pixels = None
    if pixels is None:
        raise ImageError("The file is damaged or is not a supported image.")

    return _flatten_alpha(_to_8_bit(pixels)), header


def _read_header(data: bytes) -> tuple[FileInfo, bool]:
    """Read size, channels, and DPI without decoding the pixels."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                file_format = image.format or ""
                width, height = image.size
                mode = image.mode
                bands = image.getbands()
                has_alpha = "A" in bands or "transparency" in image.info
                dpi = _clean_dpi(image.info.get("dpi"))
    except Image.DecompressionBombError as error:
        raise ImageError(_too_many_pixels()) from error
    except Exception as error:
        raise ImageError("The file is damaged or is not a supported image.") from error

    if file_format not in READABLE_FORMATS:
        raise ImageError("Use a JPG, PNG, BMP, TIFF, or WebP image.")
    if width * height > MAX_PIXELS:
        raise ImageError(_too_many_pixels())

    if mode in GRAY_MODES or mode.startswith("I;"):
        channels = 1
    else:
        channels = 3
    if mode == "1":
        bit_depth = 1
    elif mode.startswith("I;16"):
        bit_depth = 16
    elif mode in {"I", "F"}:
        bit_depth = 32
    else:
        bit_depth = 8

    info = FileInfo(
        format="JPEG" if file_format == "MPO" else file_format,
        size_bytes=len(data),
        channels=channels + int(has_alpha),
        bit_depth=bit_depth,
        dpi=dpi,
    )
    return info, has_alpha


def _too_many_pixels() -> str:
    return f"The image has more than {MAX_PIXELS // 1_000_000} megapixels."


def _clean_dpi(value: object) -> tuple[int, int] | None:
    try:
        x, y = (round(float(part)) for part in value)  # type: ignore[union-attr]
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        return None
    return (x, y) if x > 1 and y > 1 else None


def _to_8_bit(pixels: np.ndarray) -> np.ndarray:
    if pixels.dtype == np.uint8:
        return pixels
    if pixels.dtype == np.uint16:
        return np.round(pixels / 257.0).astype(np.uint8)
    values = np.nan_to_num(pixels.astype(np.float64))
    low, high = float(values.min()), float(values.max())
    if high <= low:
        return np.zeros(pixels.shape, np.uint8)
    return np.round((values - low) * 255.0 / (high - low)).astype(np.uint8)


def _flatten_alpha(pixels: np.ndarray) -> np.ndarray:
    """Place transparent images on white, because the filters use opaque pixels."""
    if pixels.ndim == 2 or pixels.shape[2] == 3:
        return pixels
    if pixels.shape[2] == 1:
        return pixels[:, :, 0]
    if pixels.shape[2] == 2:
        color, alpha = pixels[:, :, 0], pixels[:, :, 1]
    else:
        color, alpha = pixels[:, :, :3], pixels[:, :, 3:4]
    weight = alpha.astype(np.float32) / 255.0
    blended = color.astype(np.float32) * weight + 255.0 * (1.0 - weight)
    return np.round(blended).astype(np.uint8)


def to_gray(pixels: np.ndarray) -> np.ndarray:
    """Weighted grayscale: 0.299 R + 0.587 G + 0.114 B."""
    return pixels if pixels.ndim == 2 else cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY)


def color_mode(pixels: np.ndarray) -> str:
    if pixels.ndim == 3:
        return "RGB color"
    extremes = np.count_nonzero(pixels == 0) + np.count_nonzero(pixels == 255)
    return "Binary" if extremes == pixels.size else "Grayscale"


def statistics(pixels: np.ndarray) -> dict[str, float]:
    """Brightness statistics. The standard deviation is a measure of contrast."""
    gray = to_gray(pixels)
    mean, deviation = cv2.meanStdDev(gray)
    return {
        "min": int(gray.min()),
        "max": int(gray.max()),
        "mean": round(float(mean[0][0]), 1),
        "std": round(float(deviation[0][0]), 1),
    }


def histogram(pixels: np.ndarray) -> dict[str, list[int]]:
    """Pixel counts for each of the 256 levels, for brightness and each channel."""

    def count(plane: np.ndarray) -> list[int]:
        return np.bincount(plane.ravel(), minlength=256).tolist()

    result = {"gray": count(to_gray(pixels))}
    if pixels.ndim == 3:
        for index, name in ((2, "red"), (1, "green"), (0, "blue")):
            result[name] = count(pixels[:, :, index])
    return result


def shrink(pixels: np.ndarray, longest_side: int) -> np.ndarray:
    """Scale down for display. Smaller images are returned as they are."""
    height, width = pixels.shape[:2]
    scale = longest_side / max(height, width)
    if scale >= 1:
        return pixels
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    return cv2.resize(pixels, size, interpolation=cv2.INTER_AREA)


def preview(pixels: np.ndarray, longest_side: int) -> tuple[bytes, str]:
    """A light copy for the screen, with its media type.

    A photo is several times smaller as a high-quality JPG than as a PNG. Binary
    images stay PNG, because JPG would blur their edges and save nothing.
    """
    reduced = shrink(pixels, longest_side)
    if color_mode(pixels) == "Binary":
        return encode(reduced, "png"), "image/png"
    options = [
        cv2.IMWRITE_JPEG_QUALITY, 92,
        # Keep the color of every pixel, which JPG otherwise shares between four.
        cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444,
    ]  # fmt: skip
    return cv2.imencode(".jpg", reduced, options)[1].tobytes(), "image/jpeg"


def encode(pixels: np.ndarray, file_format: str, quality: int = 95) -> bytes:
    if file_format not in SAVE_FORMATS:
        raise ImageError("Choose PNG, JPG, BMP, or TIFF.")
    extension, _ = SAVE_FORMATS[file_format]
    options = {
        "png": [cv2.IMWRITE_PNG_COMPRESSION, 3],
        "jpg": [cv2.IMWRITE_JPEG_QUALITY, quality],
    }.get(file_format, [])
    try:
        done, data = cv2.imencode(extension, pixels, options)
    except cv2.error:
        done = False
    if not done:
        raise ImageError(f"This image is too large to save as {file_format.upper()}.")
    return data.tobytes()
