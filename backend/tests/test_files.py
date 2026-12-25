"""Vercel has to deliver the files of the interface, not this server.

Otherwise pages wait until the server has started, and browsers keep showing an old page
after an update: Vercel gives all files the same date, and this server compares the date.
"""

import json
import re
from pathlib import Path

from fastapi.staticfiles import StaticFiles
from starlette.routing import Mount

from app import main


def test_vercel_can_find_the_files():
    mounts = {route.path: route.app for route in main.app.routes if isinstance(route, Mount)}
    assert type(mounts["/start"]) is StaticFiles
    assert type(mounts[""]) is StaticFiles


def test_the_sign_in_check_stands_in_front_of_the_api_only():
    assert main.app.user_middleware == []
    assert len(main.api.user_middleware) == 1


# The addresses of the pages

BROWSER = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
ROOT = Path(main.__file__).resolve().parents[2]


def test_every_page_has_an_address(client):
    index = client.get("/", headers=BROWSER)
    assert index.status_code == 200 and '<div id="root">' in index.text
    for page in main.PAGES:
        for address in page, f"{page}/", f"{page}?from=somewhere":
            answer = client.get(address, headers=BROWSER)
            assert (answer.status_code, answer.text) == (200, index.text), address
            assert answer.headers["cache-control"] == "no-store"


def test_an_unknown_address_shows_the_interface_as_not_found(client):
    index = client.get("/", headers=BROWSER).text
    for address in "/nothing", "/about/more", "/some/deep/page", "/About", "/assets/none.js":
        answer = client.get(address, headers=BROWSER)
        assert (answer.status_code, answer.text) == (404, index), address
        assert answer.headers["cache-control"] == "no-store"


def test_visitors_that_accept_anything_get_the_page_too(client):
    index = client.get("/", headers=BROWSER).text
    for address, status in ("/nothing", 404), ("/some/deep/page", 404), ("/about/", 200):
        answer = client.get(address, headers={"Accept": "*/*"})
        assert (answer.status_code, answer.text) == (status, index), address
    for address, accept in ("/api/none", "*/*"), ("/nothing", "application/json"):
        answer = client.get(address, headers={"Accept": accept})
        assert answer.headers["content-type"] == "application/json", address


def test_a_missing_file_is_not_answered_with_a_page(client):
    for address in "/assets/none.js", "/start/none.webp", "/robots.txt":
        answer = client.get(address)
        assert answer.status_code == 404 and answer.json() == {"detail": "Not Found"}
        assert answer.headers["cache-control"] == "no-store"
    assert client.get("/api/none", headers=BROWSER).status_code != 200


def test_all_lists_of_the_addresses_are_the_same():
    rewrite, = json.loads((ROOT / "backend/vercel.json").read_text())["rewrites"]
    names = re.fullmatch(r"/\(([a-z|-]+)\)", rewrite["source"])[1].split("|")
    assert {f"/{name}" for name in names} == set(main.PAGES)
    assert rewrite["destination"] == "/index.html"
    interface = (ROOT / "frontend/src/address.ts").read_text()
    paths = re.findall(r"path: '(/[a-z-]*)'", interface)
    assert len(paths) == len(set(paths)) and set(paths) == {"/", *main.PAGES}


def test_the_first_address_of_the_site_leads_to_the_new_one():
    redirect, = json.loads((ROOT / "backend/vercel.json").read_text())["redirects"]
    first, = redirect["has"]
    assert first["type"] == "host"
    # Without a check of the host, the new address would lead to itself, without an end.
    assert not re.fullmatch(first["value"], redirect["destination"].split("/")[2])
    assert redirect["destination"].removesuffix("/:path") in (ROOT / "README.md").read_text()
    # Pages that are open at the first address still get their data and files from there.
    pattern = redirect["source"].replace(":path", "")
    for path in "/", "/login", "/how-it-works", "/no-such-page":
        assert re.fullmatch(pattern, path), path
    for path in "/api/session", "/assets/index.js":
        assert not re.fullmatch(pattern, path), path
