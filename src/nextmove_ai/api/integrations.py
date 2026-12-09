"""Integration state, revocation, workflow preferences and notifications."""

from datetime import datetime
from typing import Literal

import httpx
from fastapi import APIRouter
from pydantic import BaseModel

from nextmove_ai.applications.models import Record
from nextmove_ai.automation.connections import disconnect
from nextmove_ai.automation.google import Google, OAuthClient, ProviderError
from nextmove_ai.automation.queue import set_enabled
from nextmove_ai.automation.views import NotificationView, notifications, status

from .common import Database, Page, Pagination, Principal, page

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
    catalogue_enabled: bool
    enabled: list[Workflow]
    connections: list[ConnectionView]
    recent_runs: list[WorkflowView]


class Revocation(BaseModel):
    provider_revocation_confirmed: bool


@router.get("/integrations", tags=["Integrations"])
def integrations(engine: Database, account: Principal) -> IntegrationsView:
    return IntegrationsView.model_validate(status(engine, account.user_id))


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
