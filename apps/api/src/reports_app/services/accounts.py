"""Email and password accounts: setup, sign-in, reset and set-password.

The rules that keep accounts safe live here:
- The setup code only works while no Manager is active, and a setup link dies as soon as one is.
- A link is a random value sent by email. Only its SHA-256 is stored, it works once, and it
  expires (48 hours for an invitation, 1 hour for a reset).
- Sign-in gives one answer for an unknown email, a wrong password and an account not yet
  activated, and costs the same time for all three. A blocked account is told so only after
  the right password.
- A Manager never changes or deletes their own account, and there is always at least one active
  Manager: the active Managers are locked first, so two Managers cannot remove each other at once.
- An email is sent before the transaction commits: if it cannot be sent, nothing is saved.

Nothing here logs an email, a password or a link value.
"""

import hashlib
import hmac
import logging
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from reports_app.auth.guard import TokenValidator
from reports_app.auth.models import CurrentUser, Role
from reports_app.auth.passwords import (
    MAX_LENGTH,
    check_against_dummy,
    hash_password,
    is_acceptable,
    verify_password,
)
from reports_app.auth.tokens import TOKEN_LIFETIME_SECONDS, issue_token
from reports_app.domain.entities import AccountToken, User
from reports_app.domain.ports import UnitOfWork
from reports_app.errors import (
    AppError,
    account_blocked,
    account_exists,
    account_not_found,
    email_not_sent,
    invalid_credentials,
    invalid_email,
    invalid_link,
    last_manager,
    own_account,
    setup_closed,
    setup_code_invalid,
    unauthenticated,
    weak_password,
)
from reports_app.mail.messages import invitation_message, reset_message, set_password_link
from reports_app.mail.senders import EmailNotSent, EmailSender
from reports_app.services.audit import AuditAction, AuditService, EntityType
from reports_app.services.positions import NewUnitOfWork

logger = logging.getLogger(__name__)

INVITE_LIFETIME = timedelta(hours=48)
RESET_LIFETIME = timedelta(hours=1)
MAX_EMAIL_LENGTH = 254
MAX_LINK_VALUE_LENGTH = 100  # ours are 43 characters; anything far longer is not one of ours
# Simple on purpose: one @, no spaces, a dot in the domain. Delivery is the real check.
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


@dataclass(frozen=True)
class AccountSettings:
    token_secret: str
    setup_code: str
    app_base_url: str


@dataclass(frozen=True)
class SignedIn:
    access_token: str
    expires_in: int
    user_id: UUID
    email: str
    role: str


def normalize_email(raw: str) -> str:
    """Trimmed and lowercased, as stored. Raises INVALID_EMAIL if it does not look like one."""
    email = raw.strip().lower()
    if len(email) > MAX_EMAIL_LENGTH or not _EMAIL.fullmatch(email):
        raise invalid_email()
    return email


class AccountService:
    def __init__(
        self,
        new_uow: NewUnitOfWork,
        mailer: EmailSender,
        settings: AccountSettings,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._new_uow = new_uow
        self._mailer = mailer
        self._settings = settings
        self._now = now

    # --- setup ---

    def setup_is_open(self) -> bool:
        with self._new_uow() as uow:
            return not uow.users.has_active_manager()

    def set_up_first_manager(self, raw_email: str, code: str) -> None:
        """Invites the first Manager. Running it again for the same email sends a fresh link."""
        if not _same_secret(code, self._settings.setup_code):
            raise setup_code_invalid()
        email = normalize_email(raw_email)
        with self._new_uow() as uow:
            if uow.users.has_active_manager():
                raise setup_closed()
            user = uow.users.get_by_email(email)
            if user is None:
                user = User(email=email, role=Role.MANAGER.value)
                uow.users.add(user)
            elif not (user.role == Role.MANAGER and user.status == "invited"):
                raise account_exists()
            token = self._new_link(uow, user, "invite")
            AuditService(uow.audit).record(
                _actor(user), AuditAction.ACCOUNT_SETUP, EntityType.USER, user.id
            )
            self._send(email, *invitation_message(user.role, self._link(token)))
            uow.commit()

    # --- sign-in ---

    def sign_in(self, raw_email: str, password: str) -> SignedIn:
        if len(password) > MAX_LENGTH:  # no valid password is longer: refuse without hashing it
            raise invalid_credentials()
        try:
            email = normalize_email(raw_email)
        except AppError:
            email = ""
        with self._new_uow() as uow:
            user = uow.users.get_by_email(email) if email else None
        if user is None or user.password_hash is None:
            check_against_dummy(password)  # the same time as a real check
            raise invalid_credentials()
        if not verify_password(password, user.password_hash):
            raise invalid_credentials()
        if user.status == "blocked":
            raise account_blocked()
        if user.status != "active":
            raise invalid_credentials()
        now = int(self._now().timestamp())
        if user.credentials_changed_at is not None:
            # A change in this same second made older sessions invalid until the next second, so
            # this one is dated then, or it would be refused at once.
            now = max(now, _first_whole_second_after(user.credentials_changed_at))
        token = issue_token(self._settings.token_secret, user, now)
        return SignedIn(token, TOKEN_LIFETIME_SECONDS, user.id, user.email, user.role)

    def sign_out(self, user: CurrentUser) -> None:
        """Ends every session of this account on every device: the same mark a reset or a
        block sets. Open reset and invitation links stay: signing out changes no password."""
        now = self._now()
        with self._new_uow() as uow:
            stored = uow.users.get(UUID(user.oid))
            if stored is None:
                raise unauthenticated()
            stored.credentials_changed_at = now
            uow.users.update(stored)
            AuditService(uow.audit).record(
                user, AuditAction.ACCOUNT_SIGNED_OUT, EntityType.USER, stored.id
            )
            uow.commit()

    # --- forgot password ---

    def send_reset_link(self, raw_email: str) -> None:
        """Runs after the answer has gone (a background task), so it must never raise. The
        caller's answer is the same whatever happens here."""
        try:
            self._send_reset_link(normalize_email(raw_email))
        except AppError:
            return  # not an email, or the email could not be sent: nothing was saved
        except Exception as exc:  # anything else: log its type only, never its text
            logger.error("reset link not sent: %s", type(exc).__name__)

    def _send_reset_link(self, email: str) -> None:
        with self._new_uow() as uow:
            user = uow.users.get_by_email(email)
            if user is None or user.status != "active":
                return
            token = self._new_link(uow, user, "reset")
            self._send(email, *reset_message(self._link(token)))
            uow.commit()

    # --- set password ---

    def set_password(self, token: str, password: str) -> None:
        """Activates an invited account, or changes the password of an active one."""
        if not 0 < len(token) <= MAX_LINK_VALUE_LENGTH:
            raise invalid_link()
        now = self._now()
        with self._new_uow() as uow:
            link = uow.account_tokens.get_by_hash(_hash(token))
            if link is None or link.used_at is not None or link.expires_at <= now:
                raise invalid_link()
            user = uow.users.get(link.user_id)
            if user is None or not _link_fits_user(uow, link, user):
                raise invalid_link()
            if not is_acceptable(password, email=user.email):
                raise weak_password()
            # Hashed before the link is taken, so the row lock is not held while it runs.
            new_hash = hash_password(password)
            # The check that counts: another request may have used the link since it was read.
            # If so, nothing is saved: we leave without a commit.
            if not uow.account_tokens.consume(link.id, now):
                raise invalid_link()
            activating = user.status == "invited"
            user.password_hash = new_hash
            user.status = "active"
            user.credentials_changed_at = now
            uow.users.update(user)
            uow.account_tokens.end_open_links(user.id, now)
            action = (
                AuditAction.ACCOUNT_ACTIVATED if activating else AuditAction.ACCOUNT_PASSWORD_RESET
            )
            AuditService(uow.audit).record(_actor(user), action, EntityType.USER, user.id)
            uow.commit()

    # --- Manager actions ---

    def list_accounts(self) -> list[User]:
        with self._new_uow() as uow:
            return uow.users.list_all()

    def invite(self, actor: CurrentUser, raw_email: str, role: str) -> UUID:
        """Invites a new email, or sends a fresh link (with this role) to one still invited."""
        email = normalize_email(raw_email)
        with self._new_uow() as uow:
            user = uow.users.get_by_email(email)
            if user is None:
                user = User(email=email, role=role, invited_by=UUID(actor.oid))
                uow.users.add(user)
            elif user.status == "invited":
                user.role = role
                user.invited_by = UUID(actor.oid)
                uow.users.update(user)
            else:
                raise account_exists()
            token = self._new_link(uow, user, "invite")
            AuditService(uow.audit).record(
                actor,
                AuditAction.ACCOUNT_INVITED,
                EntityType.USER,
                user.id,
                {"as_manager": role == Role.MANAGER},
            )
            self._send(email, *invitation_message(role, self._link(token)))
            uow.commit()
            return user.id

    def block(self, actor: CurrentUser, user_id: UUID) -> None:
        """Ends the account's open links and every session started before now."""
        now = self._now()
        with self._new_uow() as uow:
            user, managers = self._other_account(uow, actor, user_id)
            if user.status == "blocked":
                return
            _keep_one_manager(user, managers)
            user.status = "blocked"
            user.credentials_changed_at = now
            uow.users.update(user)
            uow.account_tokens.end_open_links(user.id, now)
            AuditService(uow.audit).record(
                actor, AuditAction.ACCOUNT_BLOCKED, EntityType.USER, user.id
            )
            uow.commit()

    def unblock(self, actor: CurrentUser, user_id: UUID) -> None:
        """Back to active, or to invited if no password was ever set (it then needs a new
        invitation: the old links stay ended)."""
        with self._new_uow() as uow:
            user, _ = self._other_account(uow, actor, user_id)
            if user.status != "blocked":
                return
            user.status = "active" if user.password_hash else "invited"
            uow.users.update(user)
            AuditService(uow.audit).record(
                actor, AuditAction.ACCOUNT_UNBLOCKED, EntityType.USER, user.id
            )
            uow.commit()

    def delete(self, actor: CurrentUser, user_id: UUID) -> int:
        """Deletes the account and its links. Its positions go to the actor. Returns how many."""
        with self._new_uow() as uow:
            user, managers = self._other_account(uow, actor, user_id)
            _keep_one_manager(user, managers)
            moved = uow.positions.reassign_creator(user.email, actor.email)
            uow.users.delete(user.id)
            AuditService(uow.audit).record(
                actor,
                AuditAction.ACCOUNT_DELETED,
                EntityType.USER,
                user.id,
                {"positions_reassigned": moved},
            )
            uow.commit()
            return moved

    def change_role(self, actor: CurrentUser, user_id: UUID, role: str) -> None:
        with self._new_uow() as uow:
            user, managers = self._other_account(uow, actor, user_id)
            if user.role == role:
                return
            if role != Role.MANAGER:
                _keep_one_manager(user, managers)
            user.role = role
            uow.users.update(user)
            AuditService(uow.audit).record(
                actor,
                AuditAction.ACCOUNT_ROLE_CHANGED,
                EntityType.USER,
                user.id,
                {"as_manager": role == Role.MANAGER},
            )
            uow.commit()

    def _other_account(
        self, uow: UnitOfWork, actor: CurrentUser, user_id: UUID
    ) -> tuple[User, list[UUID]]:
        """The account and the ids of the active Managers, locked. A Manager never acts on
        their own account. The lock comes before the read, so the account is read as it is
        after any change another Manager has just committed."""
        if str(user_id) == actor.oid:
            raise own_account()
        managers = uow.users.lock_active_managers()
        user = uow.users.get(user_id)
        if user is None:
            raise account_not_found()
        return user, managers

    # --- the check on every request ---

    def check_session(self, user: CurrentUser) -> CurrentUser:
        """The signed-in user as stored now. Refuses a missing account, an account that is not
        active, and a session started before the last password change, block or sign-out. `iat`
        has no fraction, so a session from the same second as the change is refused too: it may
        be older than the change."""
        try:
            user_id = UUID(user.oid)
        except ValueError:
            raise unauthenticated() from None
        with self._new_uow() as uow:
            stored = uow.users.get(user_id)
        if stored is None:
            raise unauthenticated()
        if stored.status != "active":
            raise account_blocked(401)  # 401: the web app ends the session
        changed = stored.credentials_changed_at
        if changed is not None and (
            user.issued_at is None or user.issued_at < _first_whole_second_after(changed)
        ):
            raise unauthenticated()
        return CurrentUser(
            oid=str(stored.id),
            email=stored.email,
            display_name=stored.email,
            roles=frozenset({Role(stored.role)}),
            issued_at=user.issued_at,
        )

    # --- helpers ---

    def _new_link(self, uow: UnitOfWork, user: User, purpose: str) -> str:
        """Ends the user's open links, adds a new one and returns its value (never stored)."""
        now = self._now()
        lifetime = INVITE_LIFETIME if purpose == "invite" else RESET_LIFETIME
        uow.account_tokens.end_open_links(user.id, now)
        token = secrets.token_urlsafe(32)
        uow.account_tokens.add(
            AccountToken(
                user_id=user.id,
                purpose=purpose,
                token_hash=_hash(token),
                expires_at=now + lifetime,
            )
        )
        return token

    def _link(self, token: str) -> str:
        return set_password_link(self._settings.app_base_url, token)

    def _send(self, to: str, subject: str, body: str) -> None:
        try:
            self._mailer.send(to, subject, body)
        except EmailNotSent:
            raise email_not_sent() from None


def _link_fits_user(uow: UnitOfWork, link: AccountToken, user: User) -> bool:
    if link.purpose == "reset":
        return user.status == "active"
    if user.status != "invited":
        return False
    # A setup link (no inviter) dies once a Manager is active, so a leaked setup code cannot
    # add a Manager after the real first one has finished.
    return user.invited_by is not None or not uow.users.has_active_manager()


def _keep_one_manager(user: User, managers: list[UUID]) -> None:
    """Raises LAST_MANAGER if `user` is an active Manager and no other one is active."""
    if user.role == Role.MANAGER and user.status == "active" and managers == [user.id]:
        raise last_manager()


def _first_whole_second_after(changed: datetime) -> int:
    """`iat` is whole seconds. A session from the same second as `changed` may be older than it,
    so only one from the next second on is newer for sure."""
    seconds = int(changed.timestamp())
    return seconds + 1 if changed.microsecond else seconds


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _same_secret(given: str, expected: str) -> bool:
    """Compares hashes, so the time taken does not depend on the code's length or content."""
    return hmac.compare_digest(_hash(given), _hash(expected))


def _actor(user: User) -> CurrentUser:
    """For the audit log: the account acting on itself. Only its id is stored."""
    return CurrentUser(str(user.id), "", "", frozenset())


class ActiveAccountValidator:
    """Checks the token, then the account behind it, on every request. Wraps the API's
    token validator in password mode; dev mode has no accounts and does not use it."""

    def __init__(self, tokens: TokenValidator, accounts: AccountService) -> None:
        self._tokens = tokens
        self._accounts = accounts

    def validate(self, token: str) -> CurrentUser:
        return self._accounts.check_session(self._tokens.validate(token))
