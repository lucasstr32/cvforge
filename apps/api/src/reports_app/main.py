"""The FastAPI app. Every route needs a role guard."""

import os
from collections.abc import Mapping
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError

from reports_app.api.accounts import accounts_router
from reports_app.api.auth import auth_router
from reports_app.api.body_limit import MAX_BODY_BYTES, BodyLimitMiddleware
from reports_app.api.candidates import candidates_router
from reports_app.api.deletion import deletion_router
from reports_app.api.downloads import downloads_router
from reports_app.api.error_responses import (
    UnhandledErrorMiddleware,
    app_error_response,
    validation_error_response,
)
from reports_app.api.positions import positions_router
from reports_app.api.rate_limit import RateLimiter
from reports_app.api.request_log import RequestLogMiddleware
from reports_app.api.templates import templates_router
from reports_app.auth.dev import dev_validator
from reports_app.auth.guard import TokenValidator, require_role
from reports_app.auth.models import CurrentUser, Role
from reports_app.auth.tokens import TOKEN_SECRET_ENV, api_validator, read_secret
from reports_app.config import AuthSettings, DbSettings, EmailSettings, StorageSettings
from reports_app.errors import AppError
from reports_app.mail.senders import make_email_sender
from reports_app.observability.logging import configure_logging
from reports_app.persistence.credential import credential_for
from reports_app.persistence.engine import make_engine
from reports_app.persistence.uow import SqlUnitOfWork
from reports_app.services.accounts import (
    AccountService,
    AccountSettings,
    ActiveAccountValidator,
)
from reports_app.services.candidates import CandidateService
from reports_app.services.deletion import DeletionService
from reports_app.services.positions import NewUnitOfWork, PositionService
from reports_app.services.regeneration import RegenerationService
from reports_app.services.report_downloads import ReportDownloadService
from reports_app.services.templates import TemplateService
from reports_app.storage.blob_store import BlobStore
from reports_app.storage.factory import make_blob_store


def create_app(
    validator: TokenValidator,
    *,
    new_uow: NewUnitOfWork,
    store: BlobStore,
    enable_docs: bool = True,
    accounts: AccountService | None = None,
) -> FastAPI:
    """`accounts` adds the sign-in routes. Dev mode leaves them out: it has no accounts."""
    app = FastAPI(
        title="Reports API",
        docs_url="/docs" if enable_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if enable_docs else None,
    )
    app.state.validator = validator
    app.add_middleware(BodyLimitMiddleware, max_bytes=MAX_BODY_BYTES)
    # Added last, so it is the outermost of our middleware and sees every unknown error.
    app.add_middleware(UnhandledErrorMiddleware)
    # Added after it, so it is the outermost of all and logs every request.
    app.add_middleware(RequestLogMiddleware)
    app.add_exception_handler(AppError, app_error_response)
    app.add_exception_handler(RequestValidationError, validation_error_response)
    if accounts is not None:
        app.include_router(auth_router(accounts))
        app.include_router(accounts_router(accounts))
    app.include_router(positions_router(PositionService(new_uow)))
    app.include_router(
        candidates_router(
            CandidateService(new_uow, store),
            RegenerationService(new_uow),
            # Per user: 60 files in 10 minutes (doc 03).
            RateLimiter(limit=60, window_seconds=10 * 60),
        )
    )
    app.include_router(deletion_router(DeletionService(new_uow, store)))
    app.include_router(downloads_router(ReportDownloadService(new_uow), store))
    app.include_router(
        templates_router(
            TemplateService(new_uow, store),
            # Per user: 5 template uploads in an hour (doc 03).
            RateLimiter(limit=5, window_seconds=60 * 60),
        )
    )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        # The deploy sets GIT_SHA, so the smoke test can tell which release is running.
        return {"status": "ok", "sha": os.environ.get("GIT_SHA") or "unknown"}

    @app.get("/me")
    def me(
        user: Annotated[CurrentUser, Depends(require_role(Role.CONSULTANT, Role.MANAGER))],
    ) -> dict[str, object]:
        return {
            "oid": user.oid,
            "email": user.email,
            "display_name": user.display_name,
            "roles": sorted(user.roles),
        }

    return app


def create_app_from_env(env: Mapping[str, str] | None = None) -> FastAPI:
    """Build the app from settings. Refuses to start on a bad AUTH_MODE / ENV combination."""
    env = os.environ if env is None else env
    configure_logging(service="api")
    settings = AuthSettings.from_env(env)
    db = DbSettings.app(env)
    engine = make_engine(db, env, credential_for(db, env))
    store = make_blob_store(StorageSettings.from_env(env), env.get("AZURE_CLIENT_ID"))
    validator = _token_validator(settings, env)

    def new_uow() -> SqlUnitOfWork:
        return SqlUnitOfWork(engine)

    accounts = None
    if settings.mode == "password":
        accounts = _account_service(new_uow, env)
        # Every request also checks the account: a block or a password change ends sessions.
        validator = ActiveAccountValidator(validator, accounts)
    return create_app(
        validator,
        new_uow=new_uow,
        store=store,
        enable_docs=settings.docs_enabled,
        accounts=accounts,
    )


def _token_validator(settings: AuthSettings, env: Mapping[str, str]) -> TokenValidator:
    """One validator per mode, so a token of the other kind is always refused."""
    if settings.mode == "dev":
        return dev_validator(env)
    return api_validator(env)


BOOTSTRAP_CODE_ENV = "AUTH_BOOTSTRAP_CODE"


def _account_service(new_uow: NewUnitOfWork, env: Mapping[str, str]) -> AccountService:
    """Refuses to start if a secret or an email setting is missing (the errors name the
    variable, never its value)."""
    email = EmailSettings.from_env(env)
    settings = AccountSettings(
        token_secret=read_secret(env, TOKEN_SECRET_ENV),
        setup_code=read_secret(env, BOOTSTRAP_CODE_ENV),
        app_base_url=email.app_base_url,
    )
    return AccountService(new_uow, make_email_sender(email, env), settings)
