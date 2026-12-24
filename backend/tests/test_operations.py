"""Each technique is checked against its formula."""

import cv2
import numpy as np
import pytest

from app.operations import OPERATIONS, OperationError

from .reference import clip, correlate, difference, equalize, otsu


def first(result):
    return result.images[0][1]


def by_label(result):
    return dict(result.images)


# --- Convert -----------------------------------------------------------------


def test_weighted_grayscale(apply, color):
    blue, green, red = (color[:, :, i].astype(float) for i in range(3))
    expected = 0.299 * red + 0.587 * green + 0.114 * blue
    assert difference(first(apply("grayscale", color)), expected) <= 1


def test_average_grayscale(apply, color):
    result = first(apply("grayscale", color, method="average"))
    assert difference(result, clip(color.mean(axis=2))) == 0


def test_binary_and_inverted(apply, gray):
    result = first(apply("binary", gray, threshold=100))
    assert np.array_equal(result, np.where(gray > 100, 255, 0))
    inverted = first(apply("binary", gray, threshold=100, invert=True))
    assert np.array_equal(inverted, 255 - result)


# --- Channels ----------------------------------------------------------------


def test_channels_add_up_to_the_original(apply, color):
    channels = by_label(apply("rgb_channels", color))
    assert list(channels) == ["Red channel", "Green channel", "Blue channel"]
    assert np.array_equal(sum(channels.values()), color)
    assert channels["Red channel"][:, :, :2].max() == 0


def test_channels_in_grayscale(apply, color):
    channels = by_label(apply("rgb_channels", color, display="gray"))
    assert np.array_equal(channels["Red channel"], color[:, :, 2])
    assert np.array_equal(channels["Blue channel"], color[:, :, 0])


def test_channels_need_color(apply, gray):
    with pytest.raises(OperationError, match="only one channel"):
        apply("rgb_channels", gray)


# --- Geometry ----------------------------------------------------------------


def test_mirror(apply, color):
    both = by_label(apply("mirror", color, direction="both"))
    assert np.array_equal(both["Horizontal mirror"], color[:, ::-1])
    assert np.array_equal(both["Vertical mirror"], color[::-1])


def test_nearest_neighbor_repeats_pixels(apply, gray):
    result = first(apply("resize", gray, method="nearest", scale=300))
    assert np.array_equal(result, gray.repeat(3, axis=0).repeat(3, axis=1))


def test_bilinear_uses_the_four_nearest_pixels(apply):
    image = np.array([[0, 100], [100, 200]], np.uint8)
    result = first(apply("resize", image, method="bilinear", scale=200))
    # Pixel centers fall a quarter of the way between the original pixels.
    expected = np.add.outer([0, 25, 75, 100], [0, 25, 75, 100])
    assert difference(result, expected) <= 1


def test_bicubic_differs_from_bilinear(apply, gray):
    results = by_label(apply("resize", gray, method="all", scale=200))
    assert len(results) == 3
    assert difference(results["Bicubic"], results["Bilinear"].astype(float)) > 5


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"scale": 50}, (20, 30)),
        ({"size_by": "pixels", "width": 120}, (82, 120)),
        ({"size_by": "pixels", "width": 90, "height": 10, "keep_ratio": False}, (10, 90)),
    ],
)
def test_resize_dimensions(apply, color, params, expected):
    assert first(apply("resize", color, **params)).shape[:2] == expected


def test_resize_refuses_huge_results(apply, color):
    with pytest.raises(OperationError, match="megapixels"):
        apply("resize", color, size_by="pixels", width=10000, height=10000, keep_ratio=False)


# --- Enhance -----------------------------------------------------------------


def test_contrast_stretching_uses_minimum_and_maximum(apply, gray):
    low, high = int(gray.min()), int(gray.max())
    expected = (gray.astype(float) - low) * 255 / (high - low)
    assert difference(first(apply("contrast_stretching", gray, clip=0)), clip(expected)) == 0


def test_contrast_stretching_ignores_extremes(apply):
    image = np.full((100, 100), 100, np.uint8)
    image[:50] = 120
    image[0, 0], image[0, 1] = 0, 255
    result = first(apply("contrast_stretching", image, clip=1))
    assert (result[-1, -1], result[10, 10]) == (0, 255)


def test_contrast_stretching_per_channel(apply, color):
    result = first(apply("contrast_stretching", color, clip=0, color="separate"))
    for index in range(3):
        assert (result[:, :, index].min(), result[:, :, index].max()) == (0, 255)


@pytest.mark.parametrize("shape", [(20, 20), (20, 20, 3)])
@pytest.mark.parametrize("mode", ["together", "separate"])
def test_contrast_stretching_of_a_flat_image(apply, shape, mode):
    image = np.full(shape, 90, np.uint8)
    result = apply("contrast_stretching", image, color=mode)
    assert np.array_equal(first(result), image)
    assert "single brightness level" in result.notes[0]


def test_equalization(apply, gray):
    result = first(apply("histogram_equalization", gray))
    assert difference(result, equalize(gray)) <= 1
    assert result.std() > gray.std()


def test_equalization_keeps_colors(apply, color):
    """Only brightness changes, so the red and blue differences stay the same."""
    muted = (color // 4 + 90).astype(np.uint8)
    result = first(apply("histogram_equalization", muted))
    before = cv2.cvtColor(muted, cv2.COLOR_BGR2YCrCb).astype(int)
    after = cv2.cvtColor(result, cv2.COLOR_BGR2YCrCb).astype(int)
    inside = ((result > 0) & (result < 255)).all(axis=2)
    assert inside.mean() > 0.5
    assert np.abs(before - after)[inside][:, 1:].max() <= 2


# --- Smooth and sharpen ------------------------------------------------------


@pytest.mark.parametrize("size", [3, 7])
def test_mean_filter(apply, gray, size):
    expected = correlate(gray, np.full((size, size), 1 / size**2))
    assert difference(first(apply("mean_filter", gray, size=size)), expected) <= 1


def test_gaussian_filter(apply, gray):
    offsets = np.arange(-3, 4)
    weights = np.exp(-(offsets**2) / (2 * 1.5**2))
    kernel = np.outer(weights, weights) / weights.sum() ** 2
    result = first(apply("gaussian_filter", gray, size=7, sigma=1.5))
    assert difference(result, correlate(gray, kernel)) <= 1.5


@pytest.mark.parametrize("name", ["mean_filter", "gaussian_filter"])
def test_smoothing_reduces_noise(apply, gray, name):
    assert first(apply(name, gray)).std() < gray.std() * 0.6


@pytest.mark.parametrize(
    ("neighbors", "kernel"),
    [("4", [[0, 1, 0], [1, -4, 1], [0, 1, 0]]), ("8", [[1, 1, 1], [1, -8, 1], [1, 1, 1]])],
)
def test_laplacian(apply, gray, neighbors, kernel):
    response = correlate(gray, np.array(kernel))
    results = by_label(apply("laplacian", gray, neighbors=neighbors, strength=0.5))
    assert difference(results["Laplacian response"], clip(np.abs(response))) <= 1
    assert difference(results["Laplacian sharpened"], clip(gray - 0.5 * response)) <= 1


@pytest.mark.parametrize("size", [3, 15])
def test_high_pass(apply, gray, size):
    response = gray - correlate(gray, np.full((size, size), 1 / size**2))
    results = by_label(apply("high_pass", gray, size=size, strength=1.5))
    assert difference(results["High-pass response"], clip(np.abs(response))) <= 1
    assert difference(results["High-pass sharpened"], clip(gray + 1.5 * response)) <= 1


@pytest.mark.parametrize("name", ["laplacian", "high_pass"])
def test_sharpening_leaves_flat_areas_alone(apply, name):
    flat = np.full((30, 30, 3), 77, np.uint8)
    sharpened, response = (image for _, image in apply(name, flat).images)
    assert np.array_equal(sharpened, flat)
    assert response.max() == 0


# --- Arithmetic --------------------------------------------------------------


@pytest.fixture
def other(gray) -> np.ndarray:
    return np.random.default_rng(9).integers(0, 256, gray.shape, dtype=np.uint8)


@pytest.mark.parametrize(
    ("name", "formula"),
    [
        ("add", lambda a, b: a + b),
        ("subtract", lambda a, b: a - b),
        ("multiply", lambda a, b: a * b / 255),
    ],
)
def test_arithmetic_with_image(apply, gray, other, name, formula):
    result = first(apply(name, gray, second=other))
    assert difference(result, clip(formula(gray.astype(float), other.astype(float)))) <= 1


def test_arithmetic_with_constant(apply, gray):
    values = gray.astype(float)
    constant = {"operand": "constant", "constant": 100}
    assert difference(first(apply("add", gray, **constant)), clip(values + 100)) == 0
    assert difference(first(apply("subtract", gray, **constant)), clip(values - 100)) == 0
    scaled = first(apply("multiply", gray, operand="constant", factor=1.5))
    assert difference(scaled, clip(values * 1.5)) == 0


@pytest.mark.parametrize("constant", [50, 200])
def test_constants_reach_every_color_channel(apply, color, constant):
    """OpenCV on its own would add a plain number to the blue channel only."""
    result = first(apply("add", color, operand="constant", constant=constant))
    assert difference(result, clip(color.astype(float) + constant)) == 0


def test_second_image_is_fitted_to_the_first(apply, color, gray):
    result = apply("add", color, second=gray)
    assert first(result).shape == color.shape
    assert "resized from 53 × 37 to 60 × 41" in result.notes[0]


def test_gray_first_image_with_color_second(apply, gray, color):
    assert first(apply("multiply", gray, second=color)).shape == (*gray.shape, 3)


# --- Logical -----------------------------------------------------------------


def test_logical_truth_table(apply):
    a = np.array([[0, 0, 255, 255]], np.uint8)
    b = np.array([[0, 255, 0, 255]], np.uint8)
    manual = {"method": "manual"}
    assert first(apply("and", a, second=b, **manual)).tolist() == [[0, 0, 0, 255]]
    assert first(apply("or", a, second=b, **manual)).tolist() == [[0, 255, 255, 255]]
    assert first(apply("not", a, **manual)).tolist() == [[255, 255, 0, 0]]


def test_logical_with_otsu_keeps_binary_images(apply):
    a = np.array([[0, 0, 255, 255]], np.uint8)
    assert np.array_equal(by_label(apply("not", a))["Input (binary)"], a)


def test_logical_uses_a_threshold_for_each_image(apply, gray, other):
    params = {"method": "manual", "threshold": 90, "second_threshold": 200}
    result = first(apply("and", gray, second=other, **params))
    assert np.array_equal(result == 255, (gray > 90) & (other > 200))


# --- Edges -------------------------------------------------------------------

SOBEL_X = np.array([[-1, 0, 1], [-2, 0, 2], [-1, 0, 1]])
PREWITT_X = np.array([[-1, 0, 1], [-1, 0, 1], [-1, 0, 1]])


@pytest.mark.parametrize(("name", "kernel"), [("sobel", SOBEL_X), ("prewitt", PREWITT_X)])
def test_gradients(apply, gray, name, kernel):
    gx, gy = correlate(gray, kernel), correlate(gray, kernel.T)
    combined, x, y = (image for _, image in apply(name, gray, direction="all").images)
    assert difference(x, clip(np.abs(gx))) <= 1
    assert difference(y, clip(np.abs(gy))) <= 1
    assert difference(combined, clip(np.hypot(gx, gy))) <= 1


@pytest.mark.parametrize("name", ["sobel", "prewitt"])
def test_both_sides_of_a_line_are_found(apply, name):
    """A bright line has a rising and a falling edge. Neither may be lost."""
    image = np.zeros((9, 21), np.uint8)
    image[:, 8:13] = 40
    row = first(apply(name, image, direction="x"))[4]
    assert row[7] == row[13] > 0


@pytest.mark.parametrize("size", ["3", "5", "7"])
def test_sobel_sizes_have_the_same_scale(apply, size):
    """On an even slope every kernel size should report a similar strength."""
    ramp = np.tile(np.arange(0, 120, 2, np.uint8), (30, 1))
    middle = first(apply("sobel", ramp, direction="x", size=size))[15, 30]
    assert 16 <= middle <= 40


def test_canny_finds_the_outline_of_a_square(apply):
    image = np.zeros((60, 60), np.uint8)
    image[20:40, 20:40] = 200
    edges = first(apply("canny", image))
    assert set(np.unique(edges)) == {0, 255}
    assert edges[25:35, 25:35].max() == 0
    assert edges[30, 17:23].max() == 255


def test_canny_thresholds_must_be_in_order(apply, gray):
    with pytest.raises(OperationError, match="smaller"):
        apply("canny", gray, low=200, high=100)


# --- Threshold ---------------------------------------------------------------


def test_otsu_finds_the_best_threshold(apply):
    rng = np.random.default_rng(3)
    dark, bright = rng.normal(70, 12, 2000), rng.normal(170, 15, 1000)
    image = np.concatenate([dark, bright]).clip(0, 255).astype(np.uint8).reshape(50, 60)
    result = apply("threshold", image)
    # Compare masks, because levels without pixels give several equal thresholds.
    assert np.array_equal(first(result) == 255, image > otsu(image))
    assert "33.3%" in result.notes[1]


@pytest.mark.parametrize("method", ["otsu", "manual", "adaptive_mean", "adaptive_gaussian"])
@pytest.mark.parametrize("foreground", ["bright", "dark"])
def test_foreground_and_background_add_up(apply, color, method, foreground):
    mask, front, back = (
        image for _, image in apply("threshold", color, method=method, foreground=foreground).images
    )
    assert set(np.unique(mask)) <= {0, 255}
    assert np.array_equal(front + back, color)
    assert front[mask == 0].max() == 0


# --- All techniques ----------------------------------------------------------


@pytest.mark.parametrize("name", OPERATIONS)
@pytest.mark.parametrize("shape", [(1, 1), (2, 5), (64, 48), (1, 1, 3), (3, 2, 3), (48, 64, 3)])
def test_any_size_gives_8_bit_images(apply, name, shape):
    if name == "rgb_channels" and len(shape) == 2:
        pytest.skip("needs a color image")
    image = np.random.default_rng(1).integers(0, 256, shape, dtype=np.uint8)
    original = image.copy()
    for _, output in apply(name, image, second=image[::-1].copy()).images:
        assert output.dtype == np.uint8
        assert output.size > 0
    assert np.array_equal(image, original), "the input image must not change"
