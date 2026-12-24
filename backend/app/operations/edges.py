"""Sobel, Prewitt, and Canny edge detection."""

import cv2
import numpy as np

from .base import Choice, Operation, OperationError, Result, Slider, to_gray, to_uint8

GROUP = "Edges"

PREWITT_X = np.array([[-1, 0, 1], [-1, 0, 1], [-1, 0, 1]], np.float32)
PREWITT_Y = PREWITT_X.T


def _select(name: str, gx: np.ndarray, gy: np.ndarray, direction: str) -> Result:
    """Gradients have a sign, so edges are shown by absolute value or magnitude."""
    outputs = {
        "combined": (f"{name} combined", lambda: cv2.magnitude(gx, gy)),
        "x": (f"{name} X", lambda: np.abs(gx)),
        "y": (f"{name} Y", lambda: np.abs(gy)),
    }
    chosen = outputs if direction == "all" else [direction]
    return Result([(outputs[key][0], to_uint8(outputs[key][1]())) for key in chosen])


def sobel(image: np.ndarray, direction: str, size: str) -> Result:
    gray, ksize = to_gray(image), int(size)
    # Larger kernels have larger weights. Scale them to match the 3 x 3 kernel.
    derivative, smooth = cv2.getDerivKernels(1, 0, ksize)
    scale = 4.0 / float(derivative[derivative > 0].sum() * smooth.sum())
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=ksize, scale=scale)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=ksize, scale=scale)
    return _select("Sobel", gx, gy, direction)


def prewitt(image: np.ndarray, direction: str) -> Result:
    gray = to_gray(image)
    gx = cv2.filter2D(gray, cv2.CV_32F, PREWITT_X)
    gy = cv2.filter2D(gray, cv2.CV_32F, PREWITT_Y)
    return _select("Prewitt", gx, gy, direction)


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
