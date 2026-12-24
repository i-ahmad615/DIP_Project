import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import main  # noqa: E402
from app.operations import OPERATIONS  # noqa: E402
from app.store import ImageStore  # noqa: E402


@pytest.fixture
def gray() -> np.ndarray:
    return np.random.default_rng(7).integers(40, 180, (37, 53), dtype=np.uint8)


@pytest.fixture
def color() -> np.ndarray:
    return np.random.default_rng(8).integers(30, 200, (41, 60, 3), dtype=np.uint8)


@pytest.fixture
def apply():
    """Run a technique the way the server does, with defaults filled in."""

    def run(name, image, second=None, **params):
        operation = OPERATIONS[name]
        arguments = operation.read_params(params)
        if operation.needs_second(arguments):
            arguments["second"] = second
        return operation.run(image, **arguments)

    return run


@pytest.fixture
def client(monkeypatch) -> TestClient:
    monkeypatch.setattr(main, "store", ImageStore(main.MEMORY_LIMIT))
    return TestClient(main.app)


def png(image: np.ndarray) -> bytes:
    return cv2.imencode(".png", image)[1].tobytes()
