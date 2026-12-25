"""The techniques and samples on the start page, as a ready-made file.

Online, the server sleeps when nobody uses it and needs a moment to wake up.
The files in ``start`` are delivered without it, so the page opens at once.
"""

from __future__ import annotations

import json
from pathlib import Path

from .operations import OPERATIONS

START_DIR = Path(__file__).resolve().parent / "start"
CATALOG_FILE = START_DIR / "catalog.json"

SAMPLES = {
    "coffee": "Coffee cup",
    "cat": "Cat, low contrast",
    "coins": "Coins",
    "horse": "Horse, binary",
}


def as_text() -> str:
    content = {
        "operations": [operation.describe() for operation in OPERATIONS.values()],
        "samples": [{"id": key, "name": name} for key, name in SAMPLES.items()],
    }
    return json.dumps(content, indent=2, ensure_ascii=False) + "\n"


def is_current() -> bool:
    return CATALOG_FILE.is_file() and CATALOG_FILE.read_text("utf-8") == as_text()


def update() -> None:
    """Write the file again if a technique or sample was changed."""
    if not is_current():
        CATALOG_FILE.write_text(as_text(), "utf-8", newline="\n")
