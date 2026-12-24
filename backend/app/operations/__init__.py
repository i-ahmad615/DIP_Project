"""All techniques, in the order the interface shows them."""

from . import (
    arithmetic, channels, convert, edges, enhance, geometry, logical, sharpening,
    smoothing, threshold,
)
from .base import Operation, OperationError, Result

_MODULES = (
    convert, channels, geometry, enhance, smoothing, sharpening, edges, threshold,
    arithmetic, logical,
)

OPERATIONS: dict[str, Operation] = {
    operation.id: operation for module in _MODULES for operation in module.OPERATIONS
}

__all__ = ["OPERATIONS", "Operation", "OperationError", "Result"]
