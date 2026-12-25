"""Uploaded images and results, kept in memory while the server runs."""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field

import numpy as np

from . import imaging

# Name, pixels, and what the uploaded file said about itself.
NewImage = tuple[str, np.ndarray, imaging.FileInfo | None]


@dataclass
class StoredImage:
    id: str
    name: str
    pixels: np.ndarray
    file: imaging.FileInfo | None = None
    _previews: dict[int, tuple[bytes, str]] = field(default_factory=dict, repr=False)

    def preview(self, longest_side: int) -> tuple[bytes, str]:
        """A light copy for the screen and its media type, kept for reuse."""
        if longest_side not in self._previews:
            self._previews[longest_side] = imaging.preview(self.pixels, longest_side)
        return self._previews[longest_side]

    @property
    def memory(self) -> int:
        """Bytes, together with the previews."""
        return self.pixels.nbytes + sum(len(data) for data, _ in list(self._previews.values()))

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

    def __init__(self, limit_bytes: int) -> None:
        self._limit = limit_bytes
        self._images: OrderedDict[str, StoredImage] = OrderedDict()
        self._lock = threading.Lock()

    def add_all(
        self, items: list[NewImage], image_ids: list[str] | None = None
    ) -> list[StoredImage]:
        """Store images together, under new ids unless some are given."""
        ids = image_ids or [uuid.uuid4().hex for _ in items]
        added = [StoredImage(image_id, *item) for image_id, item in zip(ids, items)]
        keep = {image.id for image in added}
        with self._lock:
            for image in added:
                self._images[image.id] = image
            self._make_room(keep)
        return added

    def preview(self, image: StoredImage, longest_side: int) -> tuple[bytes, str]:
        """Previews take up memory as well, so they can push out other images."""
        made = image.preview(longest_side)
        with self._lock:
            self._make_room({image.id})
        return made

    def _make_room(self, keep: set[str]) -> None:
        used = sum(image.memory for image in self._images.values())
        for image_id in list(self._images):
            if used <= self._limit:
                break
            if image_id not in keep:
                used -= self._images.pop(image_id).memory

    def get(self, image_id: str) -> StoredImage | None:
        with self._lock:
            image = self._images.get(image_id)
            if image is not None:
                self._images.move_to_end(image_id)
            return image

    def remove(self, image_id: str) -> None:
        with self._lock:
            self._images.pop(image_id, None)
