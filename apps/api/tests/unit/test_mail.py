"""Email settings, senders and messages. Addresses are synthetic; nothing is sent."""

import email
import email.message
import email.policy
import smtplib
import ssl
from pathlib import Path
from typing import Any

import pytest

from reports_app.config import EmailSettings
from reports_app.mail.messages import invitation_message, reset_message, set_password_link
from reports_app.mail.senders import (
    EmailNotSent,
    OutboxEmailSender,
    SmtpEmailSender,
    make_email_sender,
)

SMTP = {
    "EMAIL_MODE": "smtp",
    "EMAIL_FROM": "reports@example.test",
    "APP_BASE_URL": "https://reports.example.test",
    "SMTP_HOST": "smtp.example.test",
    "SMTP_USERNAME": "sender",
    "ENV": "production",
}


def outbox_env(tmp_path: Path, env_name: str = "local") -> dict[str, str]:
    return {
        "EMAIL_MODE": "outbox",
        "EMAIL_FROM": "reports@example.test",
        "APP_BASE_URL": "http://localhost:3000",
        "EMAIL_OUTBOX_DIR": str(tmp_path / "outbox"),
        "ENV": env_name,
    }


# --- settings ---


def test_smtp_settings_default_to_the_submission_port() -> None:
    settings = EmailSettings.from_env(SMTP)
    assert (settings.mode, settings.smtp_host, settings.smtp_port) == (
        "smtp",
        "smtp.example.test",
        587,
    )


@pytest.mark.parametrize("missing", ["EMAIL_FROM", "APP_BASE_URL", "SMTP_HOST", "SMTP_USERNAME"])
def test_smtp_needs_every_setting(missing: str) -> None:
    env = {k: v for k, v in SMTP.items() if k != missing}
    with pytest.raises(ValueError, match=missing):
        EmailSettings.from_env(env)


@pytest.mark.parametrize("port", ["0", "70000", "abc"])
def test_a_bad_smtp_port_is_refused(port: str) -> None:
    with pytest.raises(ValueError, match="SMTP_PORT"):
        EmailSettings.from_env({**SMTP, "SMTP_PORT": port})


def test_a_deployed_app_base_url_must_be_https() -> None:
    with pytest.raises(ValueError, match="APP_BASE_URL"):
        EmailSettings.from_env({**SMTP, "APP_BASE_URL": "http://reports.example.test"})


def test_the_app_base_url_loses_a_trailing_slash() -> None:
    settings = EmailSettings.from_env({**SMTP, "APP_BASE_URL": "https://reports.example.test/"})
    assert settings.app_base_url == "https://reports.example.test"


@pytest.mark.parametrize("env_name", ["local", "test"])
def test_the_outbox_is_allowed_in_local_and_test(tmp_path: Path, env_name: str) -> None:
    settings = EmailSettings.from_env(outbox_env(tmp_path, env_name))
    assert settings.mode == "outbox"
    assert isinstance(make_email_sender(settings, {}), OutboxEmailSender)


@pytest.mark.parametrize("env_name", ["production", "staging", "", "Local"])
def test_the_outbox_is_refused_elsewhere(tmp_path: Path, env_name: str) -> None:
    with pytest.raises(ValueError, match="outbox"):
        EmailSettings.from_env(outbox_env(tmp_path, env_name))


def test_the_outbox_needs_a_folder(tmp_path: Path) -> None:
    env = {k: v for k, v in outbox_env(tmp_path).items() if k != "EMAIL_OUTBOX_DIR"}
    with pytest.raises(ValueError, match="EMAIL_OUTBOX_DIR"):
        EmailSettings.from_env(env)


@pytest.mark.parametrize("mode", ["", "sendgrid", "SMTP"])
def test_an_unknown_mode_is_refused(mode: str) -> None:
    with pytest.raises(ValueError, match="EMAIL_MODE"):
        EmailSettings.from_env({**SMTP, "EMAIL_MODE": mode})


def test_the_smtp_sender_needs_its_password_and_never_echoes_it() -> None:
    settings = EmailSettings.from_env(SMTP)
    with pytest.raises(ValueError, match="SMTP_PASSWORD"):
        make_email_sender(settings, {})
    sender = make_email_sender(settings, {"SMTP_PASSWORD": "a-made-up-password"})
    assert isinstance(sender, SmtpEmailSender)
    assert "a-made-up-password" not in repr(sender)


# --- SMTP sender, with a fake SMTP class ---


class FakeSmtp:
    instances: list["FakeSmtp"] = []
    fail_on: str | None = None

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.host, self.port, self.timeout = host, port, timeout
        self.calls: list[str] = []
        self.sent: list[email.message.EmailMessage] = []
        self.tls_context: ssl.SSLContext | None = None
        FakeSmtp.instances.append(self)

    def __enter__(self) -> "FakeSmtp":
        return self

    def __exit__(self, *args: Any) -> None:
        self.calls.append("quit")

    def _maybe_fail(self, step: str) -> None:
        self.calls.append(step)
        if FakeSmtp.fail_on == step:
            raise smtplib.SMTPAuthenticationError(535, b"refused for user@example.test")

    def starttls(self, *, context: ssl.SSLContext) -> None:
        self.tls_context = context
        self._maybe_fail("starttls")

    def login(self, user: str, password: str) -> None:
        self._maybe_fail("login")

    def send_message(self, message: email.message.EmailMessage) -> None:
        self._maybe_fail("send")
        self.sent.append(message)


@pytest.fixture
def fake_smtp(monkeypatch: pytest.MonkeyPatch) -> type[FakeSmtp]:
    FakeSmtp.instances = []
    FakeSmtp.fail_on = None
    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    return FakeSmtp


def smtp_sender() -> SmtpEmailSender:
    sender = make_email_sender(EmailSettings.from_env(SMTP), {"SMTP_PASSWORD": "pw"})
    assert isinstance(sender, SmtpEmailSender)
    return sender


def test_smtp_starts_tls_that_checks_the_server_before_logging_in(
    fake_smtp: type[FakeSmtp],
) -> None:
    smtp_sender().send("ana@example.test", "Subject", "Body")

    (connection,) = fake_smtp.instances
    assert (connection.host, connection.port, connection.timeout) == ("smtp.example.test", 587, 10)
    assert connection.calls == ["starttls", "login", "send", "quit"]
    assert connection.tls_context is not None
    assert connection.tls_context.verify_mode == ssl.CERT_REQUIRED
    assert connection.tls_context.check_hostname


def test_smtp_sends_one_plain_text_message(fake_smtp: type[FakeSmtp]) -> None:
    smtp_sender().send("ana@example.test", "Subject", "Body text")

    (message,) = fake_smtp.instances[0].sent
    assert (message["From"], message["To"], message["Subject"]) == (
        "reports@example.test",
        "ana@example.test",
        "Subject",
    )
    assert message.get_content_type() == "text/plain"
    assert message.get_content().strip() == "Body text"


@pytest.mark.parametrize("step", ["starttls", "login", "send"])
def test_an_smtp_failure_becomes_email_not_sent_without_details(
    fake_smtp: type[FakeSmtp], step: str
) -> None:
    fake_smtp.fail_on = step
    with pytest.raises(EmailNotSent) as excinfo:
        smtp_sender().send("ana@example.test", "Subject", "Body")
    assert "example.test" not in str(excinfo.value)


def test_a_connection_failure_becomes_email_not_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: Any, **kwargs: Any) -> None:
        raise ConnectionRefusedError("no route")

    monkeypatch.setattr(smtplib, "SMTP", refuse)
    with pytest.raises(EmailNotSent):
        smtp_sender().send("ana@example.test", "Subject", "Body")


def test_a_line_break_in_an_address_is_refused(fake_smtp: type[FakeSmtp]) -> None:
    # Header injection: a second header smuggled in through the address.
    with pytest.raises(ValueError):
        smtp_sender().send("ana@example.test\r\nBcc: x@example.test", "Subject", "Body")
    assert fake_smtp.instances == []


# --- outbox ---


def test_the_outbox_numbers_each_email_and_keeps_a_copy_of_the_latest(tmp_path: Path) -> None:
    sender = make_email_sender(EmailSettings.from_env(outbox_env(tmp_path)), {})
    sender.send("ana@example.test", "First", "Body text")
    sender.send("ben@example.test", "Second", "Body text")

    outbox = tmp_path / "outbox"
    numbered = sorted(p.name for p in outbox.glob("[0-9]*.eml"))
    assert [name[:5] for name in numbered] == ["0001-", "0002-"]
    assert all("example.test" not in name for name in numbered)  # no address in a file name

    def subject(name: str) -> str:
        raw = (outbox / name).read_bytes()
        return str(email.message_from_bytes(raw, policy=email.policy.default)["Subject"])

    assert subject(numbered[-1]) == "Second"
    assert subject("latest.eml") == "Second"
    for name in [*numbered, "latest.eml"]:
        assert ((outbox / name).stat().st_mode & 0o777) == 0o600  # each holds a sign-up link


# --- messages ---


def test_the_link_carries_its_value_after_the_hash() -> None:
    link = set_password_link("https://reports.example.test", "abc-123")
    assert link == "https://reports.example.test/set-password#token=abc-123"


def test_the_invitation_names_the_role_the_link_and_the_48_hours() -> None:
    subject, body = invitation_message("Manager", "https://x.test/set-password#token=v")
    assert "invited" in subject.lower() or "invited" in body.lower()
    assert "Manager" in body
    assert "https://x.test/set-password#token=v" in body
    assert "48 hours" in body


def test_the_reset_message_has_the_link_and_the_hour() -> None:
    subject, body = reset_message("https://x.test/set-password#token=v")
    assert "password" in subject.lower()
    assert "https://x.test/set-password#token=v" in body
    assert "1 hour" in body


def test_a_long_link_stays_whole_in_the_raw_email_file(tmp_path: Path) -> None:
    # Someone reading the outbox file (or a raw email) must be able to copy the link as is.
    link = set_password_link("http://localhost:3000", "V" * 43)
    sender = make_email_sender(EmailSettings.from_env(outbox_env(tmp_path)), {})
    sender.send("ana@example.test", *invitation_message("Consultant", link))

    raw = (tmp_path / "outbox" / "latest.eml").read_text()
    assert link in raw
    assert "=3D" not in raw
