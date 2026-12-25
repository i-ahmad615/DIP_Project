"""Shows how a technique calculates single pixels, with the real numbers.

A figure covers a small block of the result. For every pixel in the block it
says which input values were used and works out the result step by step. The
values are read from the actual input and result, and the tests check that the
worked-out numbers agree with them.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

import cv2
import numpy as np

from .operations.arithmetic import _prepare
from .operations.base import Result, to_gray
from .operations.edges import PREWITT_X
from .operations.enhance import _limits, _stretch
from .operations.geometry import INTERPOLATION
from .operations.sharpening import LAPLACIAN_KERNELS

BLOCK = 5
# Larger neighborhoods are cut off in the figure. The calculation uses all of it.
MAX_RADIUS = 15

CHANNELS = {"red": ("Red", 2), "green": ("Green", 1), "blue": ("Blue", 0)}


@dataclass
class Grid:
    """Numbers with the image position of the first one."""

    label: str
    values: list[list[float]]
    left: int = 0
    top: int = 0
    tint: str = "gray"
    # Written next to a kernel, such as 1/25.
    factor: str = ""


@dataclass
class Cell:
    """How one pixel of the block was calculated."""

    lines: list[str]
    # Column, row, width, and height of the values used, within the source grid.
    window: tuple[int, int, int, int]
    # Only for techniques that read a different place or use other weights each time.
    source: Grid | None = None
    weights: Grid | None = None


@dataclass
class Curve:
    """Output level for every input level."""

    values: list[int]
    marks: list[int] = field(default_factory=list)
    histogram: list[int] | None = None


@dataclass
class Figure:
    formula: str
    how: list[str]
    sources: list[Grid]
    output: Grid
    cells: list[Cell]
    join: str = ""
    kernels: list[Grid] = field(default_factory=list)
    curve: Curve | None = None
    # The same calculation is done for red, green, and blue.
    by_channel: bool = False


@dataclass(frozen=True)
class Spot:
    """The images and the block of result pixels to explain."""

    image: np.ndarray
    second: np.ndarray | None
    result: Result
    params: dict[str, Any]
    left: int
    top: int
    columns: int
    rows: int
    channel: str

    @property
    def main(self) -> np.ndarray:
        return self.result.images[0][1]

    @property
    def in_color(self) -> bool:
        return self.image.ndim == 3

    def pixels(self):
        """Position in the image and in the block, row by row."""
        for row in range(self.rows):
            for column in range(self.columns):
                yield self.left + column, self.top + row, column, row

    def plane(self, image: np.ndarray) -> np.ndarray:
        return image if image.ndim == 2 else image[:, :, CHANNELS[self.channel][1]]

    def grid(
        self,
        label: str,
        plane: np.ndarray,
        radius: int = 0,
        border: int = cv2.BORDER_REFLECT_101,
        tint: str = "gray",
    ) -> Grid:
        left, top = self.left - radius, self.top - radius
        size = (self.columns + 2 * radius, self.rows + 2 * radius)
        return Grid(label, _cut(plane, left, top, *size, border), left, top, tint)

    def output(self, label: str = "Result", plane: np.ndarray | None = None) -> Grid:
        return self.grid(label, self.plane(self.main) if plane is None else plane)


def _cut(
    plane: np.ndarray, left: int, top: int, width: int, height: int, border: int
) -> list[list[int]]:
    """Read a part that may reach past the edge, filled the way OpenCV does it."""
    rows = [cv2.borderInterpolate(top + i, plane.shape[0], border) for i in range(height)]
    columns = [cv2.borderInterpolate(left + i, plane.shape[1], border) for i in range(width)]
    return plane[np.ix_(rows, columns)].tolist()


def number(value: float, digits: int = 1) -> str:
    """Written as in a textbook: thousands separated, no needless zeros, real minus."""
    text = f"{value:,.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text.replace("-", "−")


def _signed(value: float) -> str:
    """For use after another value: brackets around negative numbers."""
    return f"({number(value)})" if value < 0 else number(value)


def _store(value: float, stored: int) -> str:
    """How a calculated value ends up as a level from 0 to 255."""
    if value > 255.5:
        return f"{number(value)} is above 255, so it is stored as 255."
    if value < -0.5:
        return f"{number(value)} is below 0, so it is stored as 0."
    difference = abs(value - stored)
    if difference < 0.005:
        return f"The result is {stored}."
    if abs(difference - 0.5) < 0.005:
        return f"This is halfway between two levels. It is stored as {stored}."
    if difference > 0.5:
        # OpenCV calculates some filters with whole numbers to be faster.
        return f"OpenCV rounds along the way, so it is stored as {stored}."
    return f"Rounded, the result is {stored}."


def _tone(level: int) -> str:
    return "white" if level else "black"


# --- Neighborhood filters ------------------------------------------------------


def _neighborhood(
    spot: Spot,
    plane: np.ndarray,
    kernels: list[np.ndarray],
    explain: Callable[..., list[str]],
    border: int = cv2.BORDER_REFLECT_101,
    label: str = "Input",
) -> tuple[Grid, list[Cell]]:
    """Slide kernels over a plane and describe each step."""
    radius = kernels[0].shape[0] // 2
    source = spot.grid(label, plane, radius, border)
    values = np.array(source.values, np.float64)
    size = 2 * radius + 1
    hidden = max(0, radius - MAX_RADIUS)
    shown = size - 2 * hidden
    cells = []
    for x, y, column, row in spot.pixels():
        area = values[row : row + size, column : column + size]
        sums = [float((area * kernel).sum()) for kernel in kernels]
        lines = explain(int(area[radius, radius]), sums, (x, y))
        cells.append(Cell(lines, (column, row, shown, shown)))
    if hidden:
        source.values = [line[hidden:-hidden] for line in source.values[hidden:-hidden]]
        source.left += hidden
        source.top += hidden
    return source, cells


def _kernel_grid(label: str, kernel: np.ndarray, factor: str = "", digits: int = 3) -> Grid:
    hidden = max(0, kernel.shape[0] // 2 - MAX_RADIUS)
    if hidden:
        kernel = kernel[hidden:-hidden, hidden:-hidden]
    return Grid(label, np.round(kernel, digits).tolist(), tint="signed", factor=factor)


def _input_label(spot: Spot) -> str:
    return f"Input, {CHANNELS[spot.channel][0].lower()}" if spot.in_color else "Input"


def _gray_label(spot: Spot) -> str:
    return "Brightness of the input" if spot.in_color else "Input"


def _mean(spot: Spot) -> Figure:
    size = spot.params["size"]
    count = size * size
    kernel = np.ones((size, size))

    def explain(_, sums, at):
        mean = sums[0] / count
        return [
            f"The {count} values add up to {number(sums[0])}.",
            f"{number(sums[0])} ÷ {count} = {number(mean, 2)}",
            _store(mean, spot.plane(spot.main)[at[1], at[0]]),
        ]

    source, cells = _neighborhood(
        spot, spot.plane(spot.image), [kernel], explain, label=_input_label(spot)
    )
    return Figure(
        formula=rf"g(x,y)=\frac{{1}}{{{count}}}\sum_{{i,j}} f(x+i,\;y+j)",
        how=[
            f"Place a {size} × {size} window on the pixel.",
            "Add up all values in the window.",
            f"Divide the sum by {count}. The average replaces the pixel.",
        ],
        sources=[source],
        kernels=[_kernel_grid("Kernel", kernel, f"1/{count}")],
        output=spot.output(),
        cells=cells,
        by_channel=spot.in_color,
    )


def _gaussian(spot: Spot) -> Figure:
    size, sigma = spot.params["size"], spot.params["sigma"]
    line = cv2.getGaussianKernel(size, sigma, cv2.CV_64F)
    kernel = line @ line.T

    def explain(center, sums, at):
        return [
            f"The center value {center} counts most, with weight "
            f"{number(kernel[size // 2, size // 2], 3)}.",
            f"All {size * size} values times their weights add up to {number(sums[0], 2)}.",
            _store(sums[0], spot.plane(spot.main)[at[1], at[0]]),
        ]

    source, cells = _neighborhood(
        spot, spot.plane(spot.image), [kernel], explain, label=_input_label(spot)
    )
    return Figure(
        formula=r"\begin{aligned}g(x,y)&=\sum_{i,j} w(i,j)\,f(x+i,\;y+j)\\"
        r"w(i,j)&\propto e^{-\frac{i^2+j^2}{2\sigma^2}}\end{aligned}",
        how=[
            f"Place a {size} × {size} window on the pixel.",
            "Multiply each value by its weight. Weights shrink with distance from the center.",
            "Add up the products. The weights sum to 1, so brightness is kept.",
        ],
        sources=[source],
        kernels=[_kernel_grid("Weights", kernel)],
        output=spot.output(),
        cells=cells,
        by_channel=spot.in_color,
    )


def _laplacian(spot: Spot) -> Figure:
    strength = spot.params["strength"]
    kernel = LAPLACIAN_KERNELS[spot.params["neighbors"]].astype(np.float64)
    neighbors = int(-kernel[1, 1])

    def explain(center, sums, at):
        value = center - strength * sums[0]
        around = sums[0] + neighbors * center
        return [
            f"Response: {number(around)} − {neighbors} × {center} = {number(sums[0])}",
            f"Sharpened: {center} − {number(strength)} × {_signed(sums[0])} = {number(value)}",
            _store(value, spot.plane(spot.main)[at[1], at[0]]),
        ]

    source, cells = _neighborhood(
        spot, spot.plane(spot.image), [kernel], explain, label=_input_label(spot)
    )
    return Figure(
        formula=rf"g=f-{number(strength)}\,\nabla^2 f",
        how=[
            f"Add up the {neighbors} neighbors and subtract {neighbors} times the pixel. "
            "On even areas this response is 0.",
            "At an edge the response is large, and its sign tells which side is brighter.",
            "Subtract the response from the pixel, which makes the edge steeper.",
        ],
        sources=[source],
        kernels=[_kernel_grid("Laplacian kernel", kernel)],
        output=spot.output("Sharpened"),
        cells=cells,
        by_channel=spot.in_color,
    )


def _high_pass(spot: Spot) -> Figure:
    size, strength = spot.params["size"], spot.params["strength"]
    count = size * size
    kernel = np.full((size, size), -1.0)
    kernel[size // 2, size // 2] += count

    def explain(center, sums, at):
        response = sums[0] / count
        value = center + strength * response
        return [
            f"Detail: {center} − average {number(center - response, 2)} = {number(response, 2)}",
            f"Sharpened: {center} + {number(strength)} × "
            f"{f'({number(response, 2)})' if response < 0 else number(response, 2)}"
            f" = {number(value, 2)}",
            _store(value, spot.plane(spot.main)[at[1], at[0]]),
        ]

    source, cells = _neighborhood(
        spot, spot.plane(spot.image), [kernel], explain, label=_input_label(spot)
    )
    return Figure(
        formula=rf"g=f+{number(strength)}\,(f-\bar f_{{{size}\times{size}}})",
        how=[
            f"Average the {size} × {size} window around the pixel.",
            "Subtract the average from the pixel. What is left is the fine detail.",
            "Add the detail back to the pixel, multiplied by the strength.",
        ],
        sources=[source],
        kernels=[_kernel_grid("High-pass kernel", kernel, f"1/{count}")],
        output=spot.output("Sharpened"),
        cells=cells,
        by_channel=spot.in_color,
    )


def _gradient(spot: Spot, name: str, kernel_x: np.ndarray, divisor: int) -> Figure:
    direction = spot.params["direction"]
    kernels = {"x": [kernel_x], "y": [kernel_x.T]}.get(direction, [kernel_x, kernel_x.T])
    names = {"x": ["Gx"], "y": ["Gy"]}.get(direction, ["Gx", "Gy"])

    def explain(_, sums, at):
        stored = spot.main[at[1], at[0]]
        parts = [value / divisor for value in sums]
        lines = [f"{name} = {number(value)}" for name, value in zip(names, parts)]
        if len(parts) == 2:
            strength = math.hypot(*parts)
            lines = [", ".join(lines)]
            lines.append(
                f"Strength: √({_signed(parts[0])}² + {_signed(parts[1])}²) = {number(strength)}"
            )
        else:
            strength = abs(parts[0])
            lines.append(f"Without its sign: |{number(parts[0])}| = {number(strength)}")
        return [*lines, _store(strength, stored)]

    source, cells = _neighborhood(
        spot, to_gray(spot.image), kernels, explain, label=_gray_label(spot)
    )
    labels = {"Gx": "Left to right (Gx)", "Gy": "Top to bottom (Gy)"}
    size = kernel_x.shape[0]
    formula = r"G=\sqrt{G_x^2+G_y^2}" if len(names) == 2 else rf"G=|{names[0][0]}_{names[0][1]}|"
    return Figure(
        formula=formula,
        how=[
            f"{name} compares the brightness on opposite sides of the pixel in a "
            f"{size} × {size} window.",
            "Gx is large where brightness changes from left to right, Gy where it changes "
            "from top to bottom.",
            "The strength combines both, so edges in every direction light up."
            if len(names) == 2
            else "The sign only tells the direction of the change, so it is dropped.",
        ],
        sources=[source],
        kernels=[
            _kernel_grid(labels[key], kernel, f"1/{divisor}" if divisor > 1 else "")
            for key, kernel in zip(names, kernels)
        ],
        output=spot.output("Edge strength"),
        cells=cells,
    )


def _sobel_kernel(size: int) -> tuple[np.ndarray, int]:
    """Whole-number weights, and the divisor that matches them to the 3 × 3 kernel."""
    derivative, smooth = cv2.getDerivKernels(1, 0, size)
    divisor = round(float(derivative[derivative > 0].sum() * smooth.sum()) / 4)
    return (smooth @ derivative.T).astype(np.float64), divisor


def _sobel(spot: Spot) -> Figure:
    return _gradient(spot, "Sobel", *_sobel_kernel(int(spot.params["size"])))


def _prewitt(spot: Spot) -> Figure:
    return _gradient(spot, "Prewitt", PREWITT_X.astype(np.float64), 1)


def _canny(spot: Spot) -> Figure:
    low, high, sigma = (spot.params[key] for key in ("low", "high", "sigma"))
    gray = to_gray(spot.image)
    if sigma > 0:
        gray = cv2.GaussianBlur(gray, (0, 0), sigma)
    kernel_x, _ = _sobel_kernel(3)

    # Gradients of the block and one pixel around it. Outside the image they are 0.
    around = _cut(
        gray, spot.left - 2, spot.top - 2, spot.columns + 4, spot.rows + 4,
        cv2.BORDER_REPLICATE,
    )  # fmt: skip
    patch = np.array(around, np.float64)
    gx = cv2.filter2D(patch, cv2.CV_64F, kernel_x)[1:-1, 1:-1]
    gy = cv2.filter2D(patch, cv2.CV_64F, kernel_x.T)[1:-1, 1:-1]
    strength = np.hypot(gx, gy)
    height, width = gray.shape
    for row in range(strength.shape[0]):
        for column in range(strength.shape[1]):
            x, y = spot.left - 1 + column, spot.top - 1 + row
            if not (0 <= x < width and 0 <= y < height):
                strength[row, column] = 0

    def explain(_, sums, at):
        column, row = at[0] - spot.left + 1, at[1] - spot.top + 1
        value = strength[row, column]
        first = (
            f"Gx = {number(sums[0])}, Gy = {number(sums[1])}, "
            f"so the strength is {number(value)}."
        )
        if value <= low:
            return [first, f"That is not above the low threshold {low}. No edge."]

        step, across = _across(sums[0], sums[1])
        before = strength[row - step[1], column - step[0]]
        after = strength[row + step[1], column + step[0]]
        diagonal = step[0] != 0 and step[1] != 0
        strongest = value > before and (value > after if diagonal else value >= after)
        neighbors = f"{across} neighbors: {number(before)} and {number(after)}."
        if not strongest:
            return [first, neighbors, "This pixel is not the strongest of the three. No edge."]
        lines = [first, f"{neighbors} This pixel is the strongest."]
        if value > high:
            return [*lines, f"It is above the high threshold {high}, so it is an edge."]
        kept = spot.main[at[1], at[0]] > 0
        return [
            *lines,
            f"It is between {low} and {high}, so it counts only if it connects to a strong "
            f"edge. It {'does' if kept else 'does not'}.",
        ]

    source, cells = _neighborhood(
        spot, gray, [kernel_x, kernel_x.T], explain, cv2.BORDER_REPLICATE,
        label="Brightness after smoothing" if sigma > 0 else _gray_label(spot),
    )  # fmt: skip
    return Figure(
        formula=r"\begin{aligned}G&=\sqrt{G_x^2+G_y^2}\\"
        r"\theta&=\operatorname{atan2}(G_y,\,G_x)\end{aligned}",
        how=[
            f"Smooth the image with a Gaussian (sigma {number(sigma)}), so that noise "
            "does not look like edges."
            if sigma > 0
            else "Smoothing is turned off, so noise can show up as edges.",
            "Measure edge strength and direction with the two Sobel kernels.",
            "Keep a pixel only if it is stronger than its neighbors across the edge. "
            "This makes edges one pixel thin.",
            f"Above {high} it is an edge, up to {low} it is not. In between it must connect "
            "to a strong edge.",
        ],
        sources=[source],
        kernels=[
            _kernel_grid("Left to right (Gx)", kernel_x),
            _kernel_grid("Top to bottom (Gy)", kernel_x.T),
        ],
        output=spot.output("Edges"),
        cells=cells,
    )


def _across(gx: float, gy: float) -> tuple[tuple[int, int], str]:
    """The neighbor in the direction of the gradient, as Canny rounds it."""
    steep = abs(gy)
    if steep < abs(gx) * math.tan(math.pi / 8):
        return (1, 0), "Left and right"
    if steep > abs(gx) * math.tan(3 * math.pi / 8):
        return (0, 1), "Upper and lower"
    return ((1, 1) if gx * gy >= 0 else (-1, 1)), "Diagonal"


# --- Techniques that look at one level at a time ---------------------------------


def _levels(
    spot: Spot,
    plane: np.ndarray,
    curve: Curve,
    explain: Callable[[int, int], list[str]],
    *,
    formula: str,
    how: list[str],
    label: str,
    output: Grid,
    by_channel: bool = False,
) -> Figure:
    cells = [
        Cell(
            explain(int(plane[y, x]), int(output.values[row][column])),
            (column, row, 1, 1),
        )
        for x, y, column, row in spot.pixels()
    ]
    return Figure(
        formula=formula,
        how=how,
        sources=[spot.grid(label, plane)],
        curve=curve,
        output=output,
        cells=cells,
        by_channel=by_channel,
    )


def _split_at(spot: Spot, level: int, bright: bool, how: list[str]) -> Figure:
    """Black and white on two sides of a level."""
    levels = np.arange(256)
    values = np.where((levels > level) == bright, 255, 0)

    def explain(value, stored):
        relation = "is above" if value > level else "is not above"
        return [f"{value} {relation} {level}.", f"The pixel becomes {stored}, {_tone(stored)}."]

    above, below = (255, 0) if bright else (0, 255)
    return _levels(
        spot,
        to_gray(spot.image),
        Curve(values.tolist(), [level]),
        explain,
        formula=rf"g=\begin{{cases}}{above} & f>{level}\\ {below} & f\le {level}\end{{cases}}",
        how=how,
        label=_gray_label(spot),
        output=spot.output(),
    )


def _binary(spot: Spot) -> Figure:
    level = spot.params["threshold"]
    how = [
        "Work out the brightness of the pixel, if the image is in color.",
        f"Compare it with the threshold {level}.",
        "Pixels on one side become white, all others black.",
    ]
    return _split_at(spot, level, not spot.params["invert"], how)


def _contrast(spot: Spot) -> Figure:
    clip, separate = spot.params["clip"], spot.params["color"] == "separate"
    by_channel = spot.in_color
    plane = spot.plane(spot.image)
    low, high = _limits(plane if separate else spot.image, clip)
    if high <= low:
        curve = Curve(list(range(256)))
    else:
        levels = np.arange(256, dtype=np.uint8)
        curve = Curve(_stretch(levels, low, high).tolist(), [low, high])

    def explain(value, stored):
        if high <= low:
            return ["The image has a single level, so nothing changes."]
        if value <= low:
            return [f"{value} is not above the darkest level {low}, so it becomes 0."]
        if value >= high:
            return [f"{value} is not below the brightest level {high}, so it becomes 255."]
        exact = (value - low) * 255 / (high - low)
        return [
            f"({value} − {low}) × 255 ÷ ({high} − {low}) = {number(exact, 2)}",
            _store(exact, stored),
        ]

    ignored = f", ignoring {number(clip)}% at each end" if clip else ""
    return _levels(
        spot,
        plane,
        curve,
        explain,
        formula=r"g=\frac{f-f_{\min}}{f_{\max}-f_{\min}}\times 255",
        how=[
            f"Find the darkest and brightest level{ignored}. Here they are {low} and {high}.",
            f"Move {low} to 0 and {high} to 255.",
            "Spread the levels in between evenly, so that differences become easier to see.",
        ],
        label=_input_label(spot),
        output=spot.output(),
        by_channel=by_channel,
    )


def _equalize(spot: Spot) -> Figure:
    brightness = spot.in_color and spot.params["color"] == "brightness"
    if brightness:
        plane = cv2.cvtColor(spot.image, cv2.COLOR_BGR2YCrCb)[:, :, 0]
    else:
        plane = spot.plane(spot.image)
    counts = np.bincount(plane.ravel(), minlength=256)
    total = np.cumsum(counts)
    first = int(total[np.nonzero(counts)[0][0]])
    size = plane.size
    flat = first == size
    equalized = cv2.equalizeHist(plane)
    levels = np.arange(256)
    values = levels if flat else np.clip(
        np.rint((total - first) * 255 / (size - first)), 0, 255
    ).astype(int)  # fmt: skip

    def explain(value, stored):
        if flat:
            return ["The image has a single level, so nothing changes."]
        share = (total[value] - first) * 255 / (size - first)
        return [
            f"{total[value]:,} of {size:,} pixels have level {value} or less.",
            f"({total[value]:,} − {first:,}) ÷ ({size:,} − {first:,}) × 255 = {number(share, 2)}",
            _store(share, stored),
        ]

    how = [
        "Count how many pixels have each level. This is the histogram.",
        "For every level, add up the counts from the darkest level to this one.",
        "Scale the sum to 0–255. Levels that many pixels share are pulled apart.",
    ]
    if brightness:
        how.append("Only the brightness (Y) changes. The color parts Cr and Cb stay as they are.")
    return _levels(
        spot,
        plane,
        Curve(np.asarray(values).tolist(), histogram=counts.tolist()),
        explain,
        formula=r"g=\frac{\mathrm{cdf}(f)-\mathrm{cdf}_{\min}}{N-\mathrm{cdf}_{\min}}\times 255",
        how=how,
        label="Brightness (Y) of the input" if brightness else _input_label(spot),
        output=spot.output("Equalized brightness" if brightness else "Result", equalized),
        by_channel=spot.in_color and not brightness,
    )


def _threshold(spot: Spot) -> Figure:
    method = spot.params["method"]
    bright = spot.params["foreground"] == "bright"
    gray = to_gray(spot.image)
    if method in ("manual", "otsu"):
        level = spot.params["threshold"]
        first = f"The threshold is {level}, as set."
        if method == "otsu":
            level = int(cv2.threshold(gray, 0, 255, cv2.THRESH_OTSU)[0])
            first = (
                "Otsu tries every threshold and keeps the one that separates dark and bright "
                f"pixels best. Here it is {level}."
            )
        side = "above" if bright else "up to"
        how = [
            first,
            f"Pixels {side} the threshold belong to the foreground and turn white in the mask.",
            "The mask then cuts the image into foreground and background.",
        ]
        return _split_at(spot, level, bright, how)

    size, offset = spot.params["block"], spot.params["offset"]
    if method == "adaptive_mean":
        kernel, divisor = np.ones((size, size)), size * size
        grid = _kernel_grid("Weights", kernel, f"1/{divisor}")
    else:
        line = cv2.getGaussianKernel(size, 0, cv2.CV_64F)
        kernel, divisor = line @ line.T, 1
        grid = _kernel_grid("Weights", kernel, digits=4)

    def explain(center, sums, at):
        mean = round(sums[0] / divisor)
        above = center > mean - offset
        stored = spot.main[at[1], at[0]]
        return [
            f"The average of the {size} × {size} area is {mean}.",
            f"Threshold here: {mean} − {_signed(offset)} = {number(mean - offset)}",
            f"{center} is {'above' if above else 'not above'} it, "
            f"so the mask is {stored}, {_tone(stored)}.",
        ]

    source, cells = _neighborhood(
        spot, gray, [kernel], explain, cv2.BORDER_REPLICATE, _gray_label(spot)
    )
    return Figure(
        formula=rf"T(x,y)=\bar f_{{{size}\times{size}}}(x,y){'-' if offset >= 0 else '+'}{number(abs(offset))}",
        how=[
            f"Average the {size} × {size} area around the pixel"
            f"{'' if method == 'adaptive_mean' else ', with more weight near the center'}.",
            "Subtract the offset. This gives a threshold for this place only.",
            "Compare the pixel with it. Shadows do not matter, because the threshold "
            "gets darker with them.",
        ],
        sources=[source],
        kernels=[grid],
        output=spot.output("Mask"),
        cells=cells,
    )


# --- Colors ----------------------------------------------------------------------


def _color_grids(spot: Spot) -> list[Grid]:
    return [
        spot.grid(name, spot.image[:, :, index], tint=key)
        for key, (name, index) in CHANNELS.items()
    ]


def _color_cells(spot: Spot, explain: Callable[..., list[str]]) -> list[Cell]:
    cells = []
    for x, y, column, row in spot.pixels():
        blue, green, red = (int(value) for value in spot.image[y, x])
        cells.append(Cell(explain(red, green, blue, x, y), (column, row, 1, 1)))
    return cells


def _grayscale(spot: Spot) -> Figure:
    if not spot.in_color:
        same = ["This image is already grayscale, so nothing changes."]
        cells = [Cell(same, (column, row, 1, 1)) for _, _, column, row in spot.pixels()]
        return Figure("g=f", same, [spot.grid("Input", spot.image)], spot.output(), cells)

    weighted = spot.params["method"] == "weighted"

    def explain(red, green, blue, x, y):
        if weighted:
            value = 0.299 * red + 0.587 * green + 0.114 * blue
            sums = f"0.299 × {red} + 0.587 × {green} + 0.114 × {blue}"
        else:
            value = (red + green + blue) / 3
            sums = f"({red} + {green} + {blue}) ÷ 3"
        return [f"{sums} = {number(value, 2)}", _store(value, spot.main[y, x])]

    return Figure(
        formula="g=0.299\\,R+0.587\\,G+0.114\\,B" if weighted else r"g=\frac{R+G+B}{3}",
        how=[
            "Every pixel of a color image has three values: red, green, and blue.",
            "Multiply each by its weight. Green counts most, because the eye is most "
            "sensitive to it."
            if weighted
            else "Add them up and divide by 3. All colors count the same.",
            "The sum is the brightness, one value instead of three.",
        ],
        sources=_color_grids(spot),
        join="+",
        output=spot.output(),
        cells=_color_cells(spot, explain),
    )


def _rgb_channels(spot: Spot) -> Figure:
    name, index = CHANNELS[spot.channel]
    as_color = spot.params["display"] == "color"

    def explain(red, green, blue, x, y):
        kept = {"red": red, "green": green, "blue": blue}
        value = kept.pop(spot.channel)
        if not as_color:
            return [f"{name} is {value}, which is shown as gray level {value}."]
        others = " and ".join(f"{key} ({other})" for key, other in kept.items())
        return [f"{name} stays {value}.", f"The other two, {others}, become 0."]

    letter = name[0]
    return Figure(
        formula={
            "R": r"(R,G,B)\to(R,0,0)",
            "G": r"(R,G,B)\to(0,G,0)",
            "B": r"(R,G,B)\to(0,0,B)",
        }[letter]
        if as_color
        else f"g={letter}",
        how=[
            "Every pixel of a color image has three values: red, green, and blue.",
            f"The {name.lower()} channel keeps only the {name.lower()} value of every pixel.",
            "Bright places in a channel contain a lot of that color.",
        ],
        sources=_color_grids(spot),
        output=replace(
            spot.grid(f"{name} channel", spot.image[:, :, index]),
            tint=spot.channel if as_color else "gray",
        ),
        cells=_color_cells(spot, explain),
        by_channel=True,
    )


# --- Two images, constants, and logic ---------------------------------------------


def _two_planes(
    spot: Spot,
    first: np.ndarray,
    second: np.ndarray,
    explain: Callable[[int, int, int], list[str]],
    labels: tuple[str, str],
    **figure: Any,
) -> Figure:
    output = spot.output()
    cells = [
        Cell(
            explain(int(first[y, x]), int(second[y, x]), int(output.values[row][column])),
            (column, row, 1, 1),
        )
        for x, y, column, row in spot.pixels()
    ]
    sources = [spot.grid(labels[0], first), spot.grid(labels[1], second)]
    return Figure(sources=sources, output=output, cells=cells, **figure)


def _arithmetic(
    spot: Spot,
    sign: str,
    symbol: str,
    calculate: Callable[[float, float], float],
    how: list[str],
) -> Figure:
    if spot.params["operand"] == "constant":
        constant = spot.params["factor" if symbol == "×" else "constant"]
        levels = calculate(np.arange(256, dtype=np.float64), constant)

        def explain_level(value, stored):
            exact = calculate(value, constant)
            return [
                f"{value} {symbol} {number(constant)} = {number(exact)}",
                _store(exact, stored),
            ]

        return _levels(
            spot,
            spot.plane(spot.image),
            Curve(np.clip(np.rint(levels), 0, 255).astype(int).tolist()),
            explain_level,
            formula=rf"g=f{sign}{number(constant)}",
            how=how,
            label=_input_label(spot),
            output=spot.output(),
            by_channel=spot.in_color,
        )

    first, second = _prepare(spot.image, spot.second, [])
    divide = " ÷ 255" if symbol == "×" else ""

    def explain(a, b, stored):
        exact = calculate(a, b) / (255 if divide else 1)
        return [f"{a} {symbol} {b}{divide} = {number(exact, 2)}", _store(exact, stored)]

    color = f", {CHANNELS[spot.channel][0].lower()}" if first.ndim == 3 else ""
    return _two_planes(
        spot, spot.plane(first), spot.plane(second), explain,
        (f"First image{color}", f"Second image{color}"),
        formula=rf"g=\frac{{f_1{sign}f_2}}{{255}}" if divide else rf"g=f_1{sign}f_2",
        how=how, join=symbol, by_channel=first.ndim == 3,
    )  # fmt: skip


def _add(spot: Spot) -> Figure:
    return _arithmetic(spot, "+", "+", lambda a, b: a + b, [
        "Take the values at the same position and add them.",
        "The image gets brighter.",
        "255 is the brightest level, so larger sums are stored as 255. Detail is lost there.",
    ])  # fmt: skip


def _subtract(spot: Spot) -> Figure:
    return _arithmetic(spot, "-", "−", lambda a, b: a - b, [
        "Take the values at the same position and subtract the second from the first.",
        "Where both are alike, the result is dark. Differences stay visible.",
        "0 is the darkest level, so negative results are stored as 0.",
    ])  # fmt: skip


def _multiply(spot: Spot) -> Figure:
    constant = spot.params["operand"] == "constant"
    return _arithmetic(spot, r"\times ", "×", lambda a, b: a * b, [
        "Multiply every value by the factor."
        if constant
        else "Multiply the values at the same position.",
        "Bright pixels change more than dark ones, so contrast changes too."
        if constant
        else "Divide by 255, so that white (255) leaves the other image as it is and "
        "black (0) erases it.",
        "Values above 255 are stored as 255."
        if constant
        else "This is how a black and white mask cuts out part of an image.",
    ])  # fmt: skip


def _logic(spot: Spot, name: str, symbol: str, rule: str) -> Figure:
    (_, a), (_, b) = spot.result.images[1:3]

    def explain(first, second, stored):
        return [
            f"{_tone(first).capitalize()} {name} {_tone(second)} gives {_tone(stored)}.",
            f"As bits: {first // 255} {name} {second // 255} = {stored // 255}",
        ]

    return _two_planes(
        spot, a, b, explain, ("First image, binary", "Second image, binary"),
        formula=rf"g=f_1 {symbol} f_2",
        how=[
            "Turn both images into black (0) and white (1).",
            "Compare the pixels at the same position.",
            rule,
        ],
        join=name,
    )  # fmt: skip


def _and(spot: Spot) -> Figure:
    return _logic(spot, "AND", r"\wedge", "The result is white only if both pixels are white.")


def _or(spot: Spot) -> Figure:
    return _logic(spot, "OR", r"\vee", "The result is white if at least one pixel is white.")


def _not(spot: Spot) -> Figure:
    plane = spot.result.images[1][1]

    def explain(value, stored):
        return [f"NOT {_tone(value)} gives {_tone(stored)}: 255 − {value} = {stored}"]

    levels = [255 - level for level in range(256)]
    return _levels(
        spot, plane, Curve(levels), explain,
        formula=r"g=\neg f=255-f",
        how=["Turn the image into black and white.", "Swap the two."],
        label="Input, binary", output=spot.output(),
    )  # fmt: skip


# --- Geometry ----------------------------------------------------------------------


def _mirror(spot: Spot) -> Figure:
    height, width = spot.image.shape[:2]
    across = spot.params["direction"] != "vertical"
    left = width - spot.left - spot.columns if across else spot.left
    top = spot.top if across else height - spot.top - spot.rows
    source = replace(spot, left=left, top=top)
    size = width if across else height
    cells = []
    for x, y, column, row in spot.pixels():
        old = size - 1 - (x if across else y)
        origin = (old, y) if across else (x, old)
        window = (
            (spot.columns - 1 - column, row, 1, 1)
            if across
            else (column, spot.rows - 1 - row, 1, 1)
        )
        lines = [
            f"{size} − 1 − {x if across else y} = {old}",
            f"Pixel ({x}, {y}) is copied from ({origin[0]}, {origin[1]}).",
        ]
        cells.append(Cell(lines, window))
    return Figure(
        formula=r"g(x,y)=f(W-1-x,\;y)" if across else r"g(x,y)=f(x,\;H-1-y)",
        how=[
            "Pixels keep their values. Only their position changes.",
            f"The {'width' if across else 'height'} is {size}, so positions run from 0 to "
            f"{size - 1}.",
            f"Each pixel is read from the same {'row' if across else 'column'}, counted "
            "from the other end.",
        ],
        sources=[source.grid(_input_label(spot), spot.plane(spot.image))],
        output=spot.output(),
        cells=cells,
        by_channel=spot.in_color,
    )


def _cubic(distance: float) -> float:
    """Weight of a pixel at this distance, with the constant that OpenCV uses."""
    a, d = -0.75, abs(distance)
    if d <= 1:
        return ((a + 2) * d - (a + 3)) * d * d + 1
    return (((d - 5) * d + 8) * d - 4) * a if d < 2 else 0.0


def _axis(position: int, old: int, new: int, method: str) -> tuple[int, list[float], float]:
    """First input pixel, the weights from there on, and the exact place."""
    if method == "nearest":
        first = min(int(position * old / new), old - 1)
        return first, [1.0], position * old / new
    exact = (position + 0.5) * old / new - 0.5
    base = math.floor(exact)
    part = exact - base
    if method == "bilinear":
        return base, [1 - part, part], exact
    return base - 1, [_cubic(part + 1), _cubic(part), _cubic(1 - part), _cubic(2 - part)], exact


def _resize(spot: Spot) -> Figure:
    method = spot.params["method"]
    if method == "all":
        method = next(iter(INTERPOLATION))
    plane = spot.plane(spot.image)
    old_height, old_width = plane.shape
    height, width = spot.main.shape[:2]
    shown = spot.plane(spot.main)
    cells = []
    for x, y, _, _ in spot.pixels():
        left, across, exact_x = _axis(x, old_width, width, method)
        top, down, exact_y = _axis(y, old_height, height, method)
        weights = np.outer(down, across)
        count = len(across)
        margin = (4 - count) // 2
        source = Grid(
            _input_label(spot),
            _cut(plane, left - margin, top - margin, 4, 4, cv2.BORDER_REPLICATE),
            left - margin,
            top - margin,
        )
        used = np.array(source.values)[margin : margin + count, margin : margin + count]
        value = float((used * weights).sum())
        place = f"({number(exact_x, 2)}, {number(exact_y, 2)})"
        if method == "nearest":
            lines = [
                f"Pixel ({x}, {y}) falls on {place} in the input.",
                f"It takes the value of pixel ({left}, {top}): {int(used[0, 0])}",
            ]
        else:
            lines = [
                f"Pixel ({x}, {y}) falls on {place} in the input, between pixels.",
                f"The {count * count} nearest values times their weights add up to "
                f"{number(value, 2)}.",
                _store(value, shown[y, x]),
            ]
        cells.append(
            Cell(
                lines,
                (margin, margin, count, count),
                source,
                None if method == "nearest" else _kernel_grid("Weights for this pixel", weights),
            )
        )
    label = INTERPOLATION[method][0]
    fill = {
        "nearest": "Copy the nearest pixel. This is fast but leaves visible steps.",
        "bilinear": "Mix the 4 nearest pixels. The closer one is, the more it counts.",
        "bicubic": "Mix the 16 nearest pixels. Some weights are negative, which keeps "
        "edges sharper.",
    }[method]
    return Figure(
        formula={
            "nearest": r"g(x,y)=f\big(\lfloor s_x x\rfloor,\;\lfloor s_y y\rfloor\big)",
            "bilinear": r"g=\sum_{i=0}^{1}\sum_{j=0}^{1} w_i\,w_j\,f_{ij}",
            "bicubic": r"g=\sum_{i=0}^{3}\sum_{j=0}^{3} w_i\,w_j\,f_{ij}",
        }[method],
        how=[
            f"The image goes from {old_width} × {old_height} to {width} × {height} pixels.",
            "For every new pixel, work out where it falls in the input.",
            fill,
        ],
        sources=[cells[0].source],
        kernels=[cells[0].weights] if cells[0].weights else [],
        output=spot.output(label),
        cells=cells,
        by_channel=spot.in_color,
    )


FIGURES: dict[str, Callable[[Spot], Figure]] = {
    "grayscale": _grayscale,
    "binary": _binary,
    "rgb_channels": _rgb_channels,
    "mirror": _mirror,
    "resize": _resize,
    "contrast_stretching": _contrast,
    "histogram_equalization": _equalize,
    "mean_filter": _mean,
    "gaussian_filter": _gaussian,
    "laplacian": _laplacian,
    "high_pass": _high_pass,
    "sobel": _sobel,
    "prewitt": _prewitt,
    "canny": _canny,
    "threshold": _threshold,
    "add": _add,
    "subtract": _subtract,
    "multiply": _multiply,
    "and": _and,
    "or": _or,
    "not": _not,
}


# --- Choosing the place ---------------------------------------------------------------


def lively_place(image: np.ndarray) -> tuple[int, int]:
    """A place with a clear edge near the middle, so the first numbers are not all alike."""
    gray = to_gray(image)
    height, width = gray.shape
    scale = max(1.0, max(height, width) / 512)
    size = (max(1, round(width / scale)), max(1, round(height / scale)))
    small = cv2.resize(gray, size, interpolation=cv2.INTER_AREA)
    change = cv2.magnitude(
        cv2.Sobel(small, cv2.CV_32F, 1, 0), cv2.Sobel(small, cv2.CV_32F, 0, 1)
    )
    top, left = size[1] // 4, size[0] // 4
    middle = change[top : size[1] - top, left : size[0] - left]
    row, column = np.unravel_index(int(np.argmax(middle)), middle.shape)
    x, y = int((left + column + 0.5) * scale), int((top + row + 0.5) * scale)
    return min(x, width - 1), min(y, height - 1)


def _place_in_result(
    operation: str, params: dict, x: int, y: int, old: tuple[int, int], new: tuple[int, int]
) -> tuple[int, int]:
    """Where a pixel of the input ends up. Works the same way backwards."""
    (old_height, old_width), (height, width) = old, new
    if operation == "mirror":
        across = params["direction"] != "vertical"
        return (width - 1 - x, y) if across else (x, height - 1 - y)
    x = int((x + 0.5) * width / old_width)
    y = int((y + 0.5) * height / old_height)
    return min(x, width - 1), min(y, height - 1)


def explain(
    operation: str,
    params: dict[str, Any],
    image: np.ndarray,
    second: np.ndarray | None,
    result: Result,
    *,
    x: int | None = None,
    y: int | None = None,
    on_result: bool = False,
    channel: str = "red",
) -> dict:
    """Describe a block of result pixels around a place in the input or the result."""
    old, new = image.shape[:2], result.images[0][1].shape[:2]
    if x is None or y is None:
        x, y = lively_place(image)
        on_result = False
    shape = new if on_result else old
    x, y = min(max(x, 0), shape[1] - 1), min(max(y, 0), shape[0] - 1)
    if not on_result:
        x, y = _place_in_result(operation, params, x, y, old, new)

    columns, rows = min(BLOCK, new[1]), min(BLOCK, new[0])
    left = min(max(x - columns // 2, 0), new[1] - columns)
    top = min(max(y - rows // 2, 0), new[0] - rows)
    if operation == "rgb_channels":
        order = list(CHANNELS)
        result = Result([result.images[order.index(channel)]], result.notes)
    spot = Spot(image, second, result, params, left, top, columns, rows, channel)
    figure = FIGURES[operation](spot)
    return {
        **_as_dict(figure),
        "active": (y - top) * columns + (x - left),
        "place": _place_in_result(operation, params, x, y, new, old),
        "input_size": [old[1], old[0]],
        "result_size": [new[1], new[0]],
        "notes": result.notes,
    }


def _as_dict(value: Any) -> Any:
    if hasattr(value, "__dataclass_fields__"):
        return {key: _as_dict(getattr(value, key)) for key in value.__dataclass_fields__}
    if isinstance(value, (list, tuple)):
        return [_as_dict(item) for item in value]
    return value.item() if isinstance(value, np.generic) else value
