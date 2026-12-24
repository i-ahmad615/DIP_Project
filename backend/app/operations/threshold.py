"""Thresholding to separate foreground from background."""

import cv2
import numpy as np

from .base import Choice, Operation, Result, Slider, When, to_gray

ADAPTIVE = When("method", ("adaptive_mean", "adaptive_gaussian"))


def segment(
    image: np.ndarray,
    method: str,
    threshold: int,
    block: int,
    offset: int,
    foreground: str,
) -> Result:
    gray = to_gray(image)
    kind = cv2.THRESH_BINARY if foreground == "bright" else cv2.THRESH_BINARY_INV
    notes = []
    if method == "manual":
        _, mask = cv2.threshold(gray, threshold, 255, kind)
    elif method == "otsu":
        level, mask = cv2.threshold(gray, 0, 255, kind | cv2.THRESH_OTSU)
        notes.append(f"Otsu chose threshold {level:.0f}.")
    else:
        adaptive = (
            cv2.ADAPTIVE_THRESH_MEAN_C
            if method == "adaptive_mean"
            else cv2.ADAPTIVE_THRESH_GAUSSIAN_C
        )
        mask = cv2.adaptiveThreshold(gray, 255, adaptive, kind, block, offset)

    share = np.count_nonzero(mask) / mask.size * 100
    notes.append(f"Foreground covers {share:.1f}% of the image.")
    return Result(
        [
            ("Threshold mask", mask),
            ("Foreground", cv2.bitwise_and(image, image, mask=mask)),
            ("Background", cv2.bitwise_and(image, image, mask=cv2.bitwise_not(mask))),
        ],
        notes,
    )


OPERATIONS = [
    Operation(
        id="threshold",
        group="Threshold",
        name="Foreground separation",
        summary="Splits the image into foreground and background by brightness.",
        run=segment,
        params=(
            Choice(
                "method", "Method", "otsu",
                (
                    ("otsu", "Otsu (automatic)"),
                    ("manual", "Manual"),
                    ("adaptive_mean", "Adaptive mean"),
                    ("adaptive_gaussian", "Adaptive Gaussian"),
                ),
                help="Adaptive methods set a threshold for each area, which helps "
                "with uneven lighting.",
            ),
            Slider("threshold", "Threshold", 127, 0, 254, when=When("method", ("manual",))),
            Slider("block", "Area size", 35, 3, 151, 2, unit="px", when=ADAPTIVE),
            Slider("offset", "Offset", 5, -30, 30, when=ADAPTIVE,
                   help="Subtracted from the local average to get the threshold."),
            Choice(
                "foreground", "Foreground is", "bright",
                (("bright", "Brighter"), ("dark", "Darker")),
                help="Whether the objects are brighter or darker than their surroundings.",
            ),
        ),
    ),
]
