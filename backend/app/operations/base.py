"""Building blocks shared by every technique.

Each technique is described by an ``Operation``. The description is also sent
to the browser, which builds the settings panel from it, so adding a technique
here is enough to make it appear in the interface.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from ..imaging import count_levels, in_bands, to_gray


class OperationError(ValueError):
    """The operation cannot run. The message is shown to the user."""


@dataclass(frozen=True)
class When:
    """Show a setting only while another setting has one of these values."""

    param: str
    values: tuple[Any, ...]

    def matches(self, params: dict[str, Any]) -> bool:
        return params.get(self.param) in self.values

    def describe(self) -> dict:
        return {"param": self.param, "values": list(self.values)}


Conditions = When | tuple[When, ...] | None


def _applies(when: Conditions, params: dict[str, Any]) -> bool:
    conditions = () if when is None else (when,) if isinstance(when, When) else when
    return all(condition.matches(params) for condition in conditions)


def _describe_conditions(when: Conditions) -> list[dict]:
    """Conditions as a list. All of them must be met."""
    if when is None:
        return []
    conditions = (when,) if isinstance(when, When) else when
    return [condition.describe() for condition in conditions]


@dataclass(frozen=True)
class Slider:
    name: str
    label: str
    default: float
    minimum: float
    maximum: float
    step: float = 1
    unit: str = ""
    help: str = ""
    when: Conditions = None
    kind: str = "slider"

    def read(self, value: Any) -> float | int:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise OperationError(f"{self.label} must be a number.")
        # Also false for infinity and for what is not a number.
        if not self.minimum <= value <= self.maximum:
            raise OperationError(
                f"{self.label} must be between {self.minimum:g} and {self.maximum:g}."
            )
        steps = round((value - self.minimum) / self.step)
        if isinstance(self.step, int) and isinstance(self.minimum, int):
            return self.minimum + steps * self.step
        return round(self.minimum + steps * self.step, 4)

    def describe(self) -> dict:
        return {
            "kind": self.kind,
            "name": self.name,
            "label": self.label,
            "default": self.default,
            "min": self.minimum,
            "max": self.maximum,
            "step": self.step,
            "unit": self.unit,
            "help": self.help,
            "when": _describe_conditions(self.when),
        }


def Number(*args: Any, **kwargs: Any) -> Slider:
    """Like a slider, but typed in. Used for ranges too wide to drag."""
    return Slider(*args, kind="number", **kwargs)


@dataclass(frozen=True)
class Choice:
    name: str
    label: str
    default: str
    options: tuple[tuple[str, str], ...]
    help: str = ""
    when: Conditions = None

    def read(self, value: Any) -> str:
        if value not in [key for key, _ in self.options]:
            raise OperationError(f"{self.label} has an unknown value.")
        return value

    def describe(self) -> dict:
        return {
            "kind": "choice",
            "name": self.name,
            "label": self.label,
            "default": self.default,
            "options": [{"value": key, "label": text} for key, text in self.options],
            "help": self.help,
            "when": _describe_conditions(self.when),
        }


@dataclass(frozen=True)
class Switch:
    name: str
    label: str
    default: bool
    help: str = ""
    when: Conditions = None

    def read(self, value: Any) -> bool:
        if not isinstance(value, bool):
            raise OperationError(f"{self.label} must be on or off.")
        return value

    def describe(self) -> dict:
        return {
            "kind": "switch",
            "name": self.name,
            "label": self.label,
            "default": self.default,
            "help": self.help,
            "when": _describe_conditions(self.when),
        }


Param = Slider | Choice | Switch


@dataclass
class Result:
    """Labeled output images, most important first, plus notes for the user."""

    images: list[tuple[str, np.ndarray]]
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Operation:
    id: str
    group: str
    name: str
    summary: str
    run: Callable[..., Result]
    params: tuple[Param, ...] = ()
    # True: always needs a second image. When: only for some settings.
    second_image: bool | When = False
    # Whether the result can have more pixels than the image.
    can_enlarge: bool = False
    # How the interface first shows the result: "slider" or "side".
    view: str = "slider"

    def read_params(self, values: dict[str, Any]) -> dict[str, Any]:
        """Check the settings sent by the browser and fill in defaults."""
        known = {param.name for param in self.params}
        unknown = sorted(set(values) - known)
        if unknown:
            raise OperationError(f"Unknown setting: {', '.join(unknown)}.")
        return {
            param.name: param.read(values.get(param.name, param.default))
            for param in self.params
        }

    def summarize(self, params: dict[str, Any]) -> str:
        """The settings that made a difference, such as "Kernel size: 5 px"."""
        parts = []
        for param in self.params:
            value = params[param.name]
            if not _applies(param.when, params) or value is False:
                continue
            if isinstance(param, Switch):
                parts.append(param.label)
            elif isinstance(param, Choice):
                parts.append(f"{param.label}: {dict(param.options)[value]}")
            else:
                space = " " if param.unit and param.unit != "%" else ""
                parts.append(f"{param.label}: {value:g}{space}{param.unit}")
        return ", ".join(parts)

    def needs_second(self, params: dict[str, Any]) -> bool:
        if isinstance(self.second_image, When):
            return self.second_image.matches(params)
        return self.second_image

    def describe(self) -> dict:
        second = self.second_image
        return {
            "id": self.id,
            "group": self.group,
            "name": self.name,
            "summary": self.summary,
            "params": [param.describe() for param in self.params],
            "second_image": bool(second),
            "second_image_when": _describe_conditions(
                second if isinstance(second, When) else None
            ),
            "view": self.view,
        }


def to_uint8(values: np.ndarray) -> np.ndarray:
    """Round and limit to 0-255 instead of letting values wrap around."""
    return np.clip(np.rint(values), 0, 255).astype(np.uint8)


def by_level(image: np.ndarray, function: Callable[[np.ndarray], np.ndarray]) -> np.ndarray:
    """For techniques where the result depends on the value of the pixel only."""
    levels = np.arange(256, dtype=np.float32)
    return cv2.LUT(image, to_uint8(function(levels)))


def match_size(
    image: np.ndarray, second: np.ndarray, notes: list[str]
) -> np.ndarray:
    """Resize the second image to the first, because both need equal dimensions."""
    height, width = image.shape[:2]
    old_height, old_width = second.shape[:2]
    if (old_height, old_width) == (height, width):
        return second
    notes.append(
        f"The second image was resized from {old_width} × {old_height} "
        f"to {width} × {height} to match the first."
    )
    shrinking = width * height < old_width * old_height
    method = cv2.INTER_AREA if shrinking else cv2.INTER_LINEAR
    return cv2.resize(second, (width, height), interpolation=method)


def match_channels(
    image: np.ndarray, second: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """If only one image is in color, repeat the gray one over three channels."""
    if image.ndim == second.ndim:
        return image, second
    if image.ndim == 2:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR), second
    return image, cv2.cvtColor(second, cv2.COLOR_GRAY2BGR)


__all__ = [
    "Choice", "Number", "Operation", "OperationError", "Param", "Result",
    "Slider", "Switch", "When", "by_level", "count_levels", "in_bands", "match_channels",
    "match_size", "to_gray", "to_uint8",
]
