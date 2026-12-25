"""The routes, from upload to download."""

import base64
import io
import json
import re
import sys

import cv2
import numpy as np
import pytest
from PIL import Image

from app import catalog, imaging, main
from app.operations import OPERATIONS
from app.store import ImageStore

from .conftest import png


def upload(client, data, name="photo.png"):
    return client.post("/api/images", files={"file": (name, data)})


def upload_id(client, image, name="photo.png"):
    return upload(client, png(image), name).json()["id"]


def process(client, request, **form):
    return client.post("/api/process", data={"request": json.dumps(request)}, **form)


def first_id(response):
    return response.json()["outputs"][0]["image"]["id"]


def pillow_file(image, file_format, **options):
    buffer = io.BytesIO()
    image.save(buffer, file_format, **options)
    return buffer.getvalue()


def decode(response):
    return cv2.imdecode(np.frombuffer(response.content, np.uint8), cv2.IMREAD_UNCHANGED)


# --- Upload and image information --------------------------------------------


def test_image_information(client, color):
    data = pillow_file(Image.fromarray(color[:, :, ::-1]), "PNG", dpi=(300, 300))
    response = upload(client, data)
    assert response.status_code == 201
    info = response.json()
    assert (info["width"], info["height"], info["channels"]) == (60, 41, 3)
    assert (info["dpi"], info["format"], info["bit_depth"]) == ([300, 300], "PNG", 8)
    assert info["size_bytes"] == len(data)
    assert info["color_mode"] == "RGB color"


def test_original_is_returned_unchanged(client, color):
    image_id = upload_id(client, color)
    assert np.array_equal(decode(client.get(f"/api/images/{image_id}/view")), color)


@pytest.mark.parametrize("file_format", ["PNG", "JPEG", "BMP", "TIFF", "WEBP"])
def test_readable_formats(client, color, file_format):
    data = pillow_file(Image.fromarray(color), file_format)
    assert upload(client, data).json()["format"] == file_format


def test_grayscale_and_binary_files(client, gray):
    info = upload(client, png(gray)).json()
    assert (info["channels"], info["color_mode"]) == (1, "Grayscale")
    one_bit = Image.fromarray(np.where(gray > 100, 255, 0).astype(np.uint8)).convert("1")
    info = upload(client, pillow_file(one_bit, "PNG")).json()
    assert (info["color_mode"], info["bit_depth"]) == ("Binary", 1)


def test_phone_photos_are_turned_upright(client):
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90 degrees
    photo = pillow_file(Image.new("RGB", (40, 20)), "JPEG", exif=exif)
    info = upload(client, photo).json()
    assert (info["width"], info["height"]) == (20, 40)


def test_transparent_areas_become_white(client):
    data = pillow_file(Image.new("RGBA", (8, 8), (0, 0, 0, 0)), "PNG")
    info = upload(client, data).json()
    assert info["channels"] == 4
    view = decode(client.get(f"/api/images/{info['id']}/view"))
    assert view.shape == (8, 8, 3) and view.min() == 255


def test_16_bit_images_are_scaled_down(client):
    image = np.linspace(0, 65535, 256).astype(np.uint16).reshape(16, 16)
    info = upload(client, png(image)).json()
    assert info["bit_depth"] == 16
    assert (info["statistics"]["min"], info["statistics"]["max"]) == (0, 255)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "empty"),
        (b"not an image", "not a supported"),
        (pillow_file(Image.new("L", (4, 4)), "GIF"), "Use a JPG"),
        (png(np.zeros((50, 50), np.uint8))[:60], "damaged"),
    ],
)
def test_bad_files_are_refused(client, data, message):
    response = upload(client, data)
    assert response.status_code == 422
    assert message in response.json()["detail"]


def test_too_many_pixels(client, monkeypatch, gray):
    monkeypatch.setattr(imaging, "MAX_PIXELS", 100)
    assert "megapixels" in upload(client, png(gray)).json()["detail"]


def test_too_many_bytes(client, monkeypatch, gray):
    monkeypatch.setattr(imaging, "MAX_UPLOAD_BYTES", 100)
    assert "larger than" in upload(client, png(gray)).json()["detail"]


@pytest.mark.parametrize("sample", catalog.SAMPLES)
def test_samples(client, sample):
    assert client.get(f"/start/{sample}.jpg").status_code == 200
    assert client.post(f"/api/samples/{sample}").status_code == 201


def test_ready_made_catalog_is_current(client):
    assert catalog.is_current(), "Run 'python run.py' once to write catalog.json again."
    assert len(client.get("/start/catalog.json").json()["operations"]) == len(OPERATIONS)


def test_changed_catalog_is_written_again(monkeypatch, tmp_path):
    monkeypatch.setattr(catalog, "CATALOG_FILE", tmp_path / "catalog.json")
    assert not catalog.is_current()
    catalog.update()
    assert catalog.is_current()
    monkeypatch.setitem(catalog.SAMPLES, "new", "New sample")
    assert not catalog.is_current()


def test_unknown_sample(client):
    assert client.post("/api/samples/nothing").status_code == 404


# --- Technique descriptions --------------------------------------------------


def test_conditions_refer_to_existing_settings(client):
    """The settings panel hides and shows controls based on these conditions."""
    for operation in client.get("/start/catalog.json").json()["operations"]:
        allowed = {
            param["name"]: [option["value"] for option in param["options"]]
            if param["kind"] == "choice"
            else [True, False]
            for param in operation["params"]
        }
        conditions = list(operation["second_image_when"])
        for param in operation["params"]:
            conditions += param["when"]
        for condition in conditions:
            assert set(condition["values"]) <= set(allowed[condition["param"]])


# --- Processing --------------------------------------------------------------


@pytest.mark.parametrize("name", OPERATIONS)
def test_every_technique_runs(client, color, name):
    image_id = upload_id(client, color)
    body = {"operation": name, "image_id": image_id, "second_image_id": image_id}
    response = process(client, body)
    assert response.status_code == 200, response.text
    for output in response.json()["outputs"]:
        assert client.get(f"/api/images/{output['image']['id']}/view").status_code == 200


def test_a_result_can_be_processed_again(client, color):
    first = {"operation": "grayscale", "image_id": upload_id(client, color)}
    gray_id = first_id(process(client, first))
    second = {"operation": "sobel", "image_id": gray_id}
    output = process(client, second).json()["outputs"][0]["image"]
    assert output["channels"] == 1
    assert output["name"] == "photo-grayscale-sobel-combined"


@pytest.mark.parametrize(
    ("body", "status", "message"),
    [
        ({"operation": "nothing"}, 404, "no such technique"),
        ({"image_id": "missing"}, 410, "no longer in memory"),
        ({"operation": "and"}, 422, "needs a second image"),
        ({"params": {"size": 99}}, 422, "between 3 and 31"),
        ({"params": {"size": "big"}}, 422, "must be a number"),
        ({"params": {"size": True}}, 422, "must be a number"),
        ({"params": {"color": "x"}}, 422, "Unknown setting"),
        ({"operation": "sobel", "params": {"direction": "z"}}, 422, "unknown value"),
        ({"operation": "binary", "params": {"invert": 1}}, 422, "on or off"),
    ],
)
def test_bad_requests(client, gray, body, status, message):
    request = {"operation": "mean_filter", "image_id": upload_id(client, gray)} | body
    response = process(client, request)
    assert response.status_code == status
    assert message in response.json()["detail"]


def test_even_kernel_sizes_become_odd(client, gray):
    request = {
        "operation": "gaussian_filter",
        "image_id": upload_id(client, gray),
        "params": {"size": 6},
    }
    assert process(client, request).json()["params"]["size"] % 2 == 1


# --- Histogram, view, and download -------------------------------------------


def test_histogram_counts_every_pixel(client, color, gray):
    counts = client.get(f"/api/images/{upload_id(client, color)}/histogram").json()
    assert set(counts) == {"gray", "red", "green", "blue"}
    assert counts["red"] == np.bincount(color[:, :, 2].ravel(), minlength=256).tolist()
    assert all(sum(values) == 41 * 60 for values in counts.values())
    assert set(client.get(f"/api/images/{upload_id(client, gray)}/histogram").json()) == {"gray"}


def test_reduced_view(client):
    image_id = upload_id(client, np.zeros((100, 400), np.uint8))
    assert decode(client.get(f"/api/images/{image_id}/view?size=160")).shape == (40, 160)
    assert decode(client.get(f"/api/images/{image_id}/view?size=1600")).shape == (100, 400)
    # The server keeps every size, so there are only those that the interface uses.
    for size in "161", "0", "-160", "99999", "1e3", "x":
        assert client.get(f"/api/images/{image_id}/view?size={size}").status_code == 422


def test_previews_of_photos_are_light_and_look_the_same(client):
    image_id = client.post("/api/samples/coffee").json()["id"]
    exact = client.get(f"/api/images/{image_id}/view")
    preview = client.get(f"/api/images/{image_id}/view?size=1600")
    assert exact.headers["content-type"] == "image/png"
    assert preview.headers["content-type"] == "image/jpeg"
    assert len(preview.content) < len(exact.content) / 3
    assert cv2.PSNR(decode(preview), decode(exact)) > 35


def test_previews_of_binary_images_are_exact(client):
    image_id = client.post("/api/samples/horse").json()["id"]
    exact = client.get(f"/api/images/{image_id}/view")
    preview = client.get(f"/api/images/{image_id}/view?size=1600")
    assert preview.headers["content-type"] == "image/png"
    assert np.array_equal(decode(preview), decode(exact))


def test_new_images_bring_their_preview_and_histogram(client, color):
    uploaded = upload(client, png(color)).json()
    sample = client.post("/api/samples/coffee").json()
    request = {"operation": "canny", "image_id": sample["id"]}
    result = process(client, request).json()["outputs"][0]["image"]
    for image in (uploaded, sample, result):
        address = f"/api/images/{image['id']}"
        view = client.get(f"{address}/view?size={main.PREVIEW_SIZE}")
        content = base64.b64encode(view.content).decode()
        assert image["preview"] == f"data:{view.headers['content-type']};base64,{content}"
        assert image["histogram"] == client.get(f"{address}/histogram").json()


def test_previews_are_left_out_of_a_response_that_would_be_too_large(
    client, color, monkeypatch
):
    monkeypatch.setattr(main, "MAX_PREVIEW_BYTES", 100)
    image = upload(client, png(color)).json()
    assert image["preview"] is None
    assert set(image["histogram"]) == {"gray", "red", "green", "blue"}
    assert client.get(f"/api/images/{image['id']}/view?size=1600").status_code == 200


@pytest.mark.parametrize("file_format", imaging.SAVE_FORMATS)
def test_download(client, color, file_format):
    image_id = upload_id(client, color, "my photo.v2.png")
    response = client.get(f"/api/images/{image_id}/download?format={file_format}")
    assert f"my%20photo.v2.{file_format}" in response.headers["content-disposition"]
    # The page shows with it how much of the file has arrived.
    assert response.headers["x-file-size"] == str(len(response.content))
    saved = decode(response)
    assert saved.shape == color.shape
    if file_format != "jpg":
        assert np.array_equal(saved, color)


def test_result_names_keep_dots_and_other_alphabets(client, gray):
    image_id = upload_id(client, gray, "تصویر.v2.png")
    body = {"operation": "canny", "image_id": image_id}
    image = process(client, body).json()["outputs"][0]["image"]
    assert image["name"] == "تصویر.v2-canny-edges"
    header = client.get(f"/api/images/{image['id']}/download").headers["content-disposition"]
    assert header.endswith(".v2-canny-edges.png")


def test_unknown_download_format(client, gray):
    response = client.get(f"/api/images/{upload_id(client, gray)}/download?format=exe")
    assert response.status_code == 422


def test_jpg_refuses_images_it_cannot_hold(client):
    image_id = upload_id(client, np.zeros((2, 65600), np.uint8))
    response = client.get(f"/api/images/{image_id}/download?format=jpg")
    assert response.status_code == 422
    assert "too large to save as JPG" in response.json()["detail"]


# --- Extreme numbers ---------------------------------------------------------

EXTREMES = [10**400, -(10**400), 10**4000, 1e308, float("inf"), float("-inf"), float("nan")]


def as_text(value) -> str:
    """JSON, also for numbers that Python does not like to write."""
    digits = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(0)
    try:
        return json.dumps(value)
    finally:
        sys.set_int_max_str_digits(digits)


@pytest.mark.parametrize("number", EXTREMES, ids=range(len(EXTREMES)))
def test_every_setting_refuses_extreme_numbers(client, gray, number):
    image_id = upload_id(client, gray)
    for operation in OPERATIONS.values():
        for param in operation.params:
            body = {"operation": operation.id, "image_id": image_id, "second_image_id": image_id}
            form = {"request": as_text(body | {"params": {param.name: number}})}
            for path in "/api/process", "/api/explain":
                response = client.post(path, data=form)
                assert response.status_code == 422, (operation.id, param.name)
                assert response.json()["detail"].startswith(param.label)


@pytest.mark.parametrize("number", EXTREMES, ids=range(len(EXTREMES)))
def test_extreme_places_and_bodies(client, gray, number):
    """A mistake in a request is described without repeating it."""
    request = {"operation": "mean_filter", "image_id": upload_id(client, gray), "x": number}
    response = client.post("/api/explain", data={"request": as_text(request)})
    assert response.status_code in (200, 422)
    headers = {"Content-Type": "application/json"}
    body = as_text({"email": number, "password": "secret"})
    response = client.post("/api/session", content=body, headers=headers)
    assert response.status_code == 422
    assert "secret" not in response.text


# --- Interface ---------------------------------------------------------------


def test_the_built_interface_is_served(client):
    page = client.get("/")
    assert page.status_code == 200
    script = re.search(r'src="(/assets/[^"]+\.js)"', page.text).group(1)
    assert client.get(script).headers["content-type"].startswith("text/javascript")


@pytest.mark.parametrize("path", ["/assets/old-version.js", "/start/none.jpg", "/none"])
def test_browsers_do_not_keep_that_a_file_is_missing(client, path):
    response = client.get(path)
    assert response.status_code == 404
    assert response.headers["cache-control"] == "no-store"


# --- Memory ------------------------------------------------------------------


def available(client, *image_ids):
    status = {i: client.get(f"/api/images/{i}/view").status_code for i in image_ids}
    assert set(status.values()) <= {200, 410}
    return [image_id for image_id in image_ids if status[image_id] == 200]


def test_delete(client, gray):
    first, second = upload_id(client, gray), upload_id(client, gray)
    assert available(client, first, second, "missing") == [first, second]
    assert client.delete(f"/api/images/{first}").status_code == 204
    assert available(client, first, second) == [second]


def test_other_images_cannot_be_listed(client, gray):
    upload_id(client, gray)
    assert client.get("/api/images").status_code == 405


def test_unused_images_are_dropped_first(client, monkeypatch, gray):
    first, second = upload_id(client, gray), upload_id(client, gray)
    size = main.store.get(second).memory
    monkeypatch.setattr(main.store, "_limit", round(2.5 * size))
    client.get(f"/api/images/{first}/view")
    third = upload_id(client, gray)
    assert available(client, first, second, third) == [first, third]


def test_images_that_a_request_waits_for_are_dropped_last(client, monkeypatch, gray):
    first, second, third = (upload_id(client, gray) for _ in range(3))
    store = main.store
    monkeypatch.setattr(store, "_limit", round(3.5 * store.get(third).memory))
    with store.hold([first]), store.hold([first, second], restored=True), store.hold([third]):
        fourth, fifth = upload_id(client, gray), upload_id(client, gray)
        assert available(client, first, second, third, fourth, fifth) == [first, second, fifth]
        with store.hold([fifth]):
            sixth = upload_id(client, gray)
            assert available(client, first, second, fifth, sixth) == [first, second, sixth]
            # New results do not push out restored images, but there is a limit.
            monkeypatch.setattr(store, "_limit", 1)
            seventh = upload_id(client, gray)
            assert available(client, first, second, fifth, sixth, seventh) == [seventh]
    monkeypatch.setattr(store, "_limit", round(3.5 * store.get(seventh).memory))
    assert not store._waiting and not store._restored
    more = [upload_id(client, gray) for _ in range(3)]
    assert available(client, seventh, *more) == more


def test_previews_count_as_memory(client, monkeypatch):
    noise = np.random.default_rng(1).integers(0, 255, (500, 700), np.uint8)
    first, second = upload_id(client, noise), upload_id(client, noise)
    image = main.store.get(second)
    before = image.memory
    assert before > image.pixels.nbytes
    monkeypatch.setattr(main.store, "_limit", 2 * before)
    assert client.get(f"/api/images/{second}/view?size=4096").status_code == 200
    assert image.memory > before
    assert available(client, first, second) == [second]


def test_the_number_of_steps_is_limited(client):
    step = {"image_ids": ["0" * 32], "sample": "coins"}
    for count, status in (main.MAX_STEPS, 204), (main.MAX_STEPS + 1, 422):
        form = {"history": json.dumps({"steps": [step] * count})}
        assert client.post("/api/restore", data=form).status_code == status


# --- Restoring images on another copy of the server --------------------------


@pytest.fixture
def switch_server(monkeypatch):
    """Continue on a copy of the server that has seen none of the images."""
    return lambda: monkeypatch.setattr(main, "store", ImageStore(main.MEMORY_LIMIT))


def as_form(steps):
    return json.dumps({"steps": steps})


def test_a_result_is_restored_from_its_steps(client, color, gray, switch_server):
    photo, other = png(color), png(gray)
    photo_id = upload(client, photo, "a.png").json()["id"]
    other_id = upload(client, other, "b.png").json()["id"]
    blur = {"operation": "gaussian_filter", "image_id": photo_id, "params": {"size": 9}}
    blur_id = first_id(process(client, blur))
    add = {"operation": "add", "image_id": blur_id, "second_image_id": other_id}
    add_response = process(client, add)
    add_id = first_id(add_response)
    address = f"/api/images/{add_id}"
    before = client.get(f"{address}/view").content
    histogram = client.get(f"{address}/histogram").json()

    history = [
        {"image_ids": [photo_id]},
        {"image_ids": [blur_id], "process": blur},
        {"image_ids": [other_id]},
        {"image_ids": [add_id], "process": add},
    ]
    form = {
        "data": {"history": as_form(history)},
        "files": [("files", ("a.png", photo)), ("files", ("b.png", other))],
    }
    switch_server()
    assert client.get(f"{address}/view").status_code == 410
    assert client.post(f"{address}/view", **form).content == before
    assert client.get(f"{address}/view").content == before

    switch_server()
    assert client.post(f"{address}/histogram", **form).json() == histogram
    switch_server()
    saved = client.post(f"{address}/download?format=bmp", **form)
    assert "a-gaussian" in saved.headers["content-disposition"]

    switch_server()
    assert process(client, add).status_code == 410
    form["data"]["request"] = json.dumps(add)
    again = client.post("/api/process", **form).json()["outputs"][0]["image"]
    first = add_response.json()["outputs"][0]["image"]
    assert again["id"] != first["id"]
    assert again | {"id": ""} == first | {"id": ""}


def test_all_results_of_a_step_are_restored(client, switch_server):
    sample_id = client.post("/api/samples/coffee").json()["id"]
    request = {"operation": "rgb_channels", "image_id": sample_id}
    ids = [item["image"]["id"] for item in process(client, request).json()["outputs"]]
    views = [client.get(f"/api/images/{image_id}/view").content for image_id in ids]
    history = [
        {"image_ids": [sample_id], "sample": "coffee"},
        {"image_ids": ids, "process": request},
    ]
    switch_server()
    response = client.post("/api/restore", data={"history": as_form(history)})
    assert response.status_code == 204
    assert views == [client.get(f"/api/images/{image_id}/view").content for image_id in ids]


@pytest.mark.parametrize(
    ("history", "status"),
    [
        ([{"image_ids": ["0" * 32]}], 422),
        ([{"image_ids": ["not an id"], "sample": "coffee"}], 422),
        ([{"image_ids": ["0" * 32], "sample": "../main"}], 404),
        (
            [
                {
                    "image_ids": ["1" * 32],
                    "process": {"operation": "not", "image_id": "0" * 32},
                }
            ],
            410,
        ),
    ],
)
def test_incomplete_history(client, history, status):
    response = client.post("/api/restore", data={"history": as_form(history)})
    assert response.status_code == status


def test_large_images_are_sent_in_pieces(client):
    """Vercel refuses a response over 4.5 MB unless it is sent in pieces."""
    noise = np.random.default_rng(9).integers(0, 256, (1500, 1500, 3), dtype=np.uint8)
    response = client.get(f"/api/images/{upload_id(client, noise)}/view")
    assert len(response.content) > 4_500_000
    assert "content-length" not in response.headers
    assert np.array_equal(decode(response), noise)
