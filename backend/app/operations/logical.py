"""AND, OR, and NOT on binary images."""

import cv2
import numpy as np

from .base import Choice, Operation, Result, Slider, When, match_size, to_gray

GROUP = "Logical"
MANUAL = When("method", ("manual",))


def _binarize(image, method, threshold, label, notes) -> np.ndarray:
    gray = to_gray(image)
    if method == "otsu":
        level, result = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
        notes.append(f"{label}: Otsu chose threshold {level:.0f}.")
        return result
    return cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY)[1]


def _combine(name, function, image, second, method, threshold, second_threshold) -> Result:
    notes: list[str] = []
    second = match_size(image, second, notes)
    a = _binarize(image, method, threshold, "First image", notes)
    b = _binarize(second, method, second_threshold, "Second image", notes)
    return Result(
        [(name, function(a, b)), ("First (binary)", a), ("Second (binary)", b)],
        notes,
    )


def logical_and(image, method, threshold, second_threshold, second=None) -> Result:
    return _combine(
        "AND", cv2.bitwise_and, image, second, method, threshold, second_threshold
    )


def logical_or(image, method, threshold, second_threshold, second=None) -> Result:
    return _combine(
        "OR", cv2.bitwise_or, image, second, method, threshold, second_threshold
    )


def logical_not(image, method, threshold) -> Result:
    notes: list[str] = []
    a = _binarize(image, method, threshold, "Image", notes)
    return Result([("NOT", cv2.bitwise_not(a)), ("Input (binary)", a)], notes)


METHOD = Choice(
    "method", "Convert to binary with", "otsu",
    (("otsu", "Otsu (automatic)"), ("manual", "Manual threshold")),
    help="Logical operations work on black and white pixels, so images are converted first.",
)
FIRST = Slider("threshold", "First image threshold", 127, 0, 254, when=MANUAL)
SECOND = Slider("second_threshold", "Second image threshold", 127, 0, 254, when=MANUAL)
ONLY = Slider("threshold", "Threshold", 127, 0, 254, when=MANUAL)

OPERATIONS = [
    Operation(
        id="and",
        group=GROUP,
        name="AND",
        summary="White only where both images are white.",
        run=logical_and,
        second_image=True,
        params=(METHOD, FIRST, SECOND),
    ),
    Operation(
        id="or",
        group=GROUP,
        name="OR",
        summary="White where at least one of the images is white.",
        run=logical_or,
        second_image=True,
        params=(METHOD, FIRST, SECOND),
    ),
    Operation(
        id="not",
        group=GROUP,
        name="NOT",
        summary="Swaps black and white.",
        run=logical_not,
        params=(METHOD, ONLY),
    ),
]
