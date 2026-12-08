"""The two emails the app sends. Fixed English text: the only parts that vary are the role,
which is one of two known values, and the link the app made itself. No user-typed text goes in,
so an email cannot be used to carry someone else's message.
"""

PRODUCT = "CVForge"


def set_password_link(app_base_url: str, token: str) -> str:
    """The value goes after `#`, which browsers never send to a server, so it cannot end up in
    a server or proxy log. The set-password page reads it from there."""
    return f"{app_base_url}/set-password#token={token}"


def invitation_message(role: str, link: str) -> tuple[str, str]:
    subject = f"You are invited to {PRODUCT}"
    body = (
        f"You have been invited to {PRODUCT} as a {role}.\n"
        "\n"
        "Choose your password with this link. It works once and for 48 hours:\n"
        f"{link}\n"
        "\n"
        "If you did not expect this email, you can ignore it.\n"
    )
    return subject, body


def reset_message(link: str) -> tuple[str, str]:
    subject = f"Reset your {PRODUCT} password"
    body = (
        f"Someone asked to reset the password of your {PRODUCT} account.\n"
        "\n"
        "Choose a new password with this link. It works once and for 1 hour:\n"
        f"{link}\n"
        "\n"
        "If you did not ask for this, ignore this email: your password stays the same.\n"
    )
    return subject, body
