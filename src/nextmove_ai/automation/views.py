"""Owner-scoped operational and notification views shared by CLI and HTTP."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from nextmove_ai.automation.schedule import SOURCE_MAINTENANCE
from nextmove_ai.source_intelligence.access import visible_briefing

from .schema import Notification


class NotificationView(BaseModel):
    kind: str
    created_at: datetime
    calendar_ref: str | None
    data: dict


def notifications(
    engine: Engine, user_id: UUID, *, limit: int = 40, offset: int = 0
) -> list[NotificationView]:
    with Session(engine) as session:
        rows = session.scalars(
            select(Notification)
            .where(
                Notification.user_id == user_id,
                Notification.deliver_after.is_(None)
                | (Notification.deliver_after <= func.now()),
            )
            .order_by(Notification.created_at.desc(), Notification.key)
            .limit(limit)
            .offset(offset)
        )
        return [
            NotificationView(
                kind=row.kind,
                created_at=row.created_at,
                calendar_ref=row.calendar_ref,
                data=visible_briefing(session, row.payload)
                if row.kind == "briefing"
                else row.payload,
            )
            for row in rows
        ]


def status(engine, user_id: UUID) -> dict:
    from .queue import catalogue_enabled
    from .schema import Connection, Preferences, WorkflowRun

    with Session(engine) as session:
        prefs = session.get(Preferences, user_id)
        connections = session.scalars(
            select(Connection).where(Connection.user_id == user_id)
        )
        runs = session.scalars(
            select(WorkflowRun)
            .where(
                WorkflowRun.scope.in_((str(user_id), "catalogue")),
                WorkflowRun.workflow.not_in(SOURCE_MAINTENANCE),
            )
            .order_by(WorkflowRun.updated_at.desc())
            .limit(40)
        )
        return {
            "catalogue_enabled": catalogue_enabled(),
            "enabled": prefs.enabled if prefs else [],
            "connections": [
                {
                    "integration": row.kind,
                    "status": row.status,
                    "calendar_ready": bool(row.settings.get("calendar_id"))
                    if row.kind == "calendar"
                    else None,
                }
                for row in connections
            ],
            "recent_runs": [
                {
                    "workflow": row.workflow,
                    "scope": row.scope,
                    "slot": row.slot,
                    "status": row.status,
                    "attempts": row.attempts,
                    "error": row.error_code,
                    "updated_at": row.updated_at.isoformat(),
                    "result": row.result,
                }
                for row in runs
            ],
        }
