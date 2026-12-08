"""The sign-in and account routes. All but one have no role guard on purpose: they are
used before anyone has a token, and they are listed by name in the route-coverage test. The
exception is /auth/logout, which needs a signed-in user.

Only the web app can reach the API, so these are called server to server. Every route is rate
limited. The keys are a hash of the email or of the link value, so neither is kept in memory.
The limits count in this process only, which is right for one API replica (doc 03).
"""

import hashlib
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Response
from pydantic import BaseModel

from reports_app.api.rate_limit import RateLimiter
from reports_app.auth.guard import require_role
from reports_app.auth.models import CurrentUser, Role
from reports_app.services.accounts import AccountService

ALL = "all"  # the key for a limit shared by every caller

# Only bounds the work and the memory of the per-link limit: a wrong link costs one indexed
# lookup and no password hashing, so it is set far above any real use.
SET_PASSWORD_OVERALL_PER_MINUTE = 300


class SetupStatusOut(BaseModel):
    open: bool


class SetupIn(BaseModel):
    email: str
    code: str


class LoginIn(BaseModel):
    email: str
    password: str


class SignedInUserOut(BaseModel):
    id: str
    email: str
    role: str


class LoginOut(BaseModel):
    access_token: str
    expires_in: int
    user: SignedInUserOut


class ForgotPasswordIn(BaseModel):
    email: str


class SetPasswordIn(BaseModel):
    token: str
    password: str


def auth_router(service: AccountService) -> APIRouter:
    router = APIRouter(prefix="/auth")
    minutes, hours = 60, 3600
    setup_limit = RateLimiter(limit=5, window_seconds=15 * minutes)
    login_per_email = RateLimiter(limit=10, window_seconds=15 * minutes)
    login_overall = RateLimiter(limit=100, window_seconds=1 * minutes)
    reset_per_email = RateLimiter(limit=3, window_seconds=1 * hours)
    reset_overall = RateLimiter(limit=30, window_seconds=1 * hours)
    set_password_per_link = RateLimiter(limit=10, window_seconds=15 * minutes)
    set_password_overall = RateLimiter(
        limit=SET_PASSWORD_OVERALL_PER_MINUTE, window_seconds=1 * minutes
    )
    both_roles = require_role(Role.CONSULTANT, Role.MANAGER)

    @router.get("/setup")
    def setup_status() -> SetupStatusOut:
        return SetupStatusOut(open=service.setup_is_open())

    @router.post("/setup", status_code=202)
    def set_up(body: SetupIn) -> Response:
        setup_limit.check(ALL)
        service.set_up_first_manager(body.email, body.code)
        return Response(status_code=202)

    @router.post("/login")
    def login(body: LoginIn) -> LoginOut:
        login_overall.check(ALL)
        login_per_email.check(_hash(body.email.strip().lower()))
        signed_in = service.sign_in(body.email, body.password)
        return LoginOut(
            access_token=signed_in.access_token,
            expires_in=signed_in.expires_in,
            user=SignedInUserOut(
                id=str(signed_in.user_id), email=signed_in.email, role=signed_in.role
            ),
        )

    @router.post("/forgot-password", status_code=202)
    def forgot_password(body: ForgotPasswordIn, tasks: BackgroundTasks) -> Response:
        reset_overall.check(ALL)
        reset_per_email.check(_hash(body.email.strip().lower()))
        # All the work runs after the answer, so the answer and its timing are the same
        # whether or not the email has an account.
        tasks.add_task(service.send_reset_link, body.email)
        return Response(status_code=202)

    @router.post("/set-password", status_code=204)
    def set_password(body: SetPasswordIn) -> Response:
        set_password_overall.check(ALL)
        set_password_per_link.check(_hash(body.token))  # the link is case sensitive
        service.set_password(body.token, body.password)
        return Response(status_code=204)

    @router.post("/logout", status_code=204)
    def logout(user: Annotated[CurrentUser, Depends(both_roles)]) -> Response:
        # No rate limit: the caller needs a live token, and a call writes one row.
        service.sign_out(user)
        return Response(status_code=204)

    return router


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()
