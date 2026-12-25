"""HTTP routes. The browser talks to the image code only through this file."""

from __future__ import annotations

import base64
import logging
import mimetypes
import os
import re
import sqlite3
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote

import cv2
from fastapi import (
    BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Path as InPath, Query, Request,
    Response, UploadFile,
)  # fmt: skip
from fastapi.concurrency import run_in_threadpool
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, Json
from starlette.exceptions import HTTPException as AnyHTTPException

from . import activity as activity_log
from . import explain, imaging, mail, maintenance, sessions, shared
from .accounts import (
    AccountError, Accounts, Attempts, User, check_email, check_name, check_password,
    from_environment, label,
)  # fmt: skip
from .catalog import SAMPLES, START_DIR
from .codes import WRONG, Codes, EmailFailed
from .database import Unavailable, request_token
from .limits import Limit
from .maintenance import Closed
from .operations import OPERATIONS, Operation, OperationError, Result
from .passwords import matches
from .robots import PUZZLES, Robots
from .sessions import Session
from .store import ImageStore, NewImage, StoredImage
from .work import MEGABYTE, Room, TooMuch, Workshop, person

APP_DIR = Path(__file__).resolve().parent
SAMPLES_DIR = APP_DIR / "samples"
STATIC_DIR = APP_DIR / "static"

# Images never change once stored, so the browser may keep them.
# The browser keeps images only for the same login, because others may use the same computer.
CACHE = {"Cache-Control": "private, max-age=86400, immutable", "Vary": "Cookie"}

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
MEMORY_LIMIT = (350 if ON_VERCEL else 1024) * MEGABYTE
WORK_MEMORY = 600 * MEGABYTE

# Previews that are sent along with new images. The interface uses the same sizes.
PREVIEW_SIZE = 1600
PREVIEW_SIZES = 160, PREVIEW_SIZE, 4096
MAX_PREVIEW_BYTES = 2_000_000
EXPLAIN_SIZE = 800
# A result that is larger is calculated again for the next pixel, instead of keeping it.
MAX_EXPLAINED_BYTES = 100 * MEGABYTE

# So many steps can be repeated in one request. The interface sends more in several requests.
MAX_STEPS = 40

TITLE = "Digital Image Enhancement and Analysis System"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    if activity:
        await run_in_threadpool(activity.close)


app = FastAPI(title=TITLE, openapi_url=None, lifespan=lifespan)
# A separate application, so that the sign-in check stands in front of "/api" only.
# Vercel delivers the files of the interface itself, without waiting for this server,
# but not when a middleware of the same application stands in front of them.
# The list of all requests at /api/docs helps when working on the project. Online it would
# only help strangers.
HIDDEN = {"openapi_url": None, "docs_url": None, "redoc_url": None} if ON_VERCEL else {}
if ON_VERCEL:
    shared.start()
api = FastAPI(title=TITLE, **HIDDEN)
app.mount("/api", api)
store = ImageStore(MEMORY_LIMIT)
workshop = Workshop(WORK_MEMORY)
restoring = Room(MEMORY_LIMIT)
accounts = from_environment()
activity = activity_log.from_environment() if accounts else None
attempts = Attempts()
blocked = Limit("login-blocked", 1, Attempts.WINDOW)
# Every change of an account is a save, and one person must not use up those of all others.
own_changes = Limit("own-changes", 10, 24 * 60 * 60)
# Some jobs run after every answer. One that always fails must not fill the activity log.
failed_jobs = Limit("failed-jobs", 1, 60 * 60)
codes = Codes()
robots = Robots()
log = logging.getLogger(__name__)

COOKIE = "session"
# These answer before sign-in. They also wake the server up for the first image.
OPEN_PATHS = {
    "/api/session", "/api/status", "/api/limits", "/api/puzzle",
    "/api/signup", "/api/signup/confirm", "/api/reset", "/api/reset/confirm",
}  # fmt: skip


# Nothing the API answers with is a page, so a browser must not treat it like one. The
# headers of the interface are in vercel.json, because Vercel delivers its files itself.
SAFE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
}
NO_PAGE = "default-src 'none'; frame-ancestors 'none'"


@api.middleware("http")
async def protect(request: Request, call_next) -> Response:
    """Asks for sign-in, and adds what belongs to every answer."""
    request_token.set(request.headers.get("x-vercel-oidc-token"))
    request.state.later = later = BackgroundTasks()
    if ON_VERCEL:
        later.add_task(_job, "Checking the shared values", shared.check)
    response = await require_sign_in(request) or await call_next(request)
    for name, value in SAFE_HEADERS.items():
        response.headers[name] = value
    if not response.headers.get("Content-Type", "").startswith("text/html"):
        response.headers["Content-Security-Policy"] = NO_PAGE
    if "Cache-Control" not in response.headers:
        response.headers["Cache-Control"] = "no-store"
    if activity:
        later.add_task(_job, "Saving the activity log", activity.keep)
    if accounts:
        later.add_task(_job, "Deleting images after a logout", store.forget_left)
    response.background = later
    return response


def _job(name: str, work: Callable[[], None]) -> None:
    """Do something after the answer. Nobody sees when it fails, so the activity log tells it.

    The jobs after it are done in any case.
    """
    try:
        work()
    except Exception as error:
        log.exception("%s has failed", name)
        if failed_jobs.take(name):
            _note(None, "job_failed", "Server", name, type(error).__name__)


async def require_sign_in(request: Request) -> Response | None:
    """The answer for somebody who has to sign in first."""
    if accounts is None or request.url.path in OPEN_PATHS:
        return None
    try:
        session = await run_in_threadpool(_session_of, request)
    except (AccountError, Unavailable) as error:
        return no_accounts(request, error)
    except Closed as error:
        return closed(request, error)
    if session is None:
        return JSONResponse({"detail": "Sign in to continue."}, 401)
    request.state.session = session
    request.state.user = session.user
    person.set(str(session.user.id))
    return None


def _session_of(request: Request) -> Session | None:
    session = accounts.session_of(request.cookies.get(COOKIE))
    if session:
        _require_open(session.user)
    return session


def _require_open(user: User | None = None) -> None:
    """While the site is under maintenance, only administrators can go on."""
    if not (user and user.admin) and accounts.maintenance.is_on():
        raise Closed


def _note(
    request: Request | None, kind: str, who: str, target: str = "", detail: str = ""
) -> None:
    """Write something into the activity log. It never stops what the person wanted to do."""
    if activity is None:
        return
    address = _address(request) if request else ""
    agent = request.headers.get("user-agent", "") if request else ""
    try:
        activity.add(kind, who, target, detail, address, agent)
    except (sqlite3.Error, OSError, Unavailable) as error:
        log.error("The activity log cannot be written: %s", type(error).__name__)


def _note_work(request: Request, kind: str, target: str = "", detail: str = "") -> None:
    if user := getattr(request.state, "user", None):
        _note(request, kind, user.label, target, detail)


@api.exception_handler(AccountError)
@api.exception_handler(Unavailable)
def no_accounts(request: Request, error: AccountError | Unavailable) -> JSONResponse:
    if isinstance(error, AccountError):
        return JSONResponse({"detail": str(error)}, error.status)
    log.error("%s", error)
    message = "The accounts cannot be reached right now. Try again in a moment."
    return JSONResponse({"detail": message}, 503)


@api.exception_handler(Closed)
def closed(_: Request, __: Closed) -> JSONResponse:
    # The interface shows its page "Under maintenance" when it sees the second value.
    content = {"detail": maintenance.TEXT, "maintenance": True}
    return JSONResponse(content, 503, {"Retry-After": "300"})


@api.exception_handler(RequestValidationError)
def not_understood(_: Request, error: RequestValidationError) -> JSONResponse:
    """What is wrong, without repeating it. Infinity, for example, cannot be written as JSON."""
    problems = [{key: item[key] for key in ("type", "loc", "msg")} for item in error.errors()]
    if any(item["type"] == "missing" for item in problems):
        # The page only leaves something out when it is still open from before an update.
        message = "This page has been updated. Load it again to continue."
        return JSONResponse({"detail": message, "problems": problems}, 422)
    return JSONResponse({"detail": problems}, 422)


@api.exception_handler(TooMuch)
def too_much(_: Request, error: TooMuch) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, error.status)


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

    image_ids: Annotated[
        list[Annotated[str, Field(pattern="^[0-9a-f]{32}$")]], Field(max_length=3)
    ]
    sample: str | None = None
    process: ProcessRequest | None = None


class History(BaseModel):
    steps: Annotated[list[Step], Field(max_length=MAX_STEPS)]


def restore(
    history: Annotated[Json[History] | None, Form()] = None,
    files: Annotated[list[UploadFile] | None, File()] = None,
) -> Iterator[None]:
    """Make images again that this server does not have.

    Online, several copies of the server can run, each with its own memory. When
    a copy is asked about an image it does not know, it answers with status 410.
    The browser then repeats the request with the steps that led to the image,
    oldest first, and the files for the steps that were uploads.
    """
    steps = history.steps if history else []
    if not steps:
        yield
        return
    uploads = [_read_file(file) for file in files or []]
    ids = {image_id for step in steps for image_id in step.image_ids}
    # Requests take turns, so that they do not push out the images of each other.
    pixels = max([MEGABYTE, *(imaging.count_pixels(data) for _, data in uploads)])
    with restoring.take(3 * pixels * len(ids)), store.hold(ids, restored=True):
        _restore(steps, iter(uploads))
        yield


def _restore(steps: list[Step], uploads: Iterator[tuple[str, bytes]]) -> None:
    for step in steps:
        file = None if step.sample or step.process else next(uploads, None)
        if all(store.get(image_id) for image_id in step.image_ids):
            continue
        if step.process:
            with _working_for(step.process):
                store.add_all(_run(step.process).images, step.image_ids)
            continue
        if step.sample:
            name, data = f"{step.sample}.png", _read_sample(step.sample)
        elif file:
            name, data = file
        else:
            raise HTTPException(422, "A file is missing from the request.")
        with workshop.working(imaging.memory_to_read(data)):
            store.add_all([_decode(name, data)], step.image_ids)


Text = Annotated[str, Field(max_length=200)]
Password = Annotated[str, Field(max_length=1000)]


class SignIn(BaseModel):
    email: Text
    password: Password


class NewUser(SignIn):
    name: Text
    admin: bool = False


class Proof(BaseModel):
    """The solved puzzles of the check "I'm not a robot"."""

    puzzle: Text
    answers: Annotated[
        list[Annotated[int, Field(ge=0, lt=2**53)]], Field(max_length=PUZZLES)
    ]


class SignUp(BaseModel):
    name: Text
    email: Text
    proof: Proof


class Reset(BaseModel):
    email: Text
    proof: Proof


class Confirmation(BaseModel):
    ticket: Annotated[str, Field(max_length=2000)]
    code: Annotated[str, Field(max_length=20)]
    password: Password


class UserChange(BaseModel):
    password: Password | None = None
    admin: bool | None = None
    # Only for accounts that have no address yet.
    email: Text | None = None


class NewName(BaseModel):
    name: Text


class NewPassword(BaseModel):
    current: Password
    password: Password


class MaintenanceChange(BaseModel):
    on: bool


class Goodbye(BaseModel):
    password: Password


def _used_accounts() -> Accounts:
    if accounts is None:
        raise HTTPException(404, "This server is used without accounts.")
    return accounts


def _address(request: Request) -> str:
    """The network address of the person asking."""
    address = request.headers.get("x-real-ip") if ON_VERCEL else None
    return address or (request.client.host if request.client else "")


def _set_cookie(response: Response, user: User, session: Session | None = None) -> None:
    """Start a new session, or go on with this one."""
    left = sessions.IDLE + sessions.REPORT
    if session:
        left = min(left, session.ends() - int(time.time()))
    response.set_cookie(
        COOKIE,
        accounts.new_token(user, session),
        max_age=left,
        httponly=True,
        samesite="strict",
        secure=ON_VERCEL,
    )


@api.get("/session")
def current_session(request: Request, response: Response) -> dict:
    """Who is signed in, and what the login page has to know.

    The interface also asks this while somebody uses the page, which keeps the session.
    """
    if accounts is None:
        return {"accounts": False, "emails": False, "maintenance": False, "user": None}
    accounts.prepare()
    session = accounts.session_of(request.cookies.get(COOKIE))
    answer = {
        "accounts": True,
        "emails": mail.is_set_up(),
        "maintenance": accounts.maintenance.is_on(),
        "user": None,
        "idle_minutes": sessions.IDLE // 60,
        "seconds_left": None,
    }
    if session:
        _set_cookie(response, session.user, session)
        answer["user"] = session.user.describe()
        answer["seconds_left"] = session.ends() - int(time.time())
    return answer


@api.get("/status")
def status() -> dict[str, bool]:
    """For the page "Under maintenance". Unlike /session, this does not keep a session alive."""
    return {"maintenance": accounts is not None and accounts.maintenance.is_on()}


def _take_try(request: Request, email: str) -> None:
    """Count a password as wrong until it turns out to be right."""
    address = _address(request)
    if not attempts.take(address, email):
        if blocked.take((address, email)):
            _note(request, "blocked", accounts.known_as(email))
        raise AccountError("Too many attempts. Wait a few minutes and try again.", 429)


@api.post("/session")
def sign_in(request: Request, response: Response, details: SignIn) -> dict:
    people, email = _used_accounts(), details.email
    _take_try(request, email)
    try:
        user = people.sign_in(email, details.password)
    except (AccountError, Unavailable):
        attempts.passed(_address(request), email)
        raise
    if user is None:
        _note(request, "failed", people.known_as(email))
        text = "The email address or password is not correct."
        if "@" not in email:
            text += " Log in with your LGU email address."
        raise HTTPException(403, text)
    attempts.passed(_address(request), email)
    _require_open(user)
    _set_cookie(response, user)
    _note(request, "login", user.label)
    return user.describe()


@api.delete("/session", status_code=204)
def sign_out(request: Request, idle: bool = False) -> Response:
    """End the session, so that a copy of the cookie is of no use, and delete the images.

    The interface shows the login page without waiting for this.
    """
    response = Response(status_code=204)
    response.delete_cookie(COOKIE)
    try:
        session = accounts and accounts.session_of(request.cookies.get(COOKIE))
    except (AccountError, Unavailable) as error:
        # The cookie is removed in any case.
        log.error("%s", error)
        return response
    if session:
        accounts.end(session)
        person.set(str(session.user.id))
        store.clear()
        _note(request, "idle" if idle else "logout", session.user.label)
    return response


@api.get("/puzzle")
def new_puzzle() -> dict[str, str | int]:
    """For the check "I'm not a robot"."""
    return robots.new_puzzle(_used_accounts().key())


@contextmanager
def _telling_admins(request: Request, person: str) -> Iterator[None]:
    """An email that was given up does not get lost. Administrators see it under "Problems"."""
    try:
        yield
    except EmailFailed as error:
        _note(request, "email_failed", person, error.what, error.why)
        raise


def _require_person(people: Accounts, proof: Proof) -> None:
    if not robots.is_solved(people.key(), proof.puzzle, proof.answers):
        raise AccountError("Tick “I'm not a robot” again.")


@api.post("/signup", status_code=202)
def sign_up(request: Request, details: SignUp) -> dict[str, str]:
    """Send a code to the email address. The account is added when the code comes back.

    The answer is the same when there is an account already. Only the email tells.
    """
    people = _used_accounts()
    _require_open()
    name, email = check_name(details.name), check_email(details.email)
    _require_person(people, details.proof)
    content = {"email": email, "name": name}
    code, ticket = codes.new(people.key(), "signup", content, _address(request))
    taken = people.owner_of(email) is not None
    with _telling_admins(request, label(name, email)):
        if taken:
            codes.explain_taken(email)
        else:
            codes.send("signup", email, code)
    problem = "There is an account already" if taken else ""
    _note(request, "signup_code", label(name, email), detail=problem)
    return {"ticket": ticket}


@api.post("/signup/confirm", status_code=201)
def finish_sign_up(request: Request, response: Response, details: Confirmation) -> dict:
    people = _used_accounts()
    _require_open()
    check_password(details.password)
    with codes.using(people.key(), "signup", details.ticket, details.code) as content:
        user = people.join(content["name"], content["email"], details.password)
    _set_cookie(response, user)
    _note(request, "signup", user.label)
    return user.describe()


@api.post("/reset", status_code=202)
def reset_password(request: Request, details: Reset) -> dict[str, str]:
    """Send a code to somebody who forgot the password.

    The answer is the same, and takes equally long, whether there is an account or not.
    Otherwise everybody could find out who has one. So the rest is done afterwards.
    """
    people = _used_accounts()
    email = check_email(details.email)
    _require_person(people, details.proof)
    code, ticket = codes.new(people.key(), "reset", {"email": email}, _address(request))

    def send() -> None:
        problem = ""
        try:
            if people.find(email):
                with _telling_admins(request, people.known_as(email)):
                    codes.send("reset", email, code)
            else:
                problem = "There is no such account"
        except (AccountError, Unavailable) as error:
            problem = str(error)
        _note(request, "reset_code", people.known_as(email), detail=problem)

    request.state.later.add_task(_job, "Sending an email", send)
    return {"ticket": ticket}


@api.post("/reset/confirm")
def finish_reset(request: Request, response: Response, details: Confirmation) -> dict:
    people = _used_accounts()
    check_password(details.password)
    with codes.using(people.key(), "reset", details.ticket, details.code) as content:
        user = people.renew(content["email"], details.password)
        if user is None:
            raise AccountError(WRONG)
    _set_cookie(response, user)
    _note(request, "reset", user.label)
    return user.describe()


def account_holder(request: Request) -> User:
    """The person asking, whose own account this is about."""
    _used_accounts()
    return request.state.user


Holder = Annotated[User, Depends(account_holder)]


def _confirm(request: Request, user: User, password: str) -> None:
    """Ask for the password again, because a computer can be left without logging out."""
    email = user.email or user.name
    _take_try(request, email)
    if not matches(password, user.password):
        _note(request, "failed", user.label, detail="On the page “My profile”")
        raise AccountError("Your current password is not correct.")
    attempts.passed(_address(request), email)


@contextmanager
def _changing(user: User) -> Iterator[None]:
    key = str(user.id)
    if not own_changes.take(key):
        raise AccountError("You changed your account often today. Try again tomorrow.", 429)
    try:
        yield
    except BaseException:
        own_changes.give_back(key)
        raise


@api.patch("/account")
def change_own_name(
    request: Request, response: Response, user: Holder, details: NewName
) -> dict:
    if check_name(details.name) == user.name:
        return user.describe()
    with _changing(user):
        changed = accounts.change_own(user, name=details.name)
    _set_cookie(response, changed, request.state.session)
    _note(request, "renamed", user.label, changed.name)
    return changed.describe()


@api.post("/account/password")
def change_own_password(
    request: Request, response: Response, user: Holder, details: NewPassword
) -> dict:
    """This ends all sessions of the person, except for this one."""
    _confirm(request, user, details.current)
    with _changing(user):
        changed = accounts.change_own(user, password=details.password)
    _set_cookie(response, changed, request.state.session)
    _note(request, "password_changed", changed.label)
    return changed.describe()


@api.post("/account/delete", status_code=204)
def delete_own_account(request: Request, user: Holder, details: Goodbye) -> Response:
    _confirm(request, user, details.password)
    accounts.close(user)
    accounts.end(request.state.session)
    store.clear()
    _note(request, "account_deleted", user.label)
    response = Response(status_code=204)
    response.delete_cookie(COOKIE)
    return response


def administrator(request: Request) -> User:
    """The person asking, who must be an administrator."""
    user = getattr(request.state, "user", None)
    if user is None or not user.admin:
        raise HTTPException(403, "Only administrators can do this.")
    return user


Administrator = Annotated[User, Depends(administrator)]
# The database has no room for larger numbers.
UserId = Annotated[int, InPath(ge=1, lt=2**63)]


@api.get("/users")
def list_users(actor: Administrator) -> list[dict]:
    return [user.describe() for user in accounts.all(actor)]


@api.post("/users", status_code=201)
def add_user(request: Request, actor: Administrator, details: NewUser) -> dict:
    user = accounts.add(actor, details.name, details.email, details.password, details.admin)
    role = "As an administrator" if user.admin else ""
    _note(request, "user_added", actor.label, user.label, role)
    return user.describe()


@api.patch("/users/{user_id}")
def change_user(
    request: Request,
    actor: Administrator,
    response: Response,
    user_id: UserId,
    change: UserChange,
) -> dict:
    user = accounts.update(actor, user_id, change.password, change.admin, change.email)
    if change.email is not None:
        _note(request, "email_added", actor.label, user.label)
    if change.password is not None:
        _note(request, "password_set", actor.label, user.label)
    if change.admin is not None:
        kind = "made_admin" if user.admin else "made_user"
        _note(request, kind, actor.label, user.label)
    if user.id == actor.id:
        # A new password ends all sessions of the user, except for this one.
        _set_cookie(response, user, request.state.session)
    return user.describe()


@api.delete("/users/{user_id}", status_code=204)
def delete_user(request: Request, actor: Administrator, user_id: UserId) -> None:
    user = accounts.remove(actor, user_id)
    if user:
        _note(request, "user_deleted", actor.label, user.label)


@api.put("/maintenance")
def switch_maintenance(
    request: Request, actor: Administrator, change: MaintenanceChange
) -> dict[str, bool]:
    """Close the site for everybody but administrators, or open it again."""
    if accounts.close_site(actor, change.on):
        _note(request, "closed" if change.on else "opened", actor.label)
    return {"maintenance": change.on}


@api.get("/activity")
def show_activity(
    _: Administrator,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    size: Annotated[int, Query(ge=10, le=100)] = 25,
    group: Literal["logins", "signups", "users", "images", "problems"] | None = None,
    search: Annotated[str, Query(max_length=100)] = "",
) -> dict:
    """One page of the activity log, newest first."""
    with _reaching_the_log():
        return activity.page(page, size, group, search)


@api.delete("/activity", status_code=204)
def clear_activity(request: Request, actor: Administrator) -> None:
    """Delete the whole log. The only entry that is left says who did it."""
    with _reaching_the_log():
        agent = request.headers.get("user-agent", "")
        activity.clear(actor.label, _address(request), agent)


@contextmanager
def _reaching_the_log() -> Iterator[None]:
    try:
        yield
    except Unavailable as error:
        log.error("%s", error)
        text = "The activity log cannot be reached right now. Try again in a moment."
        raise HTTPException(503, text) from error


def _find(image_id: str) -> StoredImage:
    image = store.get(image_id)
    if image is None:
        raise HTTPException(
            410, "This image is no longer in memory. Upload it again to continue."
        )
    return image


@contextmanager
def _working_on(image_id: str, space: int) -> Iterator[StoredImage]:
    """Wait for ``space`` times the memory of an image, and then get it.

    Nothing keeps the pixels of an image while it waits, except for the store. Otherwise
    nobody would count their memory.
    """
    size = space * _find(image_id).pixels.nbytes
    with store.hold([image_id]), workshop.working(size):
        yield _find(image_id)


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")


def _base_name(image: StoredImage) -> str:
    """File name without extension. Results are stored without one."""
    name = Path(image.name).stem if image.file else image.name
    return name[-120:] or "image"


def _decode(name: str, data: bytes) -> NewImage:
    try:
        pixels, info = imaging.read_image(data)
    except imaging.ImageError as error:
        raise HTTPException(422, str(error)) from error
    return name, pixels, info


def _open(name: str, data: bytes) -> dict:
    with workshop.working(imaging.memory_to_read(data)):
        return _present(store.add_all([_decode(name, data)]))[0]


def _read_file(file: UploadFile) -> tuple[str, bytes]:
    # Read one byte past the limit so an oversized file is noticed but not loaded.
    data = file.file.read(imaging.MAX_UPLOAD_BYTES + 1)
    return Path(file.filename or "image").name, data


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
        data, media_type = store.preview(image, PREVIEW_SIZE)
        histogram = imaging.histogram(image.pixels)
        description = image.describe()
        preview = None
        if len(data) <= left:
            left -= len(data)
            preview = _as_url(data, media_type)
        described.append({**description, "histogram": histogram, "preview": preview})
    return described


@api.get("/limits")
def limits() -> dict[str, int | None]:
    """The most bytes of files that one request may carry."""
    return {"request_files": MAX_REQUEST_FILES}


@api.post("/samples/{sample_id}", status_code=201)
def open_sample(request: Request, sample_id: str) -> dict:
    shown = _open(f"{sample_id}.png", _read_sample(sample_id))
    _note_work(request, "sample", SAMPLES[sample_id])
    return shown


def _read_sample(sample_id: str) -> bytes:
    if sample_id not in SAMPLES:
        raise HTTPException(404, "There is no such sample image.")
    return (SAMPLES_DIR / f"{sample_id}.png").read_bytes()


@api.post("/images", status_code=201)
def upload_image(request: Request, file: UploadFile) -> dict:
    image = _open(*_read_file(file))
    # Without the name of the file, because it can be private.
    size = f"{image['width']} × {image['height']} pixels"
    _note_work(request, "upload", image["format"], f"{size}, {_as_size(image['size_bytes'])}")
    return image


def _as_size(count: int) -> str:
    return f"{count / 1e6:.1f} MB" if count >= 1e6 else f"{max(1, round(count / 1000))} KB"


@api.post("/restore", status_code=204, dependencies=[Depends(restore)])
def restore_images() -> None:
    """Only restore, for when the files are too large for a single request."""


@api.delete("/images/{image_id}", status_code=204)
def delete_image(image_id: str) -> None:
    store.remove(image_id)


@api.get("/images/{image_id}/view")
@api.post("/images/{image_id}/view", dependencies=[Depends(restore)])
def view_image(image_id: str, size: int | None = None) -> Response:
    """All pixels exactly as they are, or a light preview when a size is given."""
    # Every size is kept, so there are only a few.
    if size is not None and size not in PREVIEW_SIZES:
        raise HTTPException(422, f"Choose one of these sizes: {PREVIEW_SIZES}.")
    try:
        with _working_on(image_id, 3) as image:
            if size is None:
                data, media_type = imaging.encode(image.pixels, "png"), "image/png"
            else:
                data, media_type = store.preview(image, size)
    except imaging.ImageError as error:
        raise HTTPException(422, str(error)) from error
    return _send(data, media_type, CACHE)


@api.get("/images/{image_id}/histogram")
@api.post("/images/{image_id}/histogram", dependencies=[Depends(restore)])
def image_histogram(image_id: str) -> dict[str, list[int]]:
    with _working_on(image_id, 2) as image:
        return imaging.histogram(image.pixels)


@api.get("/images/{image_id}/download")
@api.post("/images/{image_id}/download", dependencies=[Depends(restore)])
def download_image(
    request: Request,
    image_id: str,
    format: str = "png",
    quality: Annotated[int, Query(ge=1, le=100)] = 95,
) -> Response:
    try:
        with _working_on(image_id, 3) as image:
            data = imaging.encode(image.pixels, format, quality)
            name, (height, width) = _base_name(image), image.pixels.shape[:2]
    except imaging.ImageError as error:
        raise HTTPException(422, str(error)) from error
    extension, media_type = imaging.SAVE_FORMATS[format]
    filename = quote(f"{name}{extension}", safe="")
    disposition = f"attachment; filename*=UTF-8''{filename}"
    detail = f"{width} × {height} pixels, {_as_size(len(data))}"
    _note_work(request, "download", format.upper(), detail)
    # Tells the browser which part of the pieces has arrived.
    headers = {"Content-Disposition": disposition, "X-File-Size": str(len(data))}
    return _send(data, media_type, headers)


@dataclass(frozen=True)
class Run:
    result: Result
    images: list[NewImage]
    labels: list[str]
    notes: list[str]
    params: dict[str, Any]
    elapsed_ms: float


def _technique(request: ProcessRequest) -> Operation:
    operation = OPERATIONS.get(request.operation)
    if operation is None:
        raise HTTPException(404, "There is no such technique.")
    return operation


def _memory_for(request: ProcessRequest) -> int:
    """The most bytes that this work can take, with its images and results."""
    image = _find(request.image_id).pixels
    second = store.get(request.second_image_id) if request.second_image_id else None
    height, width = image.shape[:2]
    enlarged = _technique(request).can_enlarge
    pixels = imaging.MAX_PIXELS if enlarged else width * height
    # At most three results with three channels, and some space to work.
    results = pixels * 9 + 50 * MEGABYTE
    return image.nbytes + (second.pixels.nbytes if second else 0) + results


@contextmanager
def _working_for(request: ProcessRequest, size: int | None = None) -> Iterator[None]:
    """Around ``_run`` and everything that needs its results."""
    size = size or _memory_for(request)
    ids = {request.image_id, request.second_image_id} - {None}
    with store.hold(ids), workshop.working(size):
        yield


def _run(request: ProcessRequest) -> Run:
    operation = _technique(request)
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
def process(web: Request, request: Annotated[Json[ProcessRequest], Form()]) -> dict:
    with _working_for(request):
        run = _run(request)
        images = _present(store.add_all(run.images))
    operation = OPERATIONS[request.operation]
    _note_work(web, "technique", operation.name, operation.summarize(run.params))
    return {
        "outputs": [
            {"label": label, "image": image}
            for label, image in zip(run.labels, images)
        ],
        "notes": run.notes,
        "params": run.params,
        "elapsed_ms": run.elapsed_ms,
    }


# The last result that was explained, for whom, and which one it was. It makes moving to
# another pixel quick.
_explained: tuple[tuple[str, str], Run] | None = None


@api.post("/explain", dependencies=[Depends(restore)])
def explain_pixels(request: Annotated[Json[ExplainRequest], Form()]) -> dict:
    """Work out a few pixels of a result step by step, without keeping the result."""
    global _explained
    work = {"operation", "image_id", "second_image_id", "params"}
    key = person.get(), request.model_dump_json(include=work)
    # Known results only need the space for their images.
    known = _explained is not None and _explained[0] == key
    size = 2 * _find(request.image_id).pixels.nbytes if known else None
    picture = None
    with _working_for(request, size):
        last = _explained
        run = last[1] if last and last[0] == key else _run(request)
        size = sum(pixels.nbytes for _, pixels in run.result.images)
        _explained = (key, run) if size <= MAX_EXPLAINED_BYTES else None

        image = _find(request.image_id)
        second = store.get(request.second_image_id) if request.second_image_id else None
        figure = explain.explain(
            request.operation,
            run.params,
            image.pixels,
            second.pixels if second else None,
            run.result,
            x=request.x,
            y=request.y,
            on_result=request.on_result,
            channel=request.channel,
        )
        if request.with_picture:
            shown = run.result.images[0][1]
            if request.operation == "rgb_channels":
                shown = run.result.images[list(explain.CHANNELS).index(request.channel)][1]
            picture = _as_url(*imaging.preview(shown, EXPLAIN_SIZE))
    return {**figure, "params": run.params, "picture": picture}


# Every page of the interface has its own address, but they are all the same file. It looks at
# the address to know what to show. The same list is in frontend/src/address.ts, and in
# vercel.json, so that online nobody has to wait for this server.
PAGES = (
    "/how-it-works", "/compare", "/about", "/users", "/activity", "/profile",
    "/login", "/register", "/forgot-password",
)  # fmt: skip


def _asks_for_a_page(request: Request) -> bool:
    """Whether somebody opens this address, or a page asks for a file or for data."""
    accept, path = request.headers.get("accept", ""), request.url.path
    if "text/html" in accept:
        return True
    # Search engines and previews of links accept anything. Files have a dot in their name.
    is_data = path.startswith("/api/") or "." in path.rsplit("/", 1)[-1]
    return "*/*" in accept and not is_data


@app.exception_handler(AnyHTTPException)
async def not_a_file(request: Request, error: AnyHTTPException) -> Response:
    """Answer an address that is not a file: with a page, or that there is nothing.

    Browsers must not keep this. While a new version goes online, a file of it can be missing
    for a few seconds. They keep everything in "/assets" for a year (see vercel.json), so the
    page would stay broken.
    """
    index = STATIC_DIR / "index.html"
    if error.status_code == 404 and _asks_for_a_page(request) and index.is_file():
        found = request.url.path.rstrip("/") in PAGES
        response = HTMLResponse(index.read_bytes(), 200 if found else 404)
    else:
        response = await http_exception_handler(request, error)
    response.headers["Cache-Control"] = "no-store"
    return response


# Vercel finds these folders when it builds the site, and delivers the files itself. It does
# so only for StaticFiles itself, not for a class based on it, and without a middleware.
app.mount("/start", StaticFiles(directory=START_DIR), name="start")

# The built interface. Added last so that it does not hide the other routes.
if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="interface")
