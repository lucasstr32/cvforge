"""Password hashing and the password rules.

scrypt from the standard library, with one of OWASP's recommended settings (N=2^15, r=8, p=3:
about 32 MiB and a few tens of milliseconds per check). The settings are stored with each hash,
so they can be raised later and old hashes still verify. Passwords are normalised to NFKC
first, so two Unicode spellings of the same text are the same password.

Nothing here logs, and no function returns or raises with the password in it.
"""

import base64
import binascii
import hashlib
import hmac
import secrets
import unicodedata
from functools import cache

MIN_LENGTH = 8  # the least NIST SP 800-63B allows; the checks below make up for it
MAX_LENGTH = 128  # bounds the work one request can cause

_N, _R, _P = 2**15, 8, 3
_SALT_BYTES = 16
_KEY_BYTES = 64
_MAX_MEMORY = 64 * 1024 * 1024  # above the ~32 MiB these settings need
_SCHEME = "scrypt"


def hash_password(password: str) -> str:
    """The stored form: `scrypt$N$r$p$salt$key`, salt and key in base64."""
    salt = secrets.token_bytes(_SALT_BYTES)
    key = _derive(password, salt, _N, _R, _P)
    return "$".join([_SCHEME, str(_N), str(_R), str(_P), _b64(salt), _b64(key)])


def verify_password(password: str, stored: str) -> bool:
    """True only if `stored` is a well-formed hash of `password`. Never raises."""
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != _SCHEME:
        return False
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = base64.b64decode(parts[4], validate=True)
        expected = base64.b64decode(parts[5], validate=True)
        actual = _derive(password, salt, n, r, p, len(expected))
    except (ValueError, binascii.Error):  # bad numbers, bad base64, or settings scrypt refuses
        return False
    return hmac.compare_digest(actual, expected)


def check_against_dummy(password: str) -> None:
    """Spend the time of one real check, for a sign-in with an unknown email. Without it, a
    fast answer would tell that no account uses that email."""
    verify_password(password, _dummy_hash())


# Common passwords of at least MIN_LENGTH characters, lowercase. Not a full breach list: it
# catches the passwords tried first, and the rate limits cover the rest.
_COMMON = frozenset(
    [
        "password",
        "password1",
        "password12",
        "password123",
        "passw0rd",
        "p@ssw0rd",
        "p@ssword",
        "letmein1",
        "welcome1",
        "welcome123",
        "iloveyou",
        "iloveyou1",
        "sunshine1",
        "princess1",
        "football1",
        "baseball1",
        "superman1",
        "trustno1",
        "qwertyui",
        "qwertyuiop",
        "qwerty123",
        "qwerty1234",
        "qwertyuiop1",
        "asdfghjk",
        "asdfghjkl",
        "zxcvbnm1",
        "zxcvbnm123",
        "1q2w3e4r",
        "1q2w3e4r5t",
        "1qaz2wsx",
        "1qazxsw2",
        "q1w2e3r4",
        "qazwsxedc",
        "abc12345",
        "abcd1234",
        "abcd12345",
        "12341234",
        "11111111",
        "00000000",
        "123456789",
        "1234567890",
        "0123456789",
        "admin123",
        "administrator",
        "changeme",
        "changeme1",
        "default123",
        "monkey123",
        "dragon123",
        "master123",
        "shadow123",
        "michael1",
        "charlie1",
        "computer1",
    ]
)


def is_acceptable(password: str, *, email: str) -> bool:
    """8 to 128 characters that are not the email, its local part, one repeated character, a
    plain run like 12345678 or abcdefgh, or a common password. No rules on character kinds: they
    push people to predictable tricks (NIST SP 800-63B, OWASP)."""
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        return False
    text = unicodedata.normalize("NFKC", password).strip().lower()
    address = email.strip().lower()
    if text in (address, address.partition("@")[0]):
        return False
    return not (len(set(text)) == 1 or _is_run(text) or text in _COMMON)


def _is_run(text: str) -> bool:
    """True when every character is one code point after (or before) the one before it."""
    steps = {ord(b) - ord(a) for a, b in zip(text, text[1:], strict=False)}
    return steps in ({1}, {-1})


def _derive(password: str, salt: bytes, n: int, r: int, p: int, length: int = _KEY_BYTES) -> bytes:
    normalised = unicodedata.normalize("NFKC", password).encode("utf-8")
    return hashlib.scrypt(normalised, salt=salt, n=n, r=r, p=p, maxmem=_MAX_MEMORY, dklen=length)


@cache
def _dummy_hash() -> str:
    return hash_password(secrets.token_urlsafe(32))


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")
