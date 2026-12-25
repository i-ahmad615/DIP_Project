"""Contrast stretching and histogram equalization."""

import cv2
import numpy as np

from .base import Choice, Operation, Result, Slider, by_level, count_levels, to_uint8

GROUP = "Enhance"


def _limits(values: np.ndarray, clip: float) -> tuple[float, float]:
    """Darkest and brightest level left after ignoring ``clip`` percent at each end."""
    counts = count_levels(values)
    share = np.cumsum(counts) / values.size * 100
    low = int(np.searchsorted(share, clip, side="right"))
    high = int(np.searchsorted(share, 100 - clip, side="left"))
    return low, high


def _stretch(values: np.ndarray, low: float, high: float) -> np.ndarray:
    return to_uint8((values.astype(np.float32) - low) * 255.0 / (high - low))


def contrast_stretching(image: np.ndarray, clip: float, color: str) -> Result:
    flat = "The image has a single brightness level, so there is no range to stretch."
    if image.ndim == 3 and color == "separate":
        result, ranges = image.copy(), []
        for name, index in (("R", 2), ("G", 1), ("B", 0)):
            low, high = _limits(image[:, :, index], clip)
            if high > low:
                result[:, :, index] = by_level(
                    image[:, :, index], lambda levels: _stretch(levels, low, high)
                )
                ranges.append(f"{name} {low}–{high}")
        notes = [f"Stretched to 0–255: {', '.join(ranges)}."] if ranges else [flat]
        return Result([("Contrast stretched", result)], notes)

    # One range for all channels keeps the balance between the colors.
    low, high = _limits(image, clip)
    if high <= low:
        return Result([("Contrast stretched", image.copy())], [flat])
    return Result(
        [("Contrast stretched", by_level(image, lambda levels: _stretch(levels, low, high)))],
        [f"Levels {low}–{high} were stretched to 0–255."],
    )


def histogram_equalization(image: np.ndarray, color: str) -> Result:
    if image.ndim == 2:
        result = cv2.equalizeHist(image)
    elif color == "separate":
        result = cv2.merge([cv2.equalizeHist(plane) for plane in cv2.split(image)])
    else:
        # Equalize brightness (Y) only and leave the two color channels alone.
        parts = list(cv2.split(cv2.cvtColor(image, cv2.COLOR_BGR2YCrCb)))
        parts[0] = cv2.equalizeHist(parts[0])
        result = cv2.cvtColor(cv2.merge(parts), cv2.COLOR_YCrCb2BGR)
    return Result([("Equalized", result)])


OPERATIONS = [
    Operation(
        id="contrast_stretching",
        group=GROUP,
        name="Contrast stretching",
        summary="Spreads the brightness range of the image over the full 0–255 scale.",
        run=contrast_stretching,
        params=(
            Slider(
                "clip", "Ignore extremes", 1, 0, 10, 0.5, unit="%",
                help="Leaves out the darkest and brightest pixels when finding the "
                "range. 0 uses the exact minimum and maximum.",
            ),
            Choice(
                "color", "Color channels", "together",
                (("together", "Together"), ("separate", "Separately")),
                help="Together keeps the colors natural. Has no effect on grayscale images.",
            ),
        ),
    ),
    Operation(
        id="histogram_equalization",
        group=GROUP,
        name="Histogram equalization",
        summary="Redistributes brightness so that all levels are used more evenly.",
        run=histogram_equalization,
        params=(
            Choice(
                "color", "Apply to", "brightness",
                (("brightness", "Brightness only"), ("separate", "Each channel")),
                help="Brightness only avoids color shifts. Has no effect on grayscale images.",
            ),
        ),
    ),
]
