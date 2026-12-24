"""Slow, plain NumPy versions of the filters, written straight from the formulas.

The tests compare the application with these instead of with OpenCV itself.
"""

import numpy as np


def correlate(image: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """Slide the kernel over the image, reflecting the border (as OpenCV does)."""
    pad = kernel.shape[0] // 2
    padded = np.pad(image.astype(np.float64), pad, mode="reflect")
    windows = np.lib.stride_tricks.sliding_window_view(padded, kernel.shape)
    return np.einsum("ijkl,kl->ij", windows, kernel.astype(np.float64))


def equalize(image: np.ndarray) -> np.ndarray:
    counts = np.bincount(image.ravel(), minlength=256)
    cumulative = counts.cumsum()
    first = cumulative[cumulative > 0][0]
    return np.rint((cumulative[image] - first) * 255.0 / (image.size - first))


def otsu(image: np.ndarray) -> int:
    """Threshold with the largest variance between the two classes."""
    share = np.bincount(image.ravel(), minlength=256) / image.size
    levels = np.arange(256)
    best, chosen = -1.0, 0
    for level in range(255):
        dark, bright = share[: level + 1].sum(), share[level + 1 :].sum()
        if dark == 0 or bright == 0:
            continue
        dark_mean = (share * levels)[: level + 1].sum() / dark
        bright_mean = (share * levels)[level + 1 :].sum() / bright
        variance = dark * bright * (dark_mean - bright_mean) ** 2
        if variance > best + 1e-12:
            best, chosen = variance, level
    return chosen


def clip(values: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(values), 0, 255)


def difference(actual: np.ndarray, expected: np.ndarray) -> float:
    """Largest difference in gray levels."""
    return float(np.abs(actual.astype(np.float64) - expected).max())
