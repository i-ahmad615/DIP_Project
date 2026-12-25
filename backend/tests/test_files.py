"""Vercel has to deliver the files of the interface, not this server.

Otherwise pages wait until the server has started, and browsers keep showing an old page
after an update: Vercel gives all files the same date, and this server compares the date.
"""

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
