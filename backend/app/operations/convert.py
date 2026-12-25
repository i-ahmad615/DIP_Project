"""Grayscale and binary conversion."""

import cv2
import numpy as np

from .base import Choice, Operation, Result, Slider, Switch, in_bands, to_gray, to_uint8

GROUP = "Convert"


def grayscale(image: np.ndarray, method: str) -> Result:
    if image.ndim == 2:
        return Result([("Grayscale", image.copy())], ["This image is already grayscale."])
    if method == "average":
        [gray] = in_bands(image, 0, lambda rows: [to_uint8(rows.mean(axis=2))])
        return Result([("Grayscale", gray)])
    return Result([("Grayscale", to_gray(image))])


def binary(image: np.ndarray, threshold: int, invert: bool) -> Result:
    kind = cv2.THRESH_BINARY_INV if invert else cv2.THRESH_BINARY
    _, result = cv2.threshold(to_gray(image), threshold, 255, kind)
    return Result([("Binary", result)])


OPERATIONS = [
    Operation(
        id="grayscale",
        group=GROUP,
        name="Grayscale",
        summary="Combines the red, green, and blue values into one brightness value.",
        run=grayscale,
        params=(
            Choice(
                "method",
                "Method",
                "weighted",
                (("weighted", "Weighted"), ("average", "Average")),
                help="Weighted uses 0.299 R + 0.587 G + 0.114 B, close to how "
                "the eye sees brightness.",
            ),
        ),
    ),
    Operation(
        id="binary",
        group=GROUP,
        name="Binary",
        summary="Turns every pixel black or white, depending on its brightness.",
        run=binary,
        params=(
            Slider(
                "threshold", "Threshold", 127, 0, 254,
                help="Pixels brighter than this become white.",
            ),
            Switch("invert", "Swap black and white", False),
        ),
    ),
]
