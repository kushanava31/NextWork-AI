"""Career-specific jobs shared by the scheduler and worker."""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import httpx
from sqlalchemy import Engine, exists, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from nextmove_ai.applications.schema import ApplicationRow
from nextmove_ai.discovery.sources.base import JsonHttpClient
from nextmove_ai.recommendations.service import recommend
from nextmove_ai.source_intelligence.access import visible_recommendations
from nextmove_ai.source_intelligence.cli import (
    discover_file,
    pending_validation,
    validate_keys,
)
from nextmove_ai.source_intelligence.registry import (
    purge_expired,
    registered_boards,
    store_coverage,
)
from nextmove_ai.storage.database import lock_writes
from nextmove_ai.storage.ingestion import ingest

from .calendar import publish_reminders
from .google import Google, OAuthClient, ProviderError
from .mail import notify, poll_gmail
from .schema import MailSignal, Notification, RecommendationSnapshot

TERMINATING_SIGNALS = ("rejection", "offer", "interview")


def _catalogue(engine: Engine) -> dict:
    # One complete board refresh can discover new jobs and update known freshness.
    # Both schedule slots use the same persisted refresh floor.
    boards = registered_boards(engine, due_limit=8)
    if not boards:
        return {"boards": 0}

    async def collect():
        async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
            return await ingest(engine, boards, JsonHttpClient(client), "import")

    result = asyncio.run(collect())
    failed = sum(item.status == "failed" for item in result)
    partial = sum(item.status == "partial" for item in result)
    if result and failed == len(result):
        raise ProviderError("all_boards_failed", retryable=True)
    return {
        "boards": len(result),
        "failed": failed,
        "partial": partial,
        "boards_needing_review": [item.board for item in result if item.status != "ok"],
    }


def _recommendations(engine: Engine, user_id: UUID, now: datetime) -> dict:
    result = recommend(engine, user_id, india_only=True, limit=8)
    entries = [
        {
            "opportunity_id": str(item.opportunity_id),
            "company": item.company,
            "title": item.title,
            "source_url": str(item.source_url) if item.source_url else None,
            "eligibility": item.eligibility.value,
            "relevance_score": item.relevance_score,
        }
        for item in result.results
    ]
    with Session(engine) as session, session.begin():
        lock_writes(session.connection())
        entries = visible_recommendations(session, entries)
        session.execute(
            insert(RecommendationSnapshot)
            .values(
                user_id=user_id,
                updated_at=now,
                entries=entries,
            )
            .on_conflict_do_update(
                index_elements=["user_id"],
                set_={"updated_at": now, "entries": entries},
                where=RecommendationSnapshot.updated_at < now,
            )
        )
    return {"count": len(entries)}


def _reminders(engine: Engine, user_id: UUID, now: datetime) -> dict:
    with Session(engine) as session, session.begin():
        due = session.scalars(
            select(ApplicationRow)
            .where(
                ApplicationRow.user_id == user_id,
                ApplicationRow.mode == "manual",
                ApplicationRow.state == "reported",
                ApplicationRow.updated_at <= now - timedelta(days=7),
                ~exists().where(
                    MailSignal.user_id == user_id,
                    MailSignal.application_id == ApplicationRow.id,
                    MailSignal.kind.in_(TERMINATING_SIGNALS),
                ),
            )
            .order_by(ApplicationRow.id)
        )
        count = 0
        for row in due:
            target = row.preview["target"]
            count += notify(
                session,
                user_id,
                f"follow_up:{row.id}",
                "follow_up",
                {
                    "application_id": str(row.id),
                    "company": target["employer"],
                    "title": target["job_title"],
                    "suggestion": "Review the application status and decide whether to follow up.",
                },
                now,
            )
        events = session.execute(
            text(
                "SELECT key, data FROM workspace_items WHERE user_id=:owner AND kind='calendar' ORDER BY updated_at DESC LIMIT 100"
            ),
            {"owner": user_id},
        )
        for key, event in events:
            starts = datetime.fromisoformat(event["starts_at"])
            if event["confirmed"] and now <= starts <= now + timedelta(hours=24):
                count += notify(
                    session,
                    user_id,
                    f"private_calendar:{key}:{starts.isoformat()}",
                    "calendar_reminder",
                    {
                        "summary": f"{event['title']} is scheduled within 24 hours.",
                        "starts_at": starts.isoformat(),
                        "category": event["category"],
                        "source": "user-confirmed-calendar",
                    },
                    now,
                )
    return {"created": count}


def _briefing(engine: Engine, user_id: UUID, slot: str, now: datetime) -> dict:
    with Session(engine) as session, session.begin():
        lock_writes(session.connection())
        snapshot = session.get(RecommendationSnapshot, user_id)
        recent = list(
            session.scalars(
                select(Notification)
                .where(
                    Notification.user_id == user_id,
                    Notification.kind != "briefing",
                    Notification.created_at >= now - timedelta(days=1),
                )
                .order_by(Notification.created_at.desc(), Notification.key)
                .limit(12)
            )
        )
        created = notify(
            session,
            user_id,
            f"briefing:{slot}",
            "briefing",
            {
                "date": slot,
                "recommendations": visible_recommendations(session, snapshot.entries)[
                    :5
                ]
                if snapshot
                else [],
                "recommendations_as_of": snapshot.updated_at.isoformat()
                if snapshot
                else None,
                "recent_notification_kinds": [item.kind for item in recent],
            },
            now,
        )
    return {"created": created}


def execute(engine: Engine, workflow: str, scope: str, slot: str) -> dict:
    if workflow in {"discover", "freshness"}:
        return _catalogue(engine)
    if workflow == "source_coverage":
        return store_coverage(engine, slot)
    if workflow == "source_retention":
        return {"removed": purge_expired(engine)}
    if workflow == "source_validation":
        return asyncio.run(validate_keys(engine, pending_validation(engine)))
    if workflow == "source_discovery":
        configured = os.getenv("NEXTMOVE_SOURCE_SEEDS_FILE")
        return (
            discover_file(engine, Path(configured), slot=int(slot))
            if configured
            else {"status": "unconfigured"}
        )
    now = datetime.now(UTC)
    user_id = UUID(scope)
    if workflow in {"gmail", "calendar"}:
        config = OAuthClient.from_environment(workflow)
        with httpx.Client(timeout=httpx.Timeout(6, connect=3), trust_env=False) as http:
            google = Google(http, config)
            return (
                poll_gmail(engine, user_id, google, now)
                if workflow == "gmail"
                else publish_reminders(engine, user_id, google)
            )
    if workflow == "recommendations":
        return _recommendations(engine, user_id, now)
    if workflow == "reminders":
        return _reminders(engine, user_id, now)
    return _briefing(engine, user_id, slot, now)
