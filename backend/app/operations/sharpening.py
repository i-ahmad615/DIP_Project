"""Laplacian and high-pass sharpening."""

import cv2
import numpy as np

from .base import Choice, Operation, Result, Slider, in_bands, to_uint8

GROUP = "Sharpen"

LAPLACIAN_KERNELS = {
    "4": np.array([[0, 1, 0], [1, -4, 1], [0, 1, 0]], np.float32),
    "8": np.array([[1, 1, 1], [1, -8, 1], [1, 1, 1]], np.float32),
}


def high_pass_kernel(size: int) -> np.ndarray:
    """The pixel itself minus the average of its neighborhood."""
    kernel = np.full((size, size), -1.0 / (size * size), np.float32)
    kernel[size // 2, size // 2] += 1.0
    return kernel


def laplacian(image: np.ndarray, neighbors: str, strength: float) -> Result:
    def work(rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        response = cv2.filter2D(rows, cv2.CV_32F, LAPLACIAN_KERNELS[neighbors])
        # The kernel's center is negative, so the response is subtracted.
        sharpened = rows.astype(np.float32) - strength * response
        return to_uint8(sharpened), to_uint8(np.abs(response))

    sharpened, response = in_bands(image, 1, work)
    return Result([("Laplacian sharpened", sharpened), ("Laplacian response", response)])


def high_pass(image: np.ndarray, size: int, strength: float) -> Result:
    def work(rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        response = cv2.filter2D(rows, cv2.CV_32F, high_pass_kernel(size))
        sharpened = rows.astype(np.float32) + strength * response
        return to_uint8(sharpened), to_uint8(np.abs(response))

    sharpened, response = in_bands(image, size // 2, work)
    return Result([("High-pass sharpened", sharpened), ("High-pass response", response)])


OPERATIONS = [
    Operation(
        id="laplacian",
        group=GROUP,
        name="Laplacian filter",
        summary="Finds rapid brightness changes and uses them to sharpen edges.",
        run=laplacian,
        params=(
            Choice(
                "neighbors", "Kernel", "4",
                (("4", "4 neighbors"), ("8", "8 neighbors")),
                help="8 neighbors also includes the diagonals, so it sharpens more.",
            ),
            Slider("strength", "Strength", 0.5, 0.1, 3, 0.1),
        ),
    ),
    Operation(
        id="high_pass",
        group=GROUP,
        name="High-pass filter",
        summary="Keeps fine detail by removing the local average, then adds it back.",
        run=high_pass,
        params=(
            Slider(
                "size", "Kernel size", 5, 3, 31, 2, unit="px",
                help="A larger kernel brings out broader detail.",
            ),
            Slider("strength", "Strength", 1, 0.1, 5, 0.1),
        ),
    ),
]
