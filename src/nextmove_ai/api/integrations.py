"""Integration state, revocation, workflow preferences and notifications."""

import os
import secrets
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Path, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete
from sqlalchemy.orm import Session

from nextmove_ai.applications.models import Record
from nextmove_ai.applications.schema import ApplicationRow
from nextmove_ai.automation.connections import connect, disconnect, vault
from nextmove_ai.automation.google import Google, OAuthClient, ProviderError
from nextmove_ai.automation.queue import set_enabled
from nextmove_ai.automation.schema import Connection, MailSignal, Notification
from nextmove_ai.automation.views import NotificationView, notifications, status

from .common import APIError, Database, Page, Pagination, Principal, page
from .schema import WorkspaceItem

router = APIRouter()
Workflow = Literal["gmail", "calendar", "recommendations", "reminders", "briefing"]
Provider = Literal["gmail", "calendar"]


class Toggle(Record):
    enabled: bool


class ConnectionView(BaseModel):
    integration: Provider
    status: str
    calendar_ready: bool | None


class WorkflowView(BaseModel):
    workflow: str
    scope: str
    slot: str
    status: str
    attempts: int
    error: str | None
    updated_at: datetime
    result: dict | None


class IntegrationsView(BaseModel):
    google_web_available: bool = False
    github_import_available: bool = False
    catalogue_enabled: bool
    enabled: list[Workflow]
    connections: list[ConnectionView]
    recent_runs: list[WorkflowView]


class Revocation(BaseModel):
    provider_revocation_confirmed: bool


@router.get("/integrations", tags=["Integrations"])
def integrations(engine: Database, account: Principal) -> IntegrationsView:
    return IntegrationsView.model_validate(
        status(engine, account.user_id)
        | {
            "github_import_available": os.getenv("NEXTMOVE_GITHUB_IMPORT_APPROVED")
            == "true",
            "google_web_available": os.getenv("NEXTMOVE_GOOGLE_WEB_APPROVED") == "true"
            and bool(google_redirect()),
        }
    )


@router.delete("/integrations/{provider}", tags=["Integrations"])
def revoke(provider: Provider, engine: Database, account: Principal) -> Revocation:
    with httpx.Client(timeout=httpx.Timeout(8, connect=4), trust_env=False) as client:
        try:
            google = Google(client, OAuthClient.from_environment(provider))
        except ProviderError:
            google = None
        return Revocation(
            provider_revocation_confirmed=disconnect(
                engine, account.user_id, provider, google
            )
        )


@router.put("/integrations/workflows/{workflow}", tags=["Integrations"])
def toggle(
    workflow: Workflow, body: Toggle, engine: Database, account: Principal
) -> Toggle:
    set_enabled(engine, account.user_id, workflow, body.enabled)
    return body


@router.get("/notifications", tags=["Notifications"])
def list_notifications(
    engine: Database, account: Principal, paging: Pagination
) -> Page[NotificationView]:
    return page(
        notifications(
            engine, account.user_id, limit=paging.limit + 1, offset=paging.offset
        ),
        paging,
    )


class OAuthStart(Record):
    label: str | None = Field(default=None, min_length=1, max_length=100)


class OAuthURL(BaseModel):
    url: str


class OAuthFinish(Record):
    state: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    code: str = Field(min_length=1, max_length=3000)


def google_redirect() -> str | None:
    url = urlsplit(os.getenv("NEXTMOVE_SITE_URL", ""))
    if (
        not url.hostname
        or url.username
        or url.password
        or url.path not in ("", "/")
        or url.query
        or url.fragment
        or (
            url.scheme != "https"
            and not (
                url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1"}
            )
        )
    ):
        return None
    return url.geturl().rstrip("/") + "/api/integrations/google/callback"


def _approved_google(provider: Provider) -> tuple[OAuthClient, str]:
    redirect = google_redirect()
    if os.getenv("NEXTMOVE_GOOGLE_WEB_APPROVED") != "true" or not redirect:
        raise APIError(
            503,
            "oauth_approval_required",
            "Google connection is awaiting operator approval.",
        )
    try:
        vault()
        return OAuthClient.from_environment(provider), redirect
    except ProviderError:
        raise APIError(
            503, "oauth_unconfigured", "Google connection is not configured."
        ) from None


@router.post("/integrations/google/{provider}/start", tags=["Integrations"])
def start_google(
    provider: Provider, body: OAuthStart, engine: Database, account: Principal
) -> OAuthURL:
    config, redirect = _approved_google(provider)
    if provider == "gmail" and not body.label:
        raise APIError(
            422, "label_required", "Choose a dedicated recruitment label in Gmail."
        )
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    now = datetime.now(UTC)
    with Session(engine) as session, session.begin():
        session.execute(
            delete(WorkspaceItem).where(
                WorkspaceItem.user_id == account.user_id, WorkspaceItem.kind == "oauth"
            )
        )
        session.add(
            WorkspaceItem(
                user_id=account.user_id,
                kind="oauth",
                key=sha256(state.encode()).hexdigest(),
                data={
                    "provider": provider,
                    "label": body.label,
                    "verifier": vault().encrypt(verifier.encode()).decode(),
                },
                updated_at=now,
            )
        )
    with httpx.Client(trust_env=False) as client:
        return OAuthURL(
            url=Google(client, config).authorization_url(redirect, state, verifier)
        )


@router.post("/integrations/google/complete", status_code=204, tags=["Integrations"])
def finish_google(body: OAuthFinish, engine: Database, account: Principal) -> Response:
    state = sha256(body.state.encode()).hexdigest()
    with Session(engine) as session, session.begin():
        entry = session.get(
            WorkspaceItem, (account.user_id, "oauth", state), with_for_update=True
        )
        if not entry or entry.updated_at < datetime.now(UTC) - timedelta(minutes=10):
            raise APIError(
                400,
                "oauth_state",
                "This connection request expired or does not belong to this session.",
            )
        settings = entry.data
        session.delete(entry)
    config, redirect = _approved_google(settings["provider"])
    try:
        verifier = vault().decrypt(settings["verifier"].encode()).decode()
        with httpx.Client(
            timeout=httpx.Timeout(10, connect=4), trust_env=False
        ) as client:
            google = Google(client, config)
            connection = google.exchange(body.code, redirect, verifier)
            connect(
                engine, account.user_id, google, connection, label=settings.get("label")
            )
    except (ProviderError, InvalidToken, KeyError):
        raise APIError(
            400,
            "oauth_connection_failed",
            "Check provider consent and the dedicated recruitment label.",
        ) from None
    return Response(status_code=204)


class SignalReview(Record):
    application_id: UUID | None = None


@router.put("/integrations/mail/{signal_key}", status_code=204, tags=["Integrations"])
def review_signal(
    signal_key: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
    body: SignalReview,
    engine: Database,
    account: Principal,
) -> Response:
    with Session(engine) as session, session.begin():
        signal = session.get(
            MailSignal, (account.user_id, signal_key), with_for_update=True
        )
        if not signal:
            raise APIError(
                404, "signal_missing", "This recruitment signal is unavailable."
            )
        application = (
            session.get(ApplicationRow, body.application_id)
            if body.application_id
            else None
        )
        if body.application_id and (
            not application
            or application.user_id != account.user_id
            or application.mode != "manual"
            or application.state != "reported"
            or signal.kind == "job_alert"
        ):
            raise APIError(
                404,
                "application_missing",
                "Choose a recorded application from your account.",
            )
        signal.application_id = application.id if application else None
        alert = session.get(Notification, (account.user_id, f"mail:{signal_key}"))
        if alert:
            alert.payload = alert.payload | {
                "application_id": str(application.id) if application else None,
                "review_required": False,
            }
    return Response(status_code=204)


@router.delete("/integrations/mail/data", status_code=204, tags=["Integrations"])
def erase_mail(engine: Database, account: Principal) -> Response:
    with Session(engine) as session, session.begin():
        connection = session.get(
            Connection, (account.user_id, "gmail"), with_for_update=True
        )
        if connection and connection.status == "active":
            raise APIError(
                409,
                "mail_connected",
                "Disconnect Gmail first so the worker cannot re-import its messages.",
            )
        session.execute(
            delete(Notification).where(
                Notification.user_id == account.user_id,
                Notification.key.startswith("mail:"),
            )
        )
        session.execute(delete(MailSignal).where(MailSignal.user_id == account.user_id))
    return Response(status_code=204)
