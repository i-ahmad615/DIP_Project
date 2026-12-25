"""Sobel, Prewitt, and Canny edge detection."""

from collections.abc import Callable

import cv2
import numpy as np

from .base import Choice, Operation, OperationError, Result, Slider, in_bands, to_gray, to_uint8

GROUP = "Edges"

PREWITT_X = np.array([[-1, 0, 1], [-1, 0, 1], [-1, 0, 1]], np.float32)
PREWITT_Y = PREWITT_X.T


# Gradients have a sign, so edges are shown by absolute value or magnitude.
SHOWN = {
    "combined": cv2.magnitude,
    "x": lambda gx, gy: np.abs(gx),
    "y": lambda gx, gy: np.abs(gy),
}


def _select(
    name: str,
    image: np.ndarray,
    margin: int,
    gradients: Callable[[np.ndarray], tuple[np.ndarray, np.ndarray]],
    direction: str,
) -> Result:
    chosen = list(SHOWN) if direction == "all" else [direction]

    def work(rows: np.ndarray) -> list[np.ndarray]:
        gx, gy = gradients(rows)
        return [to_uint8(SHOWN[key](gx, gy)) for key in chosen]

    labels = [f"{name} {key if key == 'combined' else key.upper()}" for key in chosen]
    return Result(list(zip(labels, in_bands(to_gray(image), margin, work))))


def sobel(image: np.ndarray, direction: str, size: str) -> Result:
    ksize = int(size)
    # Larger kernels have larger weights. Scale them to match the 3 x 3 kernel.
    derivative, smooth = cv2.getDerivKernels(1, 0, ksize)
    scale = 4.0 / float(derivative[derivative > 0].sum() * smooth.sum())

    def gradients(rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return (
            cv2.Sobel(rows, cv2.CV_32F, 1, 0, ksize=ksize, scale=scale),
            cv2.Sobel(rows, cv2.CV_32F, 0, 1, ksize=ksize, scale=scale),
        )

    return _select("Sobel", image, ksize // 2, gradients, direction)


def prewitt(image: np.ndarray, direction: str) -> Result:
    def gradients(rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return (
            cv2.filter2D(rows, cv2.CV_32F, PREWITT_X),
            cv2.filter2D(rows, cv2.CV_32F, PREWITT_Y),
        )

    return _select("Prewitt", image, 1, gradients, direction)


def canny(image: np.ndarray, low: int, high: int, sigma: float) -> Result:
    if low >= high:
        raise OperationError("The low threshold must be smaller than the high threshold.")
    gray = to_gray(image)
    if sigma > 0:
        gray = cv2.GaussianBlur(gray, (0, 0), sigma)
    return Result([("Canny edges", cv2.Canny(gray, low, high, L2gradient=True))])


DIRECTION = Choice(
    "direction", "Gradient", "combined",
    (
        ("combined", "Combined"),
        ("x", "X (vertical edges)"),
        ("y", "Y (horizontal edges)"),
        ("all", "All three"),
    ),
)

OPERATIONS = [
    Operation(
        id="sobel",
        group=GROUP,
        name="Sobel",
        summary="Measures brightness change, with extra weight on the center row or column.",
        run=sobel,
        params=(
            DIRECTION,
            Choice(
                "size", "Kernel size", "3", (("3", "3 × 3"), ("5", "5 × 5"), ("7", "7 × 7")),
                help="Larger kernels are less sensitive to noise but give thicker edges.",
            ),
        ),
    ),
    Operation(
        id="prewitt",
        group=GROUP,
        name="Prewitt",
        summary="Measures brightness change with equal weight on every row or column.",
        run=prewitt,
        params=(DIRECTION,),
    ),
    Operation(
        id="canny",
        group=GROUP,
        name="Canny",
        summary="Smooths, finds gradients, thins them, and keeps connected edges only.",
        run=canny,
        params=(
            Slider("low", "Low threshold", 50, 0, 500, 5,
                   help="Weaker edges below this are dropped."),
            Slider("high", "High threshold", 150, 5, 500, 5,
                   help="Edges above this are always kept."),
            Slider("sigma", "Smoothing (sigma)", 1, 0, 5, 0.1,
                   help="Gaussian smoothing before detection. 0 turns it off."),
        ),
    ),
]
