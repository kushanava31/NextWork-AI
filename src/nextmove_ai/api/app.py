"""Phase 11 REST application factory."""

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime
from time import monotonic
from uuid import UUID, uuid4

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ValidationError
from sqlalchemy import Engine, make_url, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from nextmove_ai.agent.state import HistoryUnavailable, RunInProgress
from nextmove_ai.applications.models import ApplicationError
from nextmove_ai.automation.google import ProviderError
from nextmove_ai.profile.extraction import MAX_PDF_BYTES, DocumentError
from nextmove_ai.profile.pdf_transport import PdfWorkerUnavailable, probe_worker
from nextmove_ai.profile.service import ProfileNotFound
from nextmove_ai.storage.database import database_url, open_database

from . import (
    agent,
    applications,
    beta,
    beta_research,
    career,
    email_auth,
    integrations,
    profile,
    source_admin,
    workspace,
)
from .common import (
    APIError,
    Database,
    ErrorResponse,
    Principal,
    configured_limit,
    enforce_limit,
    error_response,
)
from .telemetry import emit
from .tokens import revoke

_BODY = MAX_PDF_BYTES + 65536


class Health(BaseModel):
    status: str


class Identity(BaseModel):
    user_id: UUID
    expires_at: datetime
    source_operator: bool = False
    beta_operator: bool = False


class RequestBoundary:
    """Bound request bytes before multipart parsing and emit scrubbed request logs."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        started = monotonic()
        status = 500
        response_started = False
        response_finished = False

        async def report(message):
            nonlocal status, response_started, response_finished
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                message["headers"] = [
                    *(
                        (key, value)
                        for key, value in message.get("headers", [])
                        if key != b"cache-control"
                    ),
                    (b"x-request-id", request_id.encode()),
                    (b"cache-control", b"no-store"),
                ]
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                response_finished = True

        try:
            if scope["path"].startswith("/v1/") and scope["method"] != "OPTIONS":
                request = Request(scope)
                host = request.client.host if request.client else "unknown"
                try:
                    await run_in_threadpool(
                        enforce_limit,
                        request.app.state.engine,
                        f"peer:{host}",
                        request.app.state.peer_limit,
                    )
                except APIError as exc:
                    return await error_response(request, exc)(scope, receive, report)
                except SQLAlchemyError:
                    error = APIError(
                        503,
                        "dependency_unavailable",
                        "A required service is unavailable.",
                    )
                    return await error_response(request, error)(scope, receive, report)
            if scope["method"] in {"POST", "PUT", "PATCH", "DELETE"}:
                body = bytearray()
                while True:
                    part = await receive()
                    if part["type"] == "http.disconnect":
                        return
                    chunk = part.get("body", b"")
                    if len(body) + len(chunk) > _BODY:
                        reply = error_response(
                            Request(scope),
                            APIError(
                                413,
                                "body_too_large",
                                "Request body exceeds the allowed size.",
                            ),
                        )
                        return await reply(scope, receive, report)
                    body.extend(chunk)
                    if not part.get("more_body"):
                        break
                original = receive

                async def replay():
                    if body is not None:
                        return take_body()
                    return await original()

                def take_body():
                    nonlocal body
                    message = {
                        "type": "http.request",
                        "body": bytes(body),
                        "more_body": False,
                    }
                    body = None
                    return message

                receive = replay
            await self.app(scope, receive, report)
        except Exception as exc:
            emit(
                logging.ERROR,
                "request_failed",
                request_id=request_id,
                error_type=type(exc).__name__,
            )
            if response_started:
                if not response_finished:
                    # End the stream so a reader can resume from the last SSE ID.
                    # Re-raising here would let the server log the full exception.
                    try:
                        await send(
                            {
                                "type": "http.response.body",
                                "body": b"",
                                "more_body": False,
                            }
                        )
                    except OSError:
                        pass
                return
            reply = error_response(
                Request(scope),
                APIError(500, "internal_error", "An unexpected error occurred."),
            )
            await reply(scope, receive, report)
        finally:
            route = scope.get("route")
            emit(
                logging.INFO,
                "request_completed",
                request_id=request_id,
                method=scope["method"],
                route=getattr(route, "path", "(unmatched)"),
                status=status,
                duration_ms=int((monotonic() - started) * 1000),
            )


def create_app(
    *,
    engine: Engine | None = None,
    agent_backend=agent.default_backend,
    user_limit: int | None = None,
    peer_limit: int | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if engine is None:
            url = make_url(database_url())
            options = url.query.get("options", "")
            if not isinstance(options, str):
                raise ValueError("Supply at most one PostgreSQL options value.")
            url = url.update_query_dict(
                {"options": f"{options} -cstatement_timeout=12000".strip()}
            )
            application.state.engine = open_database(
                url.render_as_string(hide_password=False),
                connect_args={"connect_timeout": 5},
                pool_timeout=5,
                pool_size=5,
                max_overflow=3,
            )
        else:
            application.state.engine = engine
        application.state.agent_tasks = {}
        try:
            yield
        finally:
            tasks = tuple(application.state.agent_tasks.values())
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if engine is None:
                application.state.engine.dispose()

    application = FastAPI(title="NextWork AI API", version="1.0.0", lifespan=lifespan)
    application.state.agent_backend = agent_backend
    application.state.user_limit = (
        user_limit
        if user_limit is not None
        else configured_limit("NEXTMOVE_API_USER_LIMIT", 60)
    )
    application.state.peer_limit = (
        peer_limit
        if peer_limit is not None
        else configured_limit("NEXTMOVE_API_PEER_LIMIT", 180)
    )
    origins = [
        origin.strip()
        for origin in os.getenv("NEXTMOVE_API_ORIGINS", "").split(",")
        if origin.strip()
    ]
    if "*" in origins:
        raise ValueError("Configure explicit API browser origins.")
    application.add_middleware(RequestBoundary)
    if origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "Last-Event-ID"],
            expose_headers=["X-Request-ID", "Retry-After"],
        )

    @application.exception_handler(APIError)
    async def known(request, error):
        return error_response(request, error)

    @application.exception_handler(RequestValidationError)
    @application.exception_handler(ValidationError)
    @application.exception_handler(DocumentError)
    @application.exception_handler(ValueError)
    async def invalid(request, _error):
        return error_response(
            request,
            APIError(422, "invalid_request", "The supplied data failed validation."),
        )

    @application.exception_handler(PdfWorkerUnavailable)
    async def pdf_unavailable(request, _error):
        return error_response(
            request,
            APIError(
                503,
                "pdf_unavailable",
                "Document processing is temporarily unavailable.",
            ),
        )

    @application.exception_handler(ProfileNotFound)
    @application.exception_handler(HistoryUnavailable)
    async def missing(request, _error):
        return error_response(
            request,
            APIError(404, "not_found", "The requested resource is unavailable."),
        )

    @application.exception_handler(ApplicationError)
    async def application_error(request, error):
        status = (
            404
            if error.code in {"application_not_found", "opportunity_unavailable"}
            else 409
        )
        return error_response(request, APIError(status, error.code, str(error)))

    @application.exception_handler(RunInProgress)
    async def agent_busy(request, _error):
        return error_response(
            request,
            APIError(409, "agent_in_progress", "An agent turn is already running."),
        )

    @application.exception_handler(SQLAlchemyError)
    @application.exception_handler(ProviderError)
    async def dependency_error(request, error):
        emit(
            logging.WARNING,
            "dependency_unavailable",
            request_id=request.state.request_id,
            error_type=type(error).__name__,
        )
        return error_response(
            request,
            APIError(
                503, "dependency_unavailable", "A required service is unavailable."
            ),
        )

    @application.exception_handler(HTTPException)
    async def http_error(request, error):
        return error_response(
            request,
            APIError(
                error.status_code,
                "http_error",
                "The request could not be served.",
                headers=error.headers,
            ),
        )

    @application.get("/health/live", tags=["Health"])
    def live() -> Health:
        return Health(status="ok")

    @application.get(
        "/health/ready", tags=["Health"], responses={503: {"model": ErrorResponse}}
    )
    def ready(database: Database) -> Health:
        with database.connect() as connection:
            revisions = set(
                connection.scalars(text("SELECT version_num FROM alembic_version"))
            )
        if revisions != {"0016"}:
            raise APIError(503, "migration_required", "Apply the database migrations.")
        probe_worker()
        return Health(status="ready")

    api = APIRouter(
        prefix="/v1",
        responses={
            code: {"model": ErrorResponse}
            for code in (400, 401, 404, 409, 413, 422, 429, 500, 503)
        },
    )

    @api.get("/auth/me", tags=["Authentication"])
    def me(account: Principal) -> Identity:
        return Identity(
            user_id=account.user_id,
            expires_at=account.expires_at,
            source_operator=source_admin.is_operator(account.user_id),
            beta_operator=beta_research.beta_operator_id(account.user_id),
        )

    @api.delete("/auth/session", status_code=204, tags=["Authentication"])
    def logout(database: Database, account: Principal) -> Response:
        revoke(database, account.digest)
        return Response(status_code=204)

    for router in (
        profile.router,
        career.router,
        email_auth.router,
        workspace.router,
        applications.router,
        agent.router,
        integrations.router,
        beta.router,
        beta_research.router,
        source_admin.router,
    ):
        api.include_router(router)
    application.include_router(api)
    return application


app = create_app()
