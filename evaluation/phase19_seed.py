"""Synthetic staging fixture. Run only in an isolated test stack."""

import asyncio
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from time import perf_counter
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from nextmove_ai.api.tokens import issue
from nextmove_ai.discovery.service import DiscoveryQuery
from nextmove_ai.discovery.sources.base import JsonHttpClient
from nextmove_ai.profile.models import CareerPreferences, ProfileInfo
from nextmove_ai.profile.service import (
    create_user,
    record_skill_claim,
    set_career_preferences,
)
from nextmove_ai.source_intelligence.discovery import record_link
from nextmove_ai.source_intelligence.models import EmployerSeed, PermissionDecision
from nextmove_ai.source_intelligence.registry import decide, registered_boards
from nextmove_ai.source_intelligence.schema import SourceCandidate
from nextmove_ai.storage.database import open_database
from nextmove_ai.storage.ingestion import ingest
from nextmove_ai.storage.queries import search
from nextmove_ai.storage.schema import IngestionRun

url = urlsplit(os.environ.get("NEXTMOVE_SITE_URL", ""))
if url.scheme != "http" or url.hostname != "127.0.0.1":
    raise SystemExit("Use a disposable loopback staging stack.")

engine = open_database()
owner = create_user(
    engine,
    ProfileInfo(
        name="Phase 17 Browser Fixture",
        professional_experience_years=0,
        work_authorized_countries=("IN",),
    ),
)
set_career_preferences(
    engine, owner, CareerPreferences(target_roles=("Backend Engineer",))
)
record_skill_claim(engine, owner, "FastAPI")
key = "synthetic-p17"
candidate = f"{key}-greenhouse-{key}"
board = f"https://job-boards.greenhouse.io/{key}"
origin = "https://synthetic-p17.example/careers"
now = datetime.now(UTC)
needs_seed = not registered_boards(engine)
if needs_seed:
    record_link(
        engine,
        EmployerSeed(
            key=key,
            employer="Synthetic Phase 17 Employer",
            official_url=origin,
            identity_reference="Synthetic verification fixture",
            inspection_reference="No live source calls",
        ),
        origin,
        board,
    )
    with Session(engine) as session, session.begin():
        session.execute(
            update(SourceCandidate)
            .where(SourceCandidate.key == candidate)
            .values(verified_at=now, state="verified")
        )
    decide(
        engine,
        candidate,
        PermissionDecision(
            status="authorized",
            reference="Synthetic browser fixture only",
            expires_at=now + timedelta(days=1),
            catalogue_display=True,
            commercial_display=True,
            local_index=True,
            fields={"description", "eligibility", "compensation"},
            takedown_reference="Synthetic fixture",
        ),
        owner,
    )


async def collect(mode):
    posting = {
        "id": 1701,
        "title": "Synthetic Backend Engineer Internship",
        "absolute_url": f"{board}/jobs/1701",
        "location": {"name": "Pune, India"},
        "content": "<p>Required skills: Python and FastAPI.</p><p>No prior experience required.</p><p>Preferred skills: Docker.</p><p>Duration: 3 months.</p><p>Stipend: INR 18000 monthly.</p>",
    }
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"jobs": [posting]})
        )
    ) as client:
        boards = tuple(
            item
            for item in registered_boards(engine)
            if item.provider == "greenhouse" and item.slug == key
        )
        assert len(boards) == 1, "The exclusive synthetic fixture board is required."
        if mode == "revalidate":
            # Make this fixture due without bypassing the service's refresh policy.
            with Session(engine) as session, session.begin():
                board_id = session.scalar(
                    select(SourceCandidate.board_id).where(
                        SourceCandidate.key == candidate
                    )
                )
                assert board_id is not None
                session.execute(
                    update(IngestionRun)
                    .where(IngestionRun.board_id == board_id)
                    .values(started_at=datetime.now(UTC) - timedelta(days=2))
                )
        started = perf_counter()
        result = await ingest(engine, boards, JsonHttpClient(client), mode)
        assert len(result) == 1 and result[0].status == "ok"
        return round((perf_counter() - started) * 1000, 2)


if needs_seed:
    asyncio.run(collect("import"))
if sys.argv[1:] == ["refresh"]:
    print(
        json.dumps(
            {
                "runs": 3,
                "mode": "synthetic_revalidation",
                "latency_ms": [asyncio.run(collect("revalidate")) for _ in range(3)],
            }
        )
    )
    raise SystemExit(0)

matches = search(
    engine, DiscoveryQuery(text="Synthetic Backend", limit=2), status="active"
)
assert len(matches) == 1
print(json.dumps({"id": str(matches[0]["id"]), "token": issue(engine, owner, hours=1)}))
