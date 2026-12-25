"""Finds out how many people can use the application at the same time.

    cd backend && python tests/load.py

It starts a server of its own on this computer, with accounts that are deleted afterwards.
More and more people then log in, upload a photo, apply techniques, look at single pixels,
and log out. It ends when the server is too slow for them, or refuses something.

It cannot be pointed at another server. Online it would use up the free plan, and the
firewall would block it. A computer with more processors than the online server also takes
more people, so the result is for comparing versions, and not a promise.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import secrets
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
PHOTO = BACKEND / "app/samples/coffee.png"
STEPS = (5, 10, 20, 40, 80)
# What each person does, over and over, with a short look at the result in between.
TECHNIQUES = (
    ("grayscale", {}),
    ("contrast_stretching", {}),
    ("gaussian_filter", {}),
    ("canny", {}),
)
LOOKING = 1.0  # seconds
# Answers that take longer than this feel slow.
SLOW = 2.0  # seconds


@dataclass
class Results:
    """What all people together have seen."""

    times: dict[str, list[float]] = field(default_factory=dict)
    failures: Counter[str] = field(default_factory=Counter)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, what: str, seconds: float, problem: str = "") -> None:
        with self.lock:
            self.times.setdefault(what, []).append(seconds)
            if problem:
                self.failures[f"{what}: {problem}"] += 1

    @property
    def all_times(self) -> list[float]:
        return sorted(seconds for times in self.times.values() for seconds in times)

    def slowest_of(self, share: float) -> float:
        """The time in which this share of the answers has arrived."""
        times = self.all_times
        return times[min(len(times) - 1, int(share * len(times)))]

    @property
    def is_fine(self) -> bool:
        return not self.failures and self.slowest_of(0.95) <= SLOW


def serve(port: int, folder: str) -> None:
    """The server, in a process of its own, with its files in ``folder``."""
    sys.path.insert(0, str(BACKEND))
    from app import accounts, activity

    accounts.LOCAL_FILE = Path(folder, "accounts.db")
    activity.LOCAL_FILE = Path(folder, "activity.db")
    import uvicorn

    uvicorn.run("app.main:app", port=port, log_level="error")


class Person(threading.Thread):
    def __init__(self, address: str, email: str, password: str, until: float, results: Results):
        super().__init__(daemon=True)
        import httpx

        self._client = httpx.Client(base_url=address, timeout=30)
        self._login = {"email": email, "password": password}
        self._until = until
        self._results = results

    def _ask(self, what: str, method: str, path: str, **details):
        started, problem, answer = time.perf_counter(), "", None
        try:
            answer = self._client.request(method, path, **details)
            if answer.is_error:
                problem = str(answer.status_code)
        except Exception as error:  # Whatever it is, it counts, and the others go on.
            problem = type(error).__name__
        self._results.add(what, time.perf_counter() - started, problem)
        return None if problem else answer

    def run(self) -> None:
        # Not all in the same moment.
        time.sleep(random.uniform(0, LOOKING))
        photo = PHOTO.read_bytes()
        while time.monotonic() < self._until:
            if self._ask("log in", "POST", "/api/session", json=self._login):
                self._visit(photo)
                self._ask("log out", "DELETE", "/api/session")
        self._client.close()

    def _visit(self, photo: bytes) -> None:
        answer = self._ask("upload", "POST", "/api/images", files={"file": ("photo.png", photo)})
        if not answer:
            return
        image = answer.json()["id"]
        for technique, params in TECHNIQUES:
            if time.monotonic() >= self._until:
                return
            work = {"operation": technique, "image_id": image, "params": params}
            self._ask("apply", "POST", "/api/process", data={"request": json.dumps(work)})
            self._ask("explain", "POST", "/api/explain", data={"request": json.dumps(work)})
            time.sleep(random.uniform(0.5, 1.5) * LOOKING)


def start_server(folder: str, password: str) -> tuple[subprocess.Popen, str]:
    import httpx

    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    # Without the variables of the online version, which would reach the real accounts.
    environment = {k: v for k, v in os.environ.items() if not k.startswith(("VERCEL", "BLOB", "MAIL"))}
    process = subprocess.Popen(
        [sys.executable, __file__, "--serve", str(port), folder],
        env=environment | {"ADMIN_PASSWORD": password},
    )
    address = f"http://127.0.0.1:{port}"
    for _ in range(150):
        try:
            httpx.get(f"{address}/api/status", timeout=2)
            return process, address
        except httpx.TransportError:
            if process.poll() is not None:
                break
            time.sleep(0.2)
    process.kill()
    sys.exit("The server did not start.")


def add_people(address: str, admin_password: str, password: str, count: int) -> list[str]:
    import httpx

    emails = [f"person{number}@lgu.edu.pk" for number in range(count)]
    with httpx.Client(base_url=address, timeout=30) as admin:
        login = {"email": "admin", "password": admin_password}
        admin.post("/api/session", json=login).raise_for_status()
        for number, email in enumerate(emails):
            user = {"name": f"Person {number}", "email": email, "password": password, "admin": False}
            admin.post("/api/users", json=user).raise_for_status()
    return emails


def try_with(address: str, emails: list[str], password: str, seconds: float) -> Results:
    results, until = Results(), time.monotonic() + seconds
    people = [Person(address, email, password, until, results) for email in emails]
    for person in people:
        person.start()
    for person in people:
        person.join()
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument(
        "--people", type=int, nargs="+", default=STEPS, metavar="N",
        help=f"how many at the same time, one step after the other (default: {STEPS})",
    )  # fmt: skip
    parser.add_argument("--seconds", type=float, default=8, help="how long each step takes")
    options = parser.parse_args()

    # Ignored errors: on Windows, files cannot be deleted right after the server has ended.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        admin_password, password = secrets.token_urlsafe(12), secrets.token_urlsafe(12)
        process, address = start_server(folder, admin_password)
        try:
            emails = add_people(address, admin_password, password, max(options.people))
            most = 0
            print("People  Answers  Per second  Usual   95% within  Slowest  Failed")
            for count in options.people:
                results = try_with(address, emails[:count], password, options.seconds)
                times = results.all_times
                print(
                    f"{count:6}  {len(times):7}  {len(times) / options.seconds:10.0f}"
                    f"  {statistics.median(times):4.2f} s  {results.slowest_of(0.95):8.2f} s"
                    f"  {times[-1]:5.2f} s  {results.failures.total():6}"
                )
                for problem, number in results.failures.most_common(5):
                    print(f"        {problem} ({number} times)")
                if not results.is_fine:
                    break
                most = count
        finally:
            process.terminate()
            process.wait(10)
    if most == max(options.people):
        print(f"\nThe server is fast enough for {most} people at the same time, or more.")
    elif most:
        print(f"\nThe server is fast enough for {most} people at the same time, but not for {count}.")
    else:
        print(f"\nThe server is already too slow for {count} people at the same time.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve"]:
        serve(int(sys.argv[2]), sys.argv[3])
    else:
        main()
