"""Uploaded images and results, kept in memory while the server runs."""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field

import numpy as np

from . import imaging

DEFAULT_LIMIT_BYTES = 1024 * 1024 * 1024


@dataclass
class StoredImage:
    id: str
    name: str
    pixels: np.ndarray
    file: imaging.FileInfo | None = None
    _views: dict[int, bytes] = field(default_factory=dict, repr=False)

    def view(self, longest_side: int | None) -> bytes:
        """PNG bytes for the browser. Reduced views are kept for reuse."""
        if longest_side is None or longest_side >= max(self.pixels.shape[:2]):
            return imaging.encode(self.pixels, "png")
        if longest_side not in self._views:
            reduced = imaging.shrink(self.pixels, longest_side)
            self._views[longest_side] = imaging.encode(reduced, "png")
        return self._views[longest_side]

    def describe(self) -> dict:
        height, width = self.pixels.shape[:2]
        channels = 1 if self.pixels.ndim == 2 else 3
        return {
            "id": self.id,
            "name": self.name,
            "width": width,
            "height": height,
            "megapixels": round(width * height / 1_000_000, 2),
            "channels": self.file.channels if self.file else channels,
            "color_mode": imaging.color_mode(self.pixels),
            "bit_depth": self.file.bit_depth if self.file else 8,
            "dpi": self.file.dpi if self.file else None,
            "format": self.file.format if self.file else None,
            "size_bytes": self.file.size_bytes if self.file else None,
            "statistics": imaging.statistics(self.pixels),
        }


class ImageStore:
    """Drops the images that were unused for longest once the limit is reached."""

    def __init__(self, limit_bytes: int = DEFAULT_LIMIT_BYTES) -> None:
        self._limit = limit_bytes
        self._images: OrderedDict[str, StoredImage] = OrderedDict()
        self._lock = threading.Lock()

    def add_all(
        self, items: list[tuple[str, np.ndarray, imaging.FileInfo | None]]
    ) -> tuple[list[StoredImage], list[str]]:
        """Store images together. Returns them and the ids that were dropped."""
        added = [StoredImage(uuid.uuid4().hex, *item) for item in items]
        keep = {image.id for image in added}
        dropped: list[str] = []
        with self._lock:
            for image in added:
                self._images[image.id] = image
            used = sum(image.pixels.nbytes for image in self._images.values())
            for image_id in list(self._images):
                if used <= self._limit:
                    break
                if image_id not in keep:
                    used -= self._images.pop(image_id).pixels.nbytes
                    dropped.append(image_id)
        return added, dropped

    def get(self, image_id: str) -> StoredImage | None:
        with self._lock:
            image = self._images.get(image_id)
            if image is not None:
                self._images.move_to_end(image_id)
            return image

    def ids(self) -> list[str]:
        with self._lock:
            return list(self._images)

    def remove(self, image_id: str) -> None:
        with self._lock:
            self._images.pop(image_id, None)
