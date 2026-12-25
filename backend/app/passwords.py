"""Which passwords are accepted, and how they are stored.

Only salted hashes are stored, so nobody can read the passwords.
"""

from __future__ import annotations

import functools
import hashlib
import hmac
import re
import secrets
import unicodedata
from pathlib import Path

SHORTEST = 8
LONGEST = 200

# The passwords that people choose most often, and that programs therefore try first. Each
# line is the start of the SHA-256 hash of one. Most come from the list of Royce Williams
# that Django uses: gist.github.com/roycewilliams/226886fd01572964e1431ac8afc999ce
COMMON = Path(__file__).with_name("common-passwords.txt")


def _clean(password: str) -> str:
    # The same letter can be typed in different ways on different keyboards.
    return unicodedata.normalize("NFKC", password)


@functools.cache
def _common() -> frozenset[str]:
    return frozenset(COMMON.read_text().split())


def is_common(password: str) -> bool:
    text = _clean(password).casefold()
    digest = hashlib.sha256(text.encode(errors="replace")).hexdigest()
    return digest[:10] in _common() or len(set(text)) < 4


def problem_with(password: str, names: tuple[str, ...] = ()) -> str | None:
    """Why somebody with these names cannot use this password, or None when it is fine."""
    if len(password) < SHORTEST:
        return f"A password needs at least {SHORTEST} characters."
    if len(password) > LONGEST:
        return f"A password can have up to {LONGEST} characters."
    if is_common(password):
        return "A password like this is easy to guess. Choose another one."
    # Such as Fa-23/BSCS/085, fa23bscs085, or the part of the email address before the @.
    plain = _only_letters_and_digits(password)
    for name in names:
        for part in name, name.partition("@")[0]:
            if len(part) > 2 and _only_letters_and_digits(part) == plain:
                return "A password must not be the username or email address. Choose another one."
    return None


def _only_letters_and_digits(text: str) -> str:
    return re.sub(r"[\W_]", "", _clean(text).casefold())


def make_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    data = _clean(password).encode(errors="replace")
    digest = hashlib.scrypt(data, salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"{salt.hex()}:{digest.hex()}"


def matches(password: str, stored: str) -> bool:
    salt = bytes.fromhex(stored.partition(":")[0])
    return hmac.compare_digest(make_hash(password, salt), stored)
