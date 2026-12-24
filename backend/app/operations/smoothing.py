"""Mean and Gaussian smoothing filters."""

import cv2
import numpy as np

from .base import Operation, Result, Slider

GROUP = "Smooth"


def _kernel_size() -> Slider:
    return Slider(
        "size", "Kernel size", 5, 3, 31, 2, unit="px",
        help="A larger kernel removes more noise and more detail.",
    )


def mean_filter(image: np.ndarray, size: int) -> Result:
    return Result([("Mean filter", cv2.blur(image, (size, size)))])


def gaussian_filter(image: np.ndarray, size: int, sigma: float) -> Result:
    notes = []
    if sigma == 0:
        used = 0.3 * ((size - 1) * 0.5 - 1) + 0.8
        notes.append(f"Sigma was set to {used:.1f} from the kernel size.")
    return Result(
        [("Gaussian filter", cv2.GaussianBlur(image, (size, size), sigma))], notes
    )


OPERATIONS = [
    Operation(
        id="mean_filter",
        group=GROUP,
        name="Mean filter",
        summary="Replaces each pixel with the average of its neighborhood.",
        run=mean_filter,
        params=(_kernel_size(),),
    ),
    Operation(
        id="gaussian_filter",
        group=GROUP,
        name="Gaussian filter",
        summary="Averages the neighborhood with more weight on nearby pixels.",
        run=gaussian_filter,
        params=(
            _kernel_size(),
            Slider(
                "sigma", "Sigma", 0, 0, 10, 0.1,
                help="Spread of the weights. 0 works it out from the kernel size.",
            ),
        ),
    ),
]
