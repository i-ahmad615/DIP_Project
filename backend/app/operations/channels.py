"""Separation of a color image into its red, green, and blue channels."""

import numpy as np

from .base import Choice, Operation, OperationError, Result

CHANNELS = (("Red channel", 2), ("Green channel", 1), ("Blue channel", 0))


def split_channels(image: np.ndarray, display: str) -> Result:
    if image.ndim == 2:
        raise OperationError(
            "This image has only one channel. Choose a color image to extract RGB channels."
        )
    outputs = []
    for label, index in CHANNELS:
        if display == "gray":
            plane = image[:, :, index].copy()
        else:
            plane = np.zeros_like(image)
            plane[:, :, index] = image[:, :, index]
        outputs.append((label, plane))
    return Result(outputs)


OPERATIONS = [
    Operation(
        id="rgb_channels",
        group="Channels",
        name="RGB channels",
        summary="Extracts the red, green, and blue parts as three separate images.",
        run=split_channels,
        view="side",
        params=(
            Choice(
                "display",
                "Show channels in",
                "color",
                (("color", "Color"), ("gray", "Grayscale")),
                help="Grayscale makes it easier to compare how bright each channel is.",
            ),
        ),
    ),
]
