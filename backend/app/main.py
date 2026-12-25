"""HTTP routes. The browser talks to the image code only through this file."""

from __future__ import annotations

import base64
import logging
import mimetypes
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote

import cv2
from fastapi import (
    Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile,
)  # fmt: skip
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, Json

from . import explain, imaging, mail
from .accounts import (
    LIFETIME, AccountError, Accounts, Attempts, User, check_password, fingerprint,
    from_environment,
)  # fmt: skip
from .catalog import SAMPLES, START_DIR
from .codes import Codes
from .database import Unavailable, request_token
from .operations import OPERATIONS, OperationError, Result
from .store import ImageStore, NewImage, StoredImage

APP_DIR = Path(__file__).resolve().parent
SAMPLES_DIR = APP_DIR / "samples"
STATIC_DIR = APP_DIR / "static"

# Images never change once stored, so the browser may keep them.
CACHE = {"Cache-Control": "private, max-age=86400, immutable"}

# Windows can report the wrong type for these files, and the page then stays blank.
for suffix, media_type in {
    ".js": "text/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
}.items():
    mimetypes.add_type(media_type, suffix)

# Vercel refuses requests over 4.5 MB, and its servers have 2 GB of memory.
ON_VERCEL = "VERCEL" in os.environ
MAX_REQUEST_FILES = 4_300_000 if ON_VERCEL else None
MEMORY_LIMIT = (512 if ON_VERCEL else 1024) * 1024 * 1024

# Previews that are sent along with new images. The interface uses the same size.
PREVIEW_SIZE = 1600
MAX_PREVIEW_BYTES = 2_000_000
EXPLAIN_SIZE = 800

TITLE = "Digital Image Enhancement and Analysis System"
app = FastAPI(title=TITLE, openapi_url=None)
# A separate application, so that the sign-in check stands in front of "/api" only.
# Vercel delivers the files of the interface itself, without waiting for this server,
# but not when a middleware of the same application stands in front of them.
api = FastAPI(title=TITLE)
app.mount("/api", api)
store = ImageStore(MEMORY_LIMIT)
accounts = from_environment()
attempts = Attempts()
codes = Codes()
log = logging.getLogger(__name__)

COOKIE = "session"
# These answer before sign-in. They also wake the server up for the first image.
OPEN_PATHS = {
    "/api/session", "/api/limits",
    "/api/signup", "/api/signup/confirm", "/api/reset", "/api/reset/confirm",
}  # fmt: skip


@api.middleware("http")
async def require_sign_in(request: Request, call_next):
    request_token.set(request.headers.get("x-vercel-oidc-token"))
    path = request.url.path
    if accounts and path not in OPEN_PATHS:
        try:
            user = await run_in_threadpool(accounts.user_of, request.cookies.get(COOKIE))
        except (AccountError, Unavailable) as error:
            return no_accounts(request, error)
        if user is None:
            return JSONResponse({"detail": "Sign in to continue."}, 401)
        request.state.user = user
    return await call_next(request)


@api.exception_handler(AccountError)
@api.exception_handler(Unavailable)
def no_accounts(request: Request, error: AccountError | Unavailable) -> JSONResponse:
    if isinstance(error, AccountError):
        return JSONResponse({"detail": str(error)}, error.status)
    log.error("%s", error)
    message = "The accounts cannot be reached right now. Try again in a moment."
    return JSONResponse({"detail": message}, 503)


class ProcessRequest(BaseModel):
    operation: str
    image_id: str
    second_image_id: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class ExplainRequest(ProcessRequest):
    """Which pixel of a result to explain. Without a place, a lively one is chosen."""

    x: int | None = None
    y: int | None = None
    on_result: bool = False
    channel: Literal["red", "green", "blue"] = "red"
    with_picture: bool = False


class Step(BaseModel):
    """Where some images came from: a sample, a technique, or else an uploaded file."""

    image_ids: list[Annotated[str, Field(pattern="^[0-9a-f]{32}$")]]
    sample: str | None = None
    process: ProcessRequest | None = None


class History(BaseModel):
    steps: list[Step]


def restore(
    history: Annotated[Json[History] | None, Form()] = None,
    files: Annotated[list[UploadFile] | None, File()] = None,
) -> None:
    """Make images again that this server does not have.

    Online, several copies of the server can run, each with its own memory. When
    a copy is asked about an image it does not know, it answers with status 410.
    The browser then repeats the request with the steps that led to the image,
    oldest first, and the files for the steps that were uploads.
    """
    uploads = iter(files or [])
    for step in history.steps if history else []:
        file = None if step.sample or step.process else next(uploads, None)
        if all(store.get(image_id) for image_id in step.image_ids):
            continue
        if step.process:
            images = _run(step.process).images
        elif step.sample:
            images = [_read_upload(f"{step.sample}.png", _read_sample(step.sample))]
        elif file:
            images = [_read_file(file)]
        else:
            raise HTTPException(422, "A file is missing from the request.")
        store.add_all(images, step.image_ids)


class SignIn(BaseModel):
    username: Annotated[str, Field(max_length=200)]
    password: Annotated[str, Field(max_length=1000)]


class NewUser(SignIn):
    admin: bool = False


class SignUp(BaseModel):
    username: Annotated[str, Field(max_length=200)]
    email: Annotated[str, Field(max_length=200)]


class Reset(BaseModel):
    username: Annotated[str, Field(max_length=200)]


class Confirmation(BaseModel):
    ticket: Annotated[str, Field(max_length=2000)]
    code: Annotated[str, Field(max_length=20)]
    password: Annotated[str, Field(max_length=1000)]


class UserChange(BaseModel):
    password: Annotated[str | None, Field(max_length=1000)] = None
    admin: bool | None = None


def _used_accounts() -> Accounts:
    if accounts is None:
        raise HTTPException(404, "This server is used without accounts.")
    return accounts


def _address(request: Request) -> str:
    """The network address of the person asking."""
    address = request.headers.get("x-real-ip") if ON_VERCEL else None
    return address or (request.client.host if request.client else "")


def _start_session(response: Response, user: User) -> None:
    response.set_cookie(
        COOKIE,
        accounts.new_token(user),
        max_age=LIFETIME,
        httponly=True,
        samesite="lax",
        secure=ON_VERCEL,
    )


@api.get("/session")
def current_session(request: Request) -> dict:
    """Who is signed in, whether accounts are used at all, and whether codes can be sent."""
    if accounts is None:
        return {"accounts": False, "emails": False, "user": None}
    accounts.prepare()
    user = accounts.user_of(request.cookies.get(COOKIE))
    return {"accounts": True, "emails": mail.is_set_up(), "user": user and user.describe()}


@api.post("/session")
def sign_in(request: Request, response: Response, details: SignIn) -> dict:
    address = _address(request)
    attempts.check(address, details.username)
    user = _used_accounts().sign_in(details.username, details.password)
    if user is None:
        attempts.failed(address, details.username)
        raise HTTPException(403, "The roll number, email, or password is not correct.")
    _start_session(response, user)
    return user.describe()


@api.delete("/session", status_code=204)
def sign_out() -> Response:
    response = Response(status_code=204)
    response.delete_cookie(COOKIE)
    return response


@api.post("/signup", status_code=202)
def sign_up(request: Request, details: SignUp) -> dict[str, str]:
    """Send a code to the email address. The account is added when the code comes back."""
    people = _used_accounts()
    roll, email = people.check_new(details.username, details.email)
    person = {"username": roll, "email": email}
    ticket = codes.send(people.key(), "signup", email, _address(request), person)
    return {"ticket": ticket, "username": roll}


@api.post("/signup/confirm", status_code=201)
def finish_sign_up(response: Response, details: Confirmation) -> dict:
    people = _used_accounts()
    check_password(details.password)
    person = codes.check(people.key(), "signup", details.ticket, details.code)
    user = people.join(person["username"], person["email"], details.password)
    _start_session(response, user)
    return user.describe()


@api.post("/reset", status_code=202)
def reset_password(request: Request, details: Reset) -> dict[str, str]:
    """Send a code to somebody who forgot the password."""
    people = _used_accounts()
    user = people.find(details.username)
    if user is None:
        raise HTTPException(404, "There is no account with this roll number or email address.")
    if user.email is None:
        raise HTTPException(409, "This account has no email address. Contact the admin.")
    person = {"id": user.id, "state": fingerprint(user)}
    ticket = codes.send(people.key(), "reset", user.email, _address(request), person)
    return {"ticket": ticket, "username": user.username}


@api.post("/reset/confirm")
def finish_reset(response: Response, details: Confirmation) -> dict:
    people = _used_accounts()
    check_password(details.password)
    person = codes.check(people.key(), "reset", details.ticket, details.code)
    user = people.renew(person["id"], person["state"], details.password)
    _start_session(response, user)
    return user.describe()


def administrator(request: Request) -> User:
    """The person asking, who must be allowed to manage users."""
    user = getattr(request.state, "user", None)
    if user is None or not user.admin:
        raise HTTPException(403, "Only administrators can manage users.")
    return user


Administrator = Annotated[User, Depends(administrator)]


@api.get("/users")
def list_users(actor: Administrator) -> list[dict]:
    return [user.describe() for user in accounts.all(actor)]


@api.post("/users", status_code=201)
def add_user(actor: Administrator, details: NewUser) -> dict:
    return accounts.add(actor, details.username, details.password, details.admin).describe()


@api.patch("/users/{user_id}")
def change_user(
    actor: Administrator, response: Response, user_id: int, change: UserChange
) -> dict:
    user = accounts.update(actor, user_id, change.password, change.admin)
    if user.id == actor.id:
        # A new password ends all sessions of the user, except for this one.
        _start_session(response, user)
    return user.describe()


@api.delete("/users/{user_id}", status_code=204)
def delete_user(actor: Administrator, user_id: int) -> None:
    accounts.remove(actor, user_id)


def _find(image_id: str) -> StoredImage:
    image = store.get(image_id)
    if image is None:
        raise HTTPException(
            410, "This image is no longer in memory. Upload it again to continue."
        )
    return image


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")


def _base_name(image: StoredImage) -> str:
    """File name without extension. Results are stored without one."""
    name = Path(image.name).stem if image.file else image.name
    return name[-120:] or "image"


def _read_upload(name: str, data: bytes) -> NewImage:
    try:
        pixels, info = imaging.read_image(data)
    except imaging.ImageError as error:
        raise HTTPException(422, str(error)) from error
    return name, pixels, info


def _read_file(file: UploadFile) -> NewImage:
    # Read one byte past the limit so an oversized file is noticed but not loaded.
    data = file.file.read(imaging.MAX_UPLOAD_BYTES + 1)
    return _read_upload(Path(file.filename or "image").name, data)


def _send(data: bytes, media_type: str, headers: dict[str, str]) -> StreamingResponse:
    """Send in pieces, because Vercel refuses larger responses sent as a whole."""
    size = 256 * 1024
    pieces = (data[start : start + size] for start in range(0, len(data), size))
    return StreamingResponse(pieces, media_type=media_type, headers=headers)


def _as_url(data: bytes, media_type: str) -> str:
    return f"data:{media_type};base64,{base64.b64encode(data).decode()}"


def _present(images: list[StoredImage]) -> list[dict]:
    """Describe new images together with what the screen shows of them.

    The preview and histogram are sent along, because a separate request for them
    could reach a copy of the server that does not have the image. Previews that
    would make the response too large are left out. The browser then asks for them.
    """
    described = []
    left = MAX_PREVIEW_BYTES
    for image in images:
        data, media_type = image.preview(PREVIEW_SIZE)
        preview = None
        if len(data) <= left:
            left -= len(data)
            preview = _as_url(data, media_type)
        histogram = imaging.histogram(image.pixels)
        described.append({**image.describe(), "histogram": histogram, "preview": preview})
    return described


@api.get("/limits")
def limits() -> dict[str, int | None]:
    """The most bytes of files that one request may carry."""
    return {"request_files": MAX_REQUEST_FILES}


@api.post("/samples/{sample_id}", status_code=201)
def open_sample(sample_id: str) -> dict:
    image = _read_upload(f"{sample_id}.png", _read_sample(sample_id))
    return _present(store.add_all([image]))[0]


def _read_sample(sample_id: str) -> bytes:
    if sample_id not in SAMPLES:
        raise HTTPException(404, "There is no such sample image.")
    return (SAMPLES_DIR / f"{sample_id}.png").read_bytes()


@api.post("/images", status_code=201)
def upload_image(file: UploadFile) -> dict:
    return _present(store.add_all([_read_file(file)]))[0]


@api.post("/restore", status_code=204, dependencies=[Depends(restore)])
def restore_images() -> None:
    """Only restore, for when the files are too large for a single request."""


@api.delete("/images/{image_id}", status_code=204)
def delete_image(image_id: str) -> None:
    store.remove(image_id)


@api.get("/images/{image_id}/view")
@api.post("/images/{image_id}/view", dependencies=[Depends(restore)])
def view_image(
    image_id: str, size: Annotated[int | None, Query(ge=32, le=4096)] = None
) -> Response:
    """All pixels exactly as they are, or a light preview when a size is given."""
    image = _find(image_id)
    try:
        if size is None:
            data, media_type = imaging.encode(image.pixels, "png"), "image/png"
        else:
            data, media_type = image.preview(size)
    except imaging.ImageError as error:
        raise HTTPException(422, str(error)) from error
    return _send(data, media_type, CACHE)


@api.get("/images/{image_id}/histogram")
@api.post("/images/{image_id}/histogram", dependencies=[Depends(restore)])
def image_histogram(image_id: str) -> dict[str, list[int]]:
    return imaging.histogram(_find(image_id).pixels)


@api.get("/images/{image_id}/download")
@api.post("/images/{image_id}/download", dependencies=[Depends(restore)])
def download_image(
    image_id: str,
    format: str = "png",
    quality: Annotated[int, Query(ge=1, le=100)] = 95,
) -> Response:
    image = _find(image_id)
    try:
        data = imaging.encode(image.pixels, format, quality)
    except imaging.ImageError as error:
        raise HTTPException(422, str(error)) from error
    extension, media_type = imaging.SAVE_FORMATS[format]
    filename = quote(f"{_base_name(image)}{extension}", safe="")
    disposition = f"attachment; filename*=UTF-8''{filename}"
    return _send(data, media_type, {"Content-Disposition": disposition})


@dataclass(frozen=True)
class Run:
    result: Result
    images: list[NewImage]
    labels: list[str]
    notes: list[str]
    params: dict[str, Any]
    elapsed_ms: float


def _run(request: ProcessRequest) -> Run:
    operation = OPERATIONS.get(request.operation)
    if operation is None:
        raise HTTPException(404, "There is no such technique.")
    image = _find(request.image_id)

    try:
        params = operation.read_params(request.params)
        arguments = dict(params)
        if operation.needs_second(params):
            if request.second_image_id is None:
                raise OperationError(f"{operation.name} needs a second image.")
            arguments["second"] = _find(request.second_image_id).pixels
        started = time.perf_counter()
        result = operation.run(image.pixels, **arguments)
        elapsed = (time.perf_counter() - started) * 1000
    except OperationError as error:
        raise HTTPException(422, str(error)) from error
    except (cv2.error, MemoryError) as error:
        raise HTTPException(
            500, f"{operation.name} could not process this image."
        ) from error

    base = _base_name(image)
    return Run(
        result=result,
        images=[
            (f"{base}-{_slug(label)}", pixels, None) for label, pixels in result.images
        ],
        labels=[label for label, _ in result.images],
        notes=result.notes,
        params=params,
        elapsed_ms=round(elapsed, 1),
    )


@api.post("/process", dependencies=[Depends(restore)])
def process(request: Annotated[Json[ProcessRequest], Form()]) -> dict:
    run = _run(request)
    images = _present(store.add_all(run.images))
    return {
        "outputs": [
            {"label": label, "image": image}
            for label, image in zip(run.labels, images)
        ],
        "notes": run.notes,
        "params": run.params,
        "elapsed_ms": run.elapsed_ms,
    }


# The last result that was explained, so that moving to another pixel is quick.
_explained: tuple[str, Run] | None = None


@api.post("/explain", dependencies=[Depends(restore)])
def explain_pixels(request: Annotated[Json[ExplainRequest], Form()]) -> dict:
    """Work out a few pixels of a result step by step, without keeping the result."""
    global _explained
    key = request.model_dump_json(
        include={"operation", "image_id", "second_image_id", "params"}
    )
    last = _explained
    run = last[1] if last and last[0] == key else _run(request)
    _explained = key, run

    second = store.get(request.second_image_id) if request.second_image_id else None
    figure = explain.explain(
        request.operation,
        run.params,
        _find(request.image_id).pixels,
        second.pixels if second else None,
        run.result,
        x=request.x,
        y=request.y,
        on_result=request.on_result,
        channel=request.channel,
    )
    picture = None
    if request.with_picture:
        shown = run.result.images[0][1]
        if request.operation == "rgb_channels":
            shown = run.result.images[list(explain.CHANNELS).index(request.channel)][1]
        picture = _as_url(*imaging.preview(shown, EXPLAIN_SIZE))
    return {**figure, "params": run.params, "picture": picture}


# Vercel finds these folders when it builds the site, and delivers the files itself. It does
# so only for StaticFiles itself, not for a class based on it, and without a middleware.
app.mount("/start", StaticFiles(directory=START_DIR), name="start")

# The built interface. Added last so that it does not hide the other routes.
if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="interface")
