"""PostgreSQL integration tests with synthetic ATS responses and isolated schemas."""

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from nextmove_ai.discovery.models import Board, IndiaLocation, Provider
from nextmove_ai.discovery.service import DiscoveryQuery, collect_boards
from nextmove_ai.discovery.sources.base import JsonHttpClient
from nextmove_ai.storage.database import migrate_database
from nextmove_ai.storage.ingestion import begin_runs, finish_run, ingest
from nextmove_ai.storage.queries import revalidation_boards, search, statistics
from nextmove_ai.storage.schema import (
    IngestionError,
    OpportunityCheck,
    OpportunitySourceRow,
)


@pytest.fixture
def boards() -> tuple[Board, Board]:
    return (
        Board(
            key="fixture-gh",
            company=" Synthetic   Engineering ",
            provider=Provider.GREENHOUSE,
            slug="synthetic-fixture",
            board_url="https://job-boards.greenhouse.io/synthetic-fixture",
        ),
        Board(
            key="fixture-lever",
            company="synthetic engineering",
            provider=Provider.LEVER,
            slug="synthetic-fixture",
            board_url="https://jobs.lever.co/synthetic-fixture",
        ),
    )


_DESCRIPTION = (
    "Design, deliver and maintain a distributed observability service for engineering teams. "
    "Implement consistent logging across services and write clear documentation for incident investigations."
)


def greenhouse(external_id=1, url="https://example.com/jobs/1", **changes):
    return {
        "id": external_id,
        "title": "Platform Engineer",
        "absolute_url": url,
        "content": _DESCRIPTION,
        "location": {"name": "Bangalore, India"},
        "metadata": [{"name": "Employment Type", "value": "Full Time"}],
        "internal_job_id": 314,
        **changes,
    }


def lever(external_id="posting-a", url="https://example.com/jobs/1", **changes):
    return {
        "id": external_id,
        "text": "Platform Engineer",
        "hostedUrl": f"https://jobs.lever.co/synthetic-fixture/{external_id}",
        "applyUrl": url,
        "categories": {"location": "Bengaluru, India", "commitment": "Full Time"},
        "country": "IN",
        "descriptionPlain": _DESCRIPTION,
        **changes,
    }


def _board_response(board: Board, listings: list, status: int = 200):
    if status != 200:
        return httpx.Response(status)
    if board.provider == Provider.GREENHOUSE:
        return httpx.Response(
            200, json={"jobs": listings, "meta": {"total": len(listings)}}
        )
    return httpx.Response(200, json=listings)


async def _no_sleep(seconds: float) -> None:
    pass


def _ingest(database, board, listings, *, mode="import", status=200):
    async def collect():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: _board_response(board, listings, status)
            )
        ) as client:
            return (
                await ingest(
                    database, (board,), JsonHttpClient(client, sleep=_no_sleep), mode
                )
            )[0]

    return asyncio.run(collect())


def _snapshot(board, listings):
    async def collect():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: _board_response(board, listings)
            )
        ) as client:
            return (await collect_boards((board,), JsonHttpClient(client)))[0]

    return asyncio.run(collect())


def _search(database, **kwargs):
    return search(
        database,
        kwargs.pop("query", DiscoveryQuery(limit=0)),
        **{"status": "active", **kwargs},
    )


def test_migration_is_repeatable_and_creates_all_tables(database):
    migrate_database(database)
    assert set(inspect(database).get_table_names()) == {
        "alembic_version",
        "companies",
        "sources",
        "source_boards",
        "opportunities",
        "opportunity_sources",
        "opportunity_checks",
        "ingestion_runs",
        "ingestion_errors",
        "users",
        "profiles",
        "projects",
        "documents",
        "skills",
        "user_skills",
        "skill_evidence",
        "career_preferences",
        "opportunity_embeddings",
        "growth_chunks",
        "agent_runs",
        "agent_tool_executions",
        "applications",
        "application_events",
        "integration_connections",
        "automation_preferences",
        "workflow_runs",
        "mail_signals",
        "career_notifications",
        "recommendation_snapshots",
        "api_access_tokens",
        "api_rate_counters",
        "beta_feedback",
        "career_feedback",
        "workspace_items",
        "account_deletion_ledger",
        "beta_events",
        "beta_research",
        "email_identities",
        "email_invites",
        "email_challenges",
        "source_candidates",
        "programme_opportunities",
        "source_permissions",
        "source_validation_events",
        "source_coverage_metrics",
    }
    assert statistics(database)["active"] == 0


def test_idempotent_upsert_preserves_initial_and_changed_raw_payloads(database, boards):
    board = boards[0]
    first = greenhouse(url="https://example.com/jobs/1?job=1&utm_source=source")
    _ingest(database, board, [first])
    original = _search(database, include_raw=True)[0]
    changed = first | {
        "title": "Junior Platform Engineer",
        "unused_provider_field": {"amount": 27000},
    }
    _ingest(database, board, [changed])
    _ingest(database, board, [changed])

    record = _search(database, include_raw=True)[0]
    assert record["id"] == original["id"]
    assert record["first_seen_at"] == original["first_seen_at"]
    assert record["last_seen_at"] > original["last_seen_at"]
    assert record["application_url"] == first["absolute_url"]
    assert record["sources"][0]["raw_record"] == changed
    assert (
        _search(
            database,
            query=DiscoveryQuery(
                text="SYNTHETIC engineering",
                locations=(IndiaLocation.BENGALURU,),
                stage="entry-level",
            ),
        )[0]["title"]
        == changed["title"]
    )

    totals = statistics(database)["totals"]
    assert (
        totals["opportunities"]
        == totals["opportunity_sources"]
        == totals["companies"]
        == 1
    )
    assert totals["opportunity_checks"] == totals["ingestion_runs"] == 3
    with Session(database) as session:
        payloads = tuple(
            session.scalars(
                select(OpportunityCheck.raw_record).order_by(OpportunityCheck.id)
            )
        )
    assert "internal_job_id" in payloads[0] and "unused_provider_field" in payloads[1]
    assert payloads[2] is None


def test_cross_source_exact_url_keeps_both_attributions_and_switches_to_active_link(
    database, boards
):
    gh, lv = boards
    original = "https://example.com/jobs/1?job=abc&gh_src=greenhouse"
    alternative = "https://example.com/jobs/1?job=abc&utm_medium=lever"
    _ingest(database, gh, [greenhouse(url=original)])
    _ingest(database, lv, [lever(url=alternative)])
    row = _search(database)[0]
    assert statistics(database)["totals"]["opportunities"] == 1
    assert row["application_url"] == original
    assert [record["application_url"] for record in row["sources"]] == [
        original,
        alternative,
    ]
    assert row["company"] == "Synthetic Engineering"

    _ingest(database, gh, [], mode="revalidate")
    _ingest(database, gh, [], mode="revalidate")
    row = _search(database)[0]
    assert row["status"] == "active"
    assert row["application_url"] == alternative
    assert [record["available"] for record in row["sources"]] == [True, False]


def test_cross_source_equal_description_and_location_merges_across_distinct_urls(
    database, boards
):
    gh, lv = boards
    _ingest(database, gh, [greenhouse()])
    _ingest(database, lv, [lever(url="https://example.com/alternate-job")])
    assert statistics(database)["totals"]["opportunities"] == 1
    assert {source["provider"] for source in _search(database)[0]["sources"]} == {
        "greenhouse",
        "lever",
    }


def test_ambiguous_matches_do_not_merge(database, boards):
    gh, lv = boards
    _ingest(
        database,
        gh,
        [
            greenhouse(1, "https://example.com/jobs/1"),
            greenhouse(2, "https://example.com/jobs/2"),
        ],
    )
    _ingest(database, lv, [lever(url="https://example.com/other-job")])
    assert statistics(database)["totals"]["opportunities"] == 3


def test_same_url_across_unrelated_companies_does_not_merge(database, boards):
    gh, lv = boards
    unrelated = lv.model_copy(update={"company": "Synthetic Engineering Limited"})
    _ingest(database, gh, [greenhouse()])
    _ingest(database, unrelated, [lever()])
    totals = statistics(database)["totals"]
    assert totals["companies"] == totals["opportunities"] == 2


def test_curated_company_key_links_verified_name_variations(database, boards):
    gh, lv = boards
    _ingest(
        database, gh.model_copy(update={"company_key": "synthetic-co"}), [greenhouse()]
    )
    _ingest(
        database,
        lv.model_copy(
            update={
                "company": "Synthetic Engineering Limited",
                "company_key": "synthetic-co",
            }
        ),
        [lever()],
    )
    totals = statistics(database)["totals"]
    assert totals["companies"] == totals["opportunities"] == 1


def test_incomplete_responses_never_advance_missing_count(database, boards):
    board = boards[0]
    _ingest(database, board, [greenhouse()])
    _ingest(database, board, [], mode="revalidate")
    first_miss = _search(database)[0]
    assert first_miss["sources"][0]["consecutive_misses"] == 1

    failure = _ingest(database, board, [], mode="revalidate", status=503)
    malformed = {"id": 2, "description": "Synthetic record missing required fields"}
    partial = _ingest(database, board, [greenhouse(3), malformed])
    assert failure.status == "failed" and "HTTP 503" in failure.errors[0]
    assert partial.status == "partial" and partial.seen_count == 1
    assert failure.missing_count == partial.missing_count == 0
    result = _search(database, query=DiscoveryQuery(opportunity_id=first_miss["id"]))[0]
    assert result["sources"][0]["consecutive_misses"] == 1
    assert result["last_checked_at"] == first_miss["last_checked_at"]
    with Session(database) as session:
        logs = list(session.scalars(select(IngestionError).order_by(IngestionError.id)))
        assert [entry.kind for entry in logs] == ["fetch", "record"]
        assert "Synthetic record missing required fields" in logs[1].raw_record

    second_miss = _ingest(database, board, [], mode="revalidate")
    assert second_miss.missing_count == 2
    assert all(row["id"] != first_miss["id"] for row in _search(database))
    assert [row["id"] for row in _search(database, status="unavailable")] == [
        first_miss["id"]
    ]
    assert statistics(database)["unavailable"] == 1

    _ingest(database, board, [greenhouse()], mode="revalidate")
    recovered = _search(
        database, query=DiscoveryQuery(opportunity_id=first_miss["id"])
    )[0]
    assert recovered["id"] == first_miss["id"]
    assert recovered["sources"][0]["consecutive_misses"] == 0


def test_revalidation_refreshes_existing_ids_without_importing_new_ones(
    database, boards
):
    board = boards[0]
    _ingest(database, board, [greenhouse()])
    assert [item.key for item in revalidation_boards(database)] == [board.key]
    run = _ingest(
        database,
        board,
        [
            greenhouse(title="Updated Platform Engineer"),
            greenhouse(2, "https://example.com/jobs/2"),
        ],
        mode="revalidate",
    )
    assert (run.raw_count, run.seen_count) == (2, 1)
    assert [row["title"] for row in _search(database)] == ["Updated Platform Engineer"]


def test_replaying_committed_snapshot_and_finishing_out_of_order_do_not_apply_twice(
    database, boards
):
    board = boards[0]
    (older,) = begin_runs(database, (board,), "import")
    (newer,) = begin_runs(database, (board,), "import")
    new_snapshot = _snapshot(board, [greenhouse(title="Current title")])
    assert finish_run(database, newer, new_snapshot).status == "ok"
    assert finish_run(database, newer, new_snapshot).status == "ok"
    assert finish_run(database, older, _snapshot(board, [])).status == "superseded"
    assert _search(database)[0]["title"] == "Current title"
    assert statistics(database)["totals"]["opportunity_checks"] == 1


def test_old_last_seen_is_stale_but_stays_active(database, boards):
    board = boards[0]
    _ingest(database, board, [greenhouse()])
    with Session(database) as session, session.begin():
        source = session.scalars(select(OpportunitySourceRow)).one()
        source.last_seen_at = datetime.now(UTC) - timedelta(days=8)
        # Set the canonical clock to replay an old stored observation.
        from nextmove_ai.storage.schema import OpportunityRow

        session.get_one(
            OpportunityRow, source.opportunity_id
        ).last_seen_at = source.last_seen_at
    _ingest(database, board, [], mode="revalidate", status=503)
    assert statistics(database)["stale_active"] == 1
    assert _search(database)[0]["stale"] is True


def test_board_write_failure_rolls_back_and_logs_error(database, boards):
    board = boards[0]
    _ingest(database, board, [greenhouse()])
    # PostgreSQL text cannot contain NUL. The first record in this snapshot
    # would update an existing listing, but both changes must roll back.
    result = _ingest(
        database,
        board,
        [
            greenhouse(title="Would change"),
            greenhouse(2, title="Invalid \x00 text"),
        ],
    )
    assert result.status == "failed"
    assert "Storing snapshot failed" in result.errors[0]
    assert _search(database)[0]["title"] == "Platform Engineer"
    totals = statistics(database)["totals"]
    assert totals["opportunity_checks"] == 1
    assert totals["ingestion_errors"] == 1


def test_monthly_stipend_filter_runs_before_limit(database, boards):
    _ingest(
        database,
        boards[0],
        [
            greenhouse(
                1,
                "https://example.com/jobs/1",
                title="Test Intern A",
                content="<p>Stipend: INR 9000 per month</p>",
            ),
            greenhouse(
                2,
                "https://example.com/jobs/2",
                title="Test Intern B",
                content="<p>Stipend: INR 20000 per month</p>",
            ),
            greenhouse(3, "https://example.com/jobs/3", title="Test Intern C"),
            greenhouse(
                4,
                "https://example.com/jobs/4",
                title="Test Intern D",
                content="<p>Salary: USD 30000 annually</p>",
            ),
        ],
    )
    results = _search(
        database, query=DiscoveryQuery(limit=1, min_monthly_stipend_inr=15000)
    )
    assert [row["title"] for row in results] == ["Test Intern B"]
