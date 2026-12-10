"""Exercise 100 synthetic ATS boards in an isolated PostgreSQL schema."""

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from time import perf_counter
from uuid import uuid4

import httpx
from sqlalchemy import update
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from nextmove_ai.discovery.sources.base import JsonHttpClient
from nextmove_ai.source_intelligence.discovery import record_link
from nextmove_ai.source_intelligence.models import EmployerSeed, PermissionDecision
from nextmove_ai.source_intelligence.registry import coverage, decide, registered_boards
from nextmove_ai.source_intelligence.schema import SourceCandidate
from nextmove_ai.storage.database import migrate_database, open_database
from nextmove_ai.storage.ingestion import ingest

BOARD_COUNT = 100
JOBS_PER_BOARD = 10


def synthetic_board(request: httpx.Request) -> httpx.Response:
    assert request.url.host == "boards-api.greenhouse.io"
    slug = request.url.path.split("/")[-2]
    listings = [
        {
            "id": number,
            "title": f"Synthetic engineering internship {number}",
            "absolute_url": f"https://job-boards.greenhouse.io/{slug}/jobs/{number}",
            "location": {"name": "Bengaluru, India"},
        }
        for number in range(1, JOBS_PER_BOARD + 1)
    ]
    return httpx.Response(
        200, json={"jobs": listings, "meta": {"total": len(listings)}}
    )


async def benchmark(engine):
    now, actor = datetime.now(UTC), uuid4()
    policy = PermissionDecision(
        status="authorized",
        reference="Benchmark-only synthetic grant",
        catalogue_display=True,
        commercial_display=True,
        expires_at=now + timedelta(days=1),
        takedown_reference="Benchmark-only synthetic reference",
    )
    for number in range(BOARD_COUNT):
        key = f"synthetic-{number}"
        origin = f"https://{key}.example/careers"
        record_link(
            engine,
            EmployerSeed(
                key=key,
                employer=f"Synthetic employer {number}",
                official_url=origin,
                identity_reference="Benchmark-only synthetic identity",
                inspection_reference="No external requests; synthetic provider responses",
            ),
            origin,
            f"https://job-boards.greenhouse.io/{key}",
        )
        candidate = f"{key}-greenhouse-{key}"
        # Prepared verification fixtures avoid measuring network requests or implying provider approval.
        with Session(engine) as session, session.begin():
            session.execute(
                update(SourceCandidate)
                .where(SourceCandidate.key == candidate)
                .values(verified_at=now, state="verified")
            )
        decide(engine, candidate, policy, actor)
    boards = registered_boards(engine)
    collection_start = perf_counter()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(synthetic_board)
    ) as client:
        runs = await ingest(engine, boards, JsonHttpClient(client), "import")
    collection_seconds = perf_counter() - collection_start
    coverage_start = perf_counter()
    result = coverage(engine)
    elapsed = perf_counter() - coverage_start
    assert len(runs) == BOARD_COUNT and all(run.status == "ok" for run in runs)
    assert result["india_based"] == BOARD_COUNT * JOBS_PER_BOARD
    return {
        "source": "synthetic fixtures only; no external requests or real source grants",
        "boards": len(boards),
        "records_per_board": JOBS_PER_BOARD,
        "unique_india_listings": result["india_based"],
        "collection_and_storage_seconds": round(collection_seconds, 3),
        "coverage_seconds": round(elapsed, 3),
    }


def main():
    os.environ["NEXTMOVE_SOURCE_POLICY_REQUIRED"] = "true"
    url = os.environ["NEXTMOVE_TEST_DATABASE_URL"]
    schema = f"nextmove_capacity_{uuid4().hex}"
    admin = open_database(url)
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    engine = open_database(
        url, connect_args={"options": f"-csearch_path={schema},public"}
    )
    try:
        migrate_database(engine)
        print(json.dumps(asyncio.run(benchmark(engine)), indent=2))
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()


if __name__ == "__main__":
    main()
