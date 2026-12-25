"""Image addition, subtraction, and multiplication."""

import cv2
import numpy as np

from .base import (
    Choice, Operation, Result, Slider, When, by_level, match_channels, match_size,
)

GROUP = "Arithmetic"
WITH_IMAGE = When("operand", ("image",))
WITH_CONSTANT = When("operand", ("constant",))


def _prepare(image: np.ndarray, second: np.ndarray, notes: list[str]):
    return match_channels(image, match_size(image, second, notes))


def add(image, operand, constant, second=None) -> Result:
    notes: list[str] = []
    if operand == "constant":
        result = by_level(image, lambda levels: levels + constant)
    else:
        result = cv2.add(*_prepare(image, second, notes))
    return Result([("Addition", result)], notes)


def subtract(image, operand, constant, second=None) -> Result:
    notes: list[str] = []
    if operand == "constant":
        result = by_level(image, lambda levels: levels - constant)
    else:
        result = cv2.subtract(*_prepare(image, second, notes))
    return Result([("Subtraction", result)], notes)


def multiply(image, operand, factor, second=None) -> Result:
    notes: list[str] = []
    if operand == "constant":
        result = by_level(image, lambda levels: levels * factor)
    else:
        first, other = _prepare(image, second, notes)
        # Dividing by 255 keeps the product of two images inside 0-255.
        result = cv2.multiply(first, other, scale=1 / 255)
    return Result([("Multiplication", result)], notes)


def _operand() -> Choice:
    return Choice(
        "operand", "Second operand", "image",
        (("image", "Another image"), ("constant", "Constant")),
    )


OPERATIONS = [
    Operation(
        id="add",
        group=GROUP,
        name="Addition",
        summary="Adds pixel values. Sums above 255 become white.",
        run=add,
        second_image=WITH_IMAGE,
        params=(
            _operand(),
            Slider("constant", "Constant", 50, 0, 255, when=WITH_CONSTANT,
                   help="Adding a constant brightens the image."),
        ),
    ),
    Operation(
        id="subtract",
        group=GROUP,
        name="Subtraction",
        summary="Subtracts pixel values. Results below 0 become black.",
        run=subtract,
        second_image=WITH_IMAGE,
        params=(
            _operand(),
            Slider("constant", "Constant", 50, 0, 255, when=WITH_CONSTANT,
                   help="Subtracting a constant darkens the image."),
        ),
    ),
    Operation(
        id="multiply",
        group=GROUP,
        name="Multiplication",
        summary="Multiplies pixel values. Useful for masks and for scaling brightness.",
        run=multiply,
        second_image=WITH_IMAGE,
        params=(
            _operand(),
            Slider("factor", "Factor", 1.5, 0, 4, 0.1, when=WITH_CONSTANT,
                   help="Above 1 raises brightness and contrast. Below 1 lowers them."),
        ),
    ),
]
