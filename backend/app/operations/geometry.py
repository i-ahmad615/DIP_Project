"""Mirror images and resizing."""

import cv2
import numpy as np

from ..imaging import MAX_PIXELS
from .base import Choice, Number, Operation, OperationError, Result, Slider, Switch, When

GROUP = "Geometry"

INTERPOLATION = {
    "nearest": ("Nearest neighbor", cv2.INTER_NEAREST),
    "bilinear": ("Bilinear", cv2.INTER_LINEAR),
    "bicubic": ("Bicubic", cv2.INTER_CUBIC),
}


def mirror(image: np.ndarray, direction: str) -> Result:
    outputs = []
    if direction in ("horizontal", "both"):
        outputs.append(("Horizontal mirror", cv2.flip(image, 1)))
    if direction in ("vertical", "both"):
        outputs.append(("Vertical mirror", cv2.flip(image, 0)))
    return Result(outputs)


def resize(
    image: np.ndarray,
    method: str,
    size_by: str,
    scale: int,
    width: int,
    height: int,
    keep_ratio: bool,
) -> Result:
    old_height, old_width = image.shape[:2]
    if size_by == "scale":
        width = max(1, round(old_width * scale / 100))
        height = max(1, round(old_height * scale / 100))
    elif keep_ratio:
        height = max(1, round(old_height * width / old_width))
    if width * height > MAX_PIXELS:
        raise OperationError(
            f"The result would be {width} × {height}, which is more than "
            f"{MAX_PIXELS // 1_000_000} megapixels. Choose a smaller size."
        )

    chosen = INTERPOLATION if method == "all" else [method]
    outputs = []
    for key in chosen:
        label, flag = INTERPOLATION[key]
        outputs.append((label, cv2.resize(image, (width, height), interpolation=flag)))
    note = f"Resized from {old_width} × {old_height} to {width} × {height}."
    return Result(outputs, [note])


OPERATIONS = [
    Operation(
        id="mirror",
        group=GROUP,
        name="Mirror",
        summary="Flips the image left to right, top to bottom, or both ways.",
        run=mirror,
        view="side",
        params=(
            Choice(
                "direction",
                "Direction",
                "horizontal",
                (
                    ("horizontal", "Horizontal"),
                    ("vertical", "Vertical"),
                    ("both", "Both"),
                ),
                help="Both gives two separate results.",
            ),
        ),
    ),
    Operation(
        id="resize",
        group=GROUP,
        name="Resize",
        summary="Changes the pixel dimensions. Interpolation decides how new pixels are filled.",
        run=resize,
        can_enlarge=True,
        view="side",
        params=(
            Choice(
                "method",
                "Interpolation",
                "bilinear",
                (
                    ("nearest", "Nearest neighbor"),
                    ("bilinear", "Bilinear"),
                    ("bicubic", "Bicubic"),
                    ("all", "Compare all three"),
                ),
                help="Zoom in on the result to see the difference.",
            ),
            Choice(
                "size_by", "Set size by", "scale",
                (("scale", "Percent"), ("pixels", "Pixels")),
            ),
            Slider(
                "scale", "Scale", 200, 5, 400, 5, unit="%",
                when=When("size_by", ("scale",)),
            ),
            Number(
                "width", "Width", 800, 1, 10000, unit="px",
                when=When("size_by", ("pixels",)),
            ),
            Switch(
                "keep_ratio", "Keep proportions", True,
                help="Works out the height from the width.",
                when=When("size_by", ("pixels",)),
            ),
            Number(
                "height", "Height", 600, 1, 10000, unit="px",
                when=(When("size_by", ("pixels",)), When("keep_ratio", (False,))),
            ),
        ),
    ),
]
