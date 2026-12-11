"""Operator-only aggregate metrics. No user IDs, requests or provider payloads."""

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from nextmove_ai.agent.schema import AgentRun
from nextmove_ai.automation.schema import WorkflowRun
from nextmove_ai.storage.database import open_database
from nextmove_ai.storage.schema import IngestionRun


def snapshot() -> dict:
    engine = open_database(pool_size=1, max_overflow=0)
    try:
        since = datetime.now(UTC) - timedelta(days=1)
        with Session(engine) as session:
            session.execute(text("SET LOCAL statement_timeout = '3s'"))
            sessions, limit = session.execute(
                text(
                    "SELECT count(*) FILTER (WHERE backend_type = 'client backend'),"
                    " current_setting('max_connections')::int FROM pg_stat_activity"
                )
            ).one()

            def statuses(model, started):
                return dict(
                    session.execute(
                        select(model.status, func.count())
                        .where(started >= since)
                        .group_by(model.status)
                    ).all()
                )

            agent_usage = session.execute(
                text(
                    """SELECT coalesce(sum((usage->>'input_tokens')::bigint), 0),
                              coalesce(sum((usage->>'output_tokens')::bigint), 0),
                              count(*) FILTER (WHERE usage->>'complete' = 'false')
                       FROM agent_runs WHERE started_at >= :since"""
                ),
                {"since": since},
            ).one()
            pending_age = session.scalar(
                select(
                    func.extract("epoch", func.now() - func.min(WorkflowRun.next_at))
                ).where(
                    WorkflowRun.status.in_(("retry", "running")),
                    WorkflowRun.next_at <= func.now(),
                )
            )
            return {
                "database_sessions": sessions,
                "database_connection_limit": limit,
                "ingestion_24h": statuses(IngestionRun, IngestionRun.started_at),
                "task_status_24h": statuses(WorkflowRun, WorkflowRun.updated_at),
                "oldest_overdue_task_seconds": int(pending_age or 0),
                "agent_runs_24h": statuses(AgentRun, AgentRun.started_at),
                "agent_input_tokens_24h": int(agent_usage[0]),
                "agent_output_tokens_24h": int(agent_usage[1]),
                "agent_incomplete_usage_24h": agent_usage[2],
            }
    finally:
        engine.dispose()


if __name__ == "__main__":
    print(json.dumps(snapshot()))
