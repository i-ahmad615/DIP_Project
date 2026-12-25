"""Browsers must notice a new version of the interface."""

import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import main

OLD, NEW = "<p>old page</p>", "<p>new page</p>"


@pytest.fixture
def publish(tmp_path):
    """Write a version of the page the way Vercel does, always with the same date."""

    def write(text, name="index.html"):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
        os.utime(path, (1_540_000_000, 1_540_000_000))

    return write


@pytest.fixture
def browser(tmp_path):
    app = FastAPI()
    app.mount("/", main.Files(directory=tmp_path, html=True))
    return TestClient(app)


def remembered(response):
    """What a browser sends along when it has a copy of the page."""
    return {
        "If-None-Match": response.headers["etag"],
        "If-Modified-Since": response.headers["last-modified"],
    }


def test_new_page_with_same_size_and_date_is_sent(publish, browser):
    publish(OLD)
    first = browser.get("/")
    publish(NEW)
    second = browser.get("/", headers=remembered(first))
    assert len(OLD) == len(NEW)
    assert (second.status_code, second.text) == (200, NEW)


def test_unchanged_page_is_not_sent_again(publish, browser):
    publish(OLD)
    first = browser.get("/")
    second = browser.get("/", headers=remembered(first))
    assert (second.status_code, second.content) == (304, b"")
    assert second.headers["etag"] == first.headers["etag"]


def test_weak_and_several_tags_are_understood(publish, browser):
    publish(OLD)
    etag = browser.get("/").headers["etag"]
    again = browser.get("/", headers={"If-None-Match": f'"other", W/{etag}'})
    assert again.status_code == 304


def test_only_files_with_changing_names_are_kept_without_asking(publish, browser):
    publish(OLD)
    publish("x", "assets/index-1.js")
    assert browser.get("/").headers["cache-control"] == "no-cache"
    assert "immutable" in browser.get("/assets/index-1.js").headers["cache-control"]


def test_nothing_stands_in_front_of_the_interface():
    """Otherwise Vercel leaves the files to this server, and pages wait until it has started."""
    assert main.app.user_middleware == []
    assert main.api.user_middleware != []
