"""Uploaded images and results, kept in memory while the server runs."""

from __future__ import annotations

import threading
import time
import uuid
from collections import Counter, OrderedDict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

import numpy as np

from . import imaging, shared
from .work import person

# Name, pixels, and what the uploaded file said about itself.
NewImage = tuple[str, np.ndarray, imaging.FileInfo | None]
# Whose image it is, and its id.
Key = tuple[str, str]


@dataclass
class StoredImage:
    id: str
    name: str
    pixels: np.ndarray
    file: imaging.FileInfo | None = None
    added: float = field(default_factory=time.time)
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
    """Drops the images that were unused for longest once the limit is reached.

    Everybody has their own images. For others, an image does not exist, even if they know
    its id. The store finds out by itself who is asking, so that no request can forget to.
    """

    # Seconds until this copy of the server asks again who has left at another one.
    LOOK_AFTER = 5 * 60
    # Long enough for every copy to ask, also for one that had nothing to do for a while.
    KEEP_SHARED = 24 * 60 * 60

    def __init__(self, limit_bytes: int) -> None:
        self._limit = limit_bytes
        self._images: OrderedDict[Key, StoredImage] = OrderedDict()
        self._waiting: Counter[Key] = Counter()
        self._restored: Counter[Key] = Counter()
        self._looked_at = float("-inf")
        self._lock = threading.Lock()

    @staticmethod
    def _key(image_id: str) -> Key:
        return person.get(), image_id

    @contextmanager
    def hold(self, image_ids: Iterable[str], restored: bool = False) -> Iterator[None]:
        """Drop these images last, while a request waits for its turn to use them.

        They can also be added later. Without its image, a request is sent again together
        with the file. Then the image is ``restored``, and it is dropped even later, because
        there is no second time.
        """
        keys = Counter({self._key(image_id) for image_id in image_ids})
        held = self._restored if restored else self._waiting
        with self._lock:
            held.update(keys)
        try:
            yield
        finally:
            with self._lock:
                held.subtract(keys)
                for key in keys:
                    if not held[key]:
                        del held[key]

    def add_all(
        self, items: list[NewImage], image_ids: list[str] | None = None
    ) -> list[StoredImage]:
        """Store images together, under new ids unless some are given."""
        ids = image_ids or [uuid.uuid4().hex for _ in items]
        added = {
            self._key(image_id): StoredImage(image_id, *item) for image_id, item in zip(ids, items)
        }
        with self._lock:
            self._images.update(added)
            self._make_room(set(added))
        return list(added.values())

    def preview(self, image: StoredImage, longest_side: int) -> tuple[bytes, str]:
        """Previews take up memory as well, so they can push out other images."""
        made = image.preview(longest_side)
        with self._lock:
            self._make_room({self._key(image.id)})
        return made

    def _make_room(self, keep: set[Key]) -> None:
        restored = [key for key in self._images if key in self._restored]
        others = [key for key in self._images if key not in self._restored]
        # Sorting keeps the order of images that are equal, so the oldest ones come first.
        others.sort(key=lambda key: key in self._waiting)
        # New results do not push out restored images. Those have the whole limit as well.
        for group, counted in (others, self._images), (restored, restored):
            used = sum(self._images[key].memory for key in counted)
            for key in group:
                if used <= self._limit:
                    break
                if key not in keep:
                    used -= self._images.pop(key).memory

    def get(self, image_id: str) -> StoredImage | None:
        key = self._key(image_id)
        with self._lock:
            image = self._images.get(key)
            if image is not None:
                self._images.move_to_end(key)
            return image

    def remove(self, image_id: str) -> None:
        with self._lock:
            self._images.pop(self._key(image_id), None)

    def _forget(self, who: str, before: float) -> None:
        with self._lock:
            for key, image in list(self._images.items()):
                if key[0] == who and image.added <= before:
                    del self._images[key]

    def clear(self) -> None:
        """Remove all images of the person asking, who leaves."""
        who, now = person.get(), time.time()
        self._forget(who, now)
        shared.put(f"left-{who}", now, self.KEEP_SHARED)

    def forget_left(self) -> None:
        """Remove the images of people who have left at another copy of the server."""
        now = time.monotonic()
        with self._lock:
            if now - self._looked_at < self.LOOK_AFTER or not shared.is_there():
                return
            self._looked_at = now
            people = {who for who, _ in self._images}
        for who in people:
            if left := shared.get(f"left-{who}"):
                self._forget(who, left)
