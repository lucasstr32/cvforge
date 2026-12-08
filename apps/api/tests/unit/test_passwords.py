"""Password hashing and rules. The passwords are made up for the tests."""

import pytest

from reports_app.auth.passwords import (
    MAX_LENGTH,
    check_against_dummy,
    hash_password,
    is_acceptable,
    verify_password,
)

PASSWORD = "correct horse battery staple"


def test_a_hashed_password_verifies() -> None:
    stored = hash_password(PASSWORD)
    assert verify_password(PASSWORD, stored)


def test_a_wrong_password_does_not_verify() -> None:
    stored = hash_password(PASSWORD)
    assert not verify_password(PASSWORD + "!", stored)


def test_the_stored_form_names_the_settings_and_never_holds_the_password() -> None:
    stored = hash_password(PASSWORD)
    assert stored.startswith("scrypt$32768$8$3$")
    assert PASSWORD not in stored


def test_the_same_password_hashes_differently_each_time() -> None:
    assert hash_password(PASSWORD) != hash_password(PASSWORD)


def test_equivalent_unicode_spellings_are_the_same_password() -> None:
    composed = "café au lait every morning"  # é as one character
    decomposed = "café au lait every morning"  # e plus a combining accent
    assert verify_password(decomposed, hash_password(composed))


@pytest.mark.parametrize(
    "stored",
    [
        "",
        "plain-text",
        "bcrypt$1$2$3$a$b",
        "scrypt$32768$8$3$not-base64!$x",
        "scrypt$x$8$3$YWJj$YWJj",
        "scrypt$32768$8$3$YWJj",
        "scrypt$3$8$3$YWJj$YWJj",  # N must be a power of two: scrypt itself refuses it
    ],
)
def test_a_malformed_stored_hash_never_verifies(stored: str) -> None:
    assert not verify_password(PASSWORD, stored)


def test_the_dummy_check_runs_without_error() -> None:
    # Called for an unknown email, so a sign-in costs the same time either way.
    check_against_dummy(PASSWORD)


@pytest.mark.parametrize(
    ("password", "expected"),
    [
        ("a1b2c3d", False),  # 7 characters: too short
        ("k9#Tq2xv", True),  # 8 characters
        ("kx" * (MAX_LENGTH // 2), True),
        ("kx" * (MAX_LENGTH // 2) + "a", False),  # one over the maximum
        ("correct horse battery staple", True),  # a long passphrase with spaces
        ("ana@example.test", False),  # the email itself
        ("ANA@EXAMPLE.TEST", False),
        ("ana@example.test and more", True),
        ("anabanana", True),  # no composition rules: all lowercase is fine
    ],
)
def test_the_password_rules(password: str, expected: bool) -> None:
    assert is_acceptable(password, email="ana@example.test") is expected


@pytest.mark.parametrize(
    "password",
    [
        "aaaaaaaa",  # one character repeated
        "zzzzzzzzzzzz",
        "12345678",  # an ascending run
        "987654321",  # a descending run
        "abcdefgh",
        "Password",  # a common password, whatever the case
        "PASSWORD1",
        "qwertyuiop",
        "iloveyou",
        "ａｂｃｄｅｆｇｈ",  # full-width letters: the same run after normalisation
    ],
)
def test_common_and_trivial_passwords_are_refused(password: str) -> None:
    assert not is_acceptable(password, email="ana@example.test")


def test_the_local_part_of_the_email_is_refused() -> None:
    assert not is_acceptable("annabelle", email="Annabelle@example.test")
    assert is_acceptable("annabelle-2026-x", email="Annabelle@example.test")
