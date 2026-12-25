"""The worked-out numbers must agree with what the techniques really do."""

import json
import re

import cv2
import numpy as np
import pytest

from app import explain
from app.operations import OPERATIONS

from .conftest import png

PLACES = [(30, 20), (0, 0), (89, 69), (1, 68), (45, 0)]

CASES = [
    ("grayscale", {}), ("grayscale", {"method": "average"}),
    ("binary", {}), ("binary", {"invert": True, "threshold": 90}),
    ("rgb_channels", {}), ("rgb_channels", {"display": "gray"}),
    ("mirror", {}), ("mirror", {"direction": "vertical"}), ("mirror", {"direction": "both"}),
    ("resize", {}), ("resize", {"method": "nearest", "scale": 65}),
    ("resize", {"method": "bicubic", "scale": 150}), ("resize", {"method": "all"}),
    ("resize", {"scale": 30}), ("resize", {"method": "bicubic", "scale": 5}),
    ("contrast_stretching", {}), ("contrast_stretching", {"clip": 5, "color": "separate"}),
    ("histogram_equalization", {}), ("histogram_equalization", {"color": "separate"}),
    ("mean_filter", {"size": 3}), ("mean_filter", {"size": 31}),
    ("gaussian_filter", {}), ("gaussian_filter", {"size": 9, "sigma": 2.5}),
    ("laplacian", {}), ("laplacian", {"neighbors": "8", "strength": 2}),
    ("high_pass", {}), ("high_pass", {"size": 9, "strength": 3}),
    ("sobel", {}), ("sobel", {"direction": "x", "size": "5"}),
    ("sobel", {"direction": "all", "size": "7"}),
    ("prewitt", {}), ("prewitt", {"direction": "y"}),
    ("canny", {}), ("canny", {"low": 20, "high": 60, "sigma": 0}),
    ("canny", {"low": 100, "high": 300, "sigma": 0}),
    ("threshold", {}), ("threshold", {"method": "manual", "foreground": "dark"}),
    ("threshold", {"method": "adaptive_mean", "block": 11}),
    ("threshold", {"method": "adaptive_gaussian", "block": 35, "foreground": "dark"}),
    ("threshold", {"method": "adaptive_mean", "block": 151, "offset": -4}),
    ("add", {}), ("add", {"operand": "constant"}),
    ("subtract", {}), ("subtract", {"operand": "constant"}),
    ("multiply", {}), ("multiply", {"operand": "constant"}),
    ("and", {}), ("or", {"method": "manual"}), ("not", {}),
]  # fmt: skip


@pytest.fixture(scope="module")
def pictures():
    """A color picture with edges, slopes, and noise, and a gray one of another size."""
    random = np.random.default_rng(7)
    x, y = np.meshgrid(np.arange(90), np.arange(70))
    base = 60 + x + 40 * ((x - 45) ** 2 + (y - 35) ** 2 < 400) + random.normal(0, 9, x.shape)
    color = np.clip(np.dstack([base, base * 0.8 + 20, base * 1.3 - 30]), 0, 255).astype(np.uint8)
    other = np.clip(255 - base[:50, :60] * 1.2, 0, 255).astype(np.uint8)
    return color, other


def last_number(text):
    """The calculated value: what follows the last equals sign or "add up to"."""
    found = re.findall(r"(?:= |add up to )(−?[\d,]+\.?\d*)", text)
    return float(found[-1].replace(",", "").replace("−", "-")) if found else None


def explained(operation, params, image, other, **place):
    technique = OPERATIONS[operation]
    params = technique.read_params(params)
    second = other if technique.needs_second(params) else None
    arguments = {**params, "second": second} if second is not None else params
    result = technique.run(image, **arguments)
    return explain.explain(operation, params, image, second, result, **place), result


def test_every_technique_is_explained():
    assert set(explain.FIGURES) == set(OPERATIONS)
    assert {operation for operation, _ in CASES} == set(OPERATIONS)


@pytest.mark.parametrize("channel", ["red", "blue"])
@pytest.mark.parametrize(("operation", "params"), CASES)
def test_the_calculation_leads_to_the_real_result(pictures, operation, params, channel):
    image, other = pictures
    index = explain.CHANNELS[channel][1]
    for x, y in PLACES:
        figure, result = explained(operation, params, image, other, x=x, y=y, channel=channel)
        output = np.array(figure["output"]["values"])
        left, top = figure["output"]["left"], figure["output"]["top"]
        real = result.images[0][1]
        if operation == "rgb_channels":
            real = image
        if real.ndim == 3:
            real = real[:, :, index]
        if operation == "histogram_equalization" and params.get("color") != "separate":
            real = cv2.equalizeHist(cv2.cvtColor(image, cv2.COLOR_BGR2YCrCb)[:, :, 0])
        rows, columns = output.shape
        assert np.array_equal(output, real[top : top + rows, left : left + columns])

        assert len(figure["cells"]) == rows * columns
        for cell, stored in zip(figure["cells"], output.ravel()):
            text = " ".join(cell["lines"])
            calculated = [last_number(line) for line in cell["lines"]]
            value = next((v for v in reversed(calculated) if v is not None), None)
            if "is stored as" in text or "The result is" in text or "result is" in text:
                claimed = int(re.findall(r"(?:as|is) (\d+)\.$", text)[0])
                assert claimed == stored, text
            if value is not None and operation in NUMERIC:
                assert abs(np.clip(value, 0, 255) - stored) <= 1, text
            if operation == "canny":
                # Weak edges depend on their connections, so the text reports them.
                assert ("No edge." in text or "does not." in text) == (stored == 0), text
            if operation in ("binary", "threshold"):
                assert f"{stored}, {'white' if stored else 'black'}" in text


NUMERIC = {
    "grayscale", "contrast_stretching", "histogram_equalization", "mean_filter",
    "laplacian", "high_pass", "prewitt", "sobel", "add", "subtract", "multiply",
    "gaussian_filter", "resize",
}  # fmt: skip


@pytest.mark.parametrize(("operation", "params"), CASES)
def test_windows_and_curves_match_the_figure(pictures, operation, params):
    figure, _ = explained(operation, params, *pictures, x=30, y=20)
    for cell, stored in zip(figure["cells"], np.ravel(figure["output"]["values"])):
        source = np.array((cell["source"] or figure["sources"][0])["values"])
        column, row, width, height = cell["window"]
        used = source[row : row + height, column : column + width]
        assert used.shape == (height, width)
        kernel = cell["weights"] or (figure["kernels"][0] if figure["kernels"] else None)
        if kernel:
            assert np.array(kernel["values"]).shape == used.shape
        if cell["weights"]:
            assert abs((used * kernel["values"]).sum() - stored) <= 2
        if figure["curve"]:
            assert figure["curve"]["values"][used[0, 0]] == stored
        if operation in ("mirror", "rgb_channels") or params.get("method") == "nearest":
            assert used[0, 0] == stored or operation == "rgb_channels"


@pytest.mark.parametrize(("operation", "params"), CASES)
def test_gray_images(pictures, operation, params):
    image, other = pictures
    if operation == "rgb_channels":
        return
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    figure, result = explained(operation, params, gray, other, x=30, y=20)
    left, top = figure["output"]["left"], figure["output"]["top"]
    assert np.array_equal(
        figure["output"]["values"], result.images[0][1][top : top + 5, left : left + 5]
    )
    assert figure["by_channel"] is False
    assert json.dumps(figure)


def test_very_small_images():
    tiny = np.array([[[10, 20, 30]]], np.uint8)
    for operation, params in CASES:
        figure, _ = explained(operation, params, tiny, np.array([[9]], np.uint8))
        assert figure["cells"] and figure["active"] == 0 or operation == "resize"


def test_the_same_place_is_found_from_both_images(pictures):
    image, other = pictures
    for operation, params in [("mirror", {}), ("resize", {"scale": 200}), ("mean_filter", {})]:
        from_input, _ = explained(operation, params, image, other, x=30, y=20)
        active = from_input["active"]
        x = from_input["output"]["left"] + active % 5
        y = from_input["output"]["top"] + active // 5
        from_result, _ = explained(operation, params, image, other, x=x, y=y, on_result=True)
        assert from_result["output"] == from_input["output"]
        assert from_result["active"] == active
        assert from_input["place"] == (30, 20)


def ask(client, image, operation="sobel", **more):
    image_id = client.post("/api/images", files={"file": ("a.png", png(image))}).json()["id"]
    request = {"operation": operation, "image_id": image_id, **more}
    return client.post("/api/explain", data={"request": json.dumps(request)})


def test_explain_route(client, pictures):
    response = ask(client, pictures[0], x=30, y=20, with_picture=True)
    assert response.status_code == 200
    figure = response.json()
    assert figure["picture"].startswith("data:image/")
    assert figure["params"]["size"] == "3"
    assert figure["input_size"] == [90, 70]
    assert ask(client, pictures[0]).json()["picture"] is None
    assert ask(client, pictures[1], "rgb_channels").status_code == 422
    assert ask(client, pictures[0], "add").status_code == 422
