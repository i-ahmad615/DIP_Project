"""The check "I'm not a robot" in front of everything that sends an email.

The browser has to solve small puzzles, which takes it about a second. A person hardly
notices that. A program that wants to send many emails needs that time for each of them,
and it has to be written for this page in the first place.

A puzzle is a text. The answer is a number for which the SHA-256 hash of the text and the
number starts with ``BITS`` zero bits, and it can only be found by trying. Checking it takes
a single hash.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time

from .limits import Limit

LIFETIME = 10 * 60
# Several small puzzles take a more even time than a large one.
PUZZLES = 16
BITS = 15


def _sign(key: str, content: str) -> str:
    return hmac.new(bytes.fromhex(key), f"puzzle {content}".encode(errors="replace"), hashlib.sha256).hexdigest()


class Robots:
    def __init__(self) -> None:
        self._used = Limit("puzzles", 1, LIFETIME)

    def new_puzzle(self, key: str) -> dict[str, str | int]:
        content = f"{int(time.time()) + LIFETIME}.{secrets.token_hex(8)}"
        return {"puzzle": f"{content}.{_sign(key, content)}", "count": PUZZLES, "bits": BITS}

    def is_solved(self, key: str, puzzle: str, answers: list[int]) -> bool:
        """Whether the answers are right. They count only once."""
        content, _, signature = puzzle.rpartition(".")
        if not hmac.compare_digest(
            signature.encode(errors="replace"), _sign(key, content).encode()
        ):
            return False
        if int(content.partition(".")[0]) < time.time() or len(answers) != PUZZLES:
            return False
        for number, answer in enumerate(answers):
            digest = hashlib.sha256(f"{puzzle}.{number}.{answer}".encode()).digest()
            if int.from_bytes(digest[:4]) >> (32 - BITS):
                return False
        return self._used.take(content)
