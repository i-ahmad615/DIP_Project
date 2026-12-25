"""Everybody can only reach their own images, also when they know the id of another one."""

import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import main
from app.accounts import Accounts
from app.database import LocalDatabase

from .conftest import png
from .test_accounts import address

PASSWORD = "secret 11"


@pytest.fixture
def accounts(client, tmp_path, monkeypatch) -> Accounts:
    accounts = Accounts(LocalDatabase(tmp_path / "accounts.db"), PASSWORD)
    monkeypatch.setattr(main, "accounts", accounts)
    monkeypatch.setattr(main, "activity", None)
    admin = accounts.sign_in("admin", PASSWORD)
    for name in "anna", "ben":
        accounts.add(admin, name, address(name), PASSWORD, False)
    return accounts


def enter(name) -> TestClient:
    browser = TestClient(main.app)
    details = {"email": address(name), "password": PASSWORD}
    assert browser.post("/api/session", json=details).status_code == 200
    return browser


@pytest.fixture
def anna(accounts) -> TestClient:
    return enter("anna")


@pytest.fixture
def ben(accounts) -> TestClient:
    return enter("ben")


def upload(browser, image) -> str:
    return browser.post("/api/images", files={"file": ("a.png", png(image))}).json()["id"]


def ask(browser, path, **request):
    return browser.post(path, data={"request": json.dumps(request)})


def restore(browser, *steps, files=()):
    form = {"history": json.dumps({"steps": steps})}
    return browser.post("/api/restore", data=form, files=[("files", file) for file in files])


def test_deleting_an_account_deletes_its_images(anna, ben, color):
    hers, his = [upload(anna, color) for _ in range(3)], upload(ben, color)
    before = len(main.store._images)
    assert anna.post("/api/account/delete", json={"password": PASSWORD}).status_code == 204
    left = [image_id for _, image_id in main.store._images]
    assert len(left) == before - 3 and not set(hers) & set(left)
    assert ben.get(f"/api/images/{his}/view").status_code == 200


def test_images_of_others_do_not_exist(anna, ben, color):
    hers, his = upload(anna, color), upload(ben, color)
    for what in "view", "view?size=160", "histogram", "download":
        address = f"/api/images/{hers}/{what}"
        assert anna.get(address).status_code == 200
        refused = ben.get(address)
        assert refused.status_code == 410
        # The same answer as for an id that nobody has.
        assert refused.content == ben.get(address.replace(hers, "0" * 32)).content
    for path in "/api/process", "/api/explain":
        assert ask(anna, path, operation="grayscale", image_id=hers).status_code == 200
        assert ask(ben, path, operation="grayscale", image_id=hers).status_code == 410
        both = {"operation": "add", "image_id": his, "second_image_id": hers}
        assert ask(ben, path, **both).status_code == 410


def test_administrators_are_no_exception(anna, color):
    assert enter("admin").get(f"/api/images/{upload(anna, color)}/view").status_code == 410


def test_the_same_person_can_use_two_browsers(anna, color):
    assert enter("anna").get(f"/api/images/{upload(anna, color)}/view").status_code == 200


def test_others_cannot_delete_an_image(anna, ben, color):
    image_id = upload(anna, color)
    ben.delete(f"/api/images/{image_id}")
    assert anna.get(f"/api/images/{image_id}/view").status_code == 200
    anna.delete(f"/api/images/{image_id}")
    assert anna.get(f"/api/images/{image_id}/view").status_code == 410


def test_others_cannot_replace_an_image(anna, ben, color):
    image_id, his = upload(anna, color), upload(ben, 255 - color)
    before = anna.get(f"/api/images/{image_id}/view").content
    split = {"operation": "rgb_channels", "image_id": his}
    assert restore(ben, {"image_ids": [image_id], "sample": "coins"}).status_code == 204
    assert restore(ben, {"image_ids": ["2" * 32, image_id], "process": split}).status_code == 204
    assert anna.get(f"/api/images/{image_id}/view").content == before
    assert ben.get(f"/api/images/{image_id}/view").content != before


def test_the_last_explained_result_is_not_for_others(anna, ben, color):
    """The server keeps it. Ben has an image with the same id, and asks the same question."""
    image_id = upload(anna, color)
    question = {"operation": "not", "image_id": image_id, "with_picture": True, "x": 3, "y": 3}
    hers = ask(anna, "/api/explain", **question).json()
    black = ("b.png", png(np.zeros_like(color)))
    assert restore(ben, {"image_ids": [image_id]}, files=[black]).status_code == 204
    his = ask(ben, "/api/explain", **question).json()
    assert his["picture"] != hers["picture"]
    assert ask(anna, "/api/explain", **question).json() == hers


def test_the_browser_keeps_images_for_one_login_only(anna, color):
    response = anna.get(f"/api/images/{upload(anna, color)}/view")
    assert response.headers["cache-control"].startswith("private")
    assert "cookie" in response.headers["vary"].lower()


@pytest.mark.parametrize("number", [0, -1, 2**63, 10**30, 10**400], ids=range(5))
def test_impossible_user_numbers(accounts, number):
    admin = enter("admin")
    assert admin.delete(f"/api/users/{number}").status_code == 422
    assert admin.patch(f"/api/users/{number}", json={"admin": True}).status_code == 422
