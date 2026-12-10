"""Synthetic employer pages, ATS responses and written approval fixtures."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from nextmove_ai.api.app import create_app
from nextmove_ai.api.tokens import issue
from nextmove_ai.automation.queue import run_job
from nextmove_ai.discovery.categories import additional_requirements, category, inr_pay
from nextmove_ai.discovery.geography import india_scope
from nextmove_ai.discovery.models import Board, IndiaLocation, Location, WorkMode
from nextmove_ai.discovery.service import DiscoveryQuery
from nextmove_ai.discovery.sources.base import JsonHttpClient, SourceError
from nextmove_ai.profile.service import create_user
from nextmove_ai.source_intelligence.discovery import (
    identify_board,
    inspect_employer,
    record_link,
    validate_board,
)
from nextmove_ai.source_intelligence.models import EmployerSeed, PermissionDecision
from nextmove_ai.source_intelligence.registry import (
    coverage,
    decide,
    purge_expired,
    registered_boards,
)
from nextmove_ai.source_intelligence.schema import (
    CoverageSnapshot,
    SourceCandidate,
    SourceEvent,
)
from nextmove_ai.storage.ingestion import ingest
from nextmove_ai.storage.queries import search
from nextmove_ai.storage.schema import OpportunitySourceRow
from nextmove_ai.trust.urls import Observation

SEED = EmployerSeed(
    key="fixture",
    employer="Synthetic Engineering",
    official_url="https://employer.example/",
    career_urls=("https://employer.example/careers",),
    identity_reference="Synthetic identity fixture",
    inspection_reference="Synthetic permission fixture",
    board_validation_permitted=True,
)
KEY = "fixture-greenhouse-fixturelabs"
POSTING = {
    "id": 17,
    "title": "Software Engineering Intern",
    "absolute_url": "https://job-boards.greenhouse.io/fixturelabs/jobs/17",
    "location": {"name": "Bengaluru, India"},
    "content": "<p>PRIVATE-FIXTURE description text</p>",
}


def fixture_career_page(url, allowed_hosts, *, read_html):
    assert allowed_hosts == {"employer.example", "www.employer.example"}
    assert read_html
    return Observation(
        (url,),
        200,
        html='<a href="/careers">Careers</a>'
        '<iframe src="https://job-boards.greenhouse.io/fixturelabs"></iframe>'
        '<a href="https://jobs.ashbyhq.com.evil.example/fixture">Untrusted</a>',
    )


def fixture_transport(requests):
    def response(request):
        requests.append(str(request.url))
        assert request.url.host == "boards-api.greenhouse.io"
        return httpx.Response(200, json={"jobs": [POSTING], "meta": {"total": 1}})

    return httpx.MockTransport(response)


def approved(**kwargs):
    return PermissionDecision(
        status="authorized",
        reference="Synthetic signed approval fixture",
        expires_at=datetime.now(UTC) + timedelta(days=30),
        catalogue_display=True,
        commercial_display=True,
        takedown_reference="Synthetic takedown fixture",
        **kwargs,
    )


def discover_candidate(database):
    assert inspect_employer(database, SEED, probe=fixture_career_page)["new"] == 1


async def register_and_validate(database, client):
    discover_candidate(database)
    assert (await validate_board(database, KEY, client))["state"] == "verified"


def test_candidate_identification_requires_exact_ats_host():
    assert identify_board(SEED, "https://jobs.eu.lever.co/fixturelabs/123").lever_eu
    assert (
        identify_board(SEED, "https://jobs.ashbyhq.com/fixturelabs").slug
        == "fixturelabs"
    )
    assert identify_board(SEED, "https://jobs.ashbyhq.com.evil.example/fixture") is None
    with pytest.raises(ValueError, match="fully qualified DNS"):
        EmployerSeed.model_validate(
            SEED.model_dump() | {"career_urls": ["https://169.254.169.254/"]}
        )


def test_career_page_discovery_is_idempotent_and_flags_conflicting_identity(database):
    discover_candidate(database)
    assert inspect_employer(database, SEED, probe=fixture_career_page)["new"] == 0
    conflict = SEED.model_copy(update={"key": "different-employer"})
    assert (
        inspect_employer(database, conflict, probe=fixture_career_page)["ambiguous"]
        == 1
    )
    with Session(database) as session:
        assert session.scalar(select(func.count()).select_from(SourceCandidate)) == 1
        assert session.scalar(
            select(SourceEvent).where(SourceEvent.kind == "ambiguous_identity")
        )


def test_verification_permission_projection_refresh_and_revocation(
    database, monkeypatch
):
    async def exercise():
        monkeypatch.setenv("NEXTMOVE_SOURCE_POLICY_REQUIRED", "true")
        requests = []
        async with httpx.AsyncClient(transport=fixture_transport(requests)) as client:
            http = JsonHttpClient(client)
            await register_and_validate(database, http)
            assert registered_boards(database) == ()
            assert coverage(database)["verified_boards"] == 1
            with Session(database) as session:
                unapproved = Board.model_validate(
                    session.get_one(SourceCandidate, KEY).board
                )
            assert await ingest(database, (unapproved,), http, "import") == []
            assert len(requests) == 1
            decide(database, KEY, approved(), uuid4())
            (board,) = registered_boards(database)
            (run,) = await ingest(database, (board,), http, "import")
            assert run.status == "ok"
            assert await ingest(database, (board,), http, "import") == []
            assert len(requests) == 2
            (row,) = search(
                database,
                DiscoveryQuery(),
                status="active",
                display=True,
                include_raw=True,
            )
            assert row["description"] is None
            assert row["sources"][0]["raw_record"] is None
            assert row["india_locations"] == ["bengaluru"]
            assert coverage(database)["india_internships"] == 1
            result = decide(
                database,
                KEY,
                PermissionDecision(status="revoked", reference="Synthetic withdrawal"),
                uuid4(),
            )
            assert result["removed"] == 1
            assert not search(database, DiscoveryQuery(), status="all")
            assert await ingest(database, (board,), http, "import") == []
            assert len(requests) == 2

    asyncio.run(exercise())


def test_display_only_description_expires_and_never_enters_local_index(
    database, monkeypatch
):
    async def exercise():
        monkeypatch.setenv("NEXTMOVE_SOURCE_POLICY_REQUIRED", "true")
        async with httpx.AsyncClient(transport=fixture_transport([])) as client:
            http = JsonHttpClient(client)
            await register_and_validate(database, http)
            decide(database, KEY, approved(fields=frozenset({"description"})), uuid4())
            (run,) = await ingest(database, registered_boards(database), http, "import")
            assert run.status == "ok"
        (public,) = search(database, DiscoveryQuery(), status="active", display=True)
        (processing,) = search(database, DiscoveryQuery(), status="active")
        assert "PRIVATE-FIXTURE" in public["description"]
        assert processing["description"] is None
        with database.begin() as connection:
            connection.execute(
                update(OpportunitySourceRow).values(
                    retain_until=datetime.now(UTC) - timedelta(seconds=1)
                )
            )
        assert not search(database, DiscoveryQuery(), status="all")
        assert purge_expired(database) == 1
        assert purge_expired(database) == 0

    asyncio.run(exercise())


def test_source_operator_is_authenticated_and_server_allowlisted(database, monkeypatch):
    operator = create_user(database)
    participant = create_user(database)
    monkeypatch.setenv("NEXTMOVE_SOURCE_OPERATOR_IDS", str(operator))
    with TestClient(create_app(engine=database)) as client:
        assert client.get("/v1/source-admin/boards").status_code == 401
        token = issue(database, participant)
        headers = {"Authorization": f"Bearer {token}"}
        assert (
            client.get("/v1/source-admin/coverage", headers=headers).status_code == 403
        )
        assert (
            client.put(
                "/v1/source-admin/boards/no-such-board/permission",
                headers=headers,
                json={"status": "disabled", "reference": "fixture"},
            ).status_code
            == 403
        )
        token = issue(database, operator)
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get("/v1/source-admin/boards", headers=headers).json() == []
        assert (
            client.get("/v1/source-admin/coverage", headers=headers).status_code == 200
        )
        discover_candidate(database)
        denied = client.put(
            f"/v1/source-admin/boards/{KEY}/permission",
            headers=headers,
            json=approved().model_dump(mode="json"),
        )
        assert denied.status_code == 409


def test_coverage_job_is_idempotent(database, monkeypatch):
    monkeypatch.setenv("NEXTMOVE_AUTOMATION_CATALOG_ENABLED", "true")
    assert run_job(database, "source_coverage", "catalogue", "123") is None
    assert run_job(database, "source_coverage", "catalogue", "123") is None
    with Session(database) as session:
        assert session.scalar(select(func.count()).select_from(CoverageSnapshot)) == 1


def test_india_and_category_evidence():
    scope, _ = india_scope(
        (Location(name="Kolkata / Ahmedabad"),), WorkMode.HYBRID, None
    )
    assert set(scope) == {IndiaLocation.KOLKATA, IndiaLocation.AHMEDABAD}
    assert (
        india_scope((Location(name="Global remote"),), WorkMode.REMOTE, None)[0] == ()
    )
    assert (
        category("Software Intern", "internship", None, "Unpaid internship")
        == "unpaid-internship"
    )
    assert category("Software Intern", "internship", None, None) == "internship"
    assert category("AI Hackathon", "unknown", None, None) == "hackathon"
    assert (
        category("Software Intern", "internship", None, None, positive_pay=True)
        == "paid-internship"
    )
    assert (
        category(
            "Unpaid Intern", "internship", None, "Unpaid internship", positive_pay=True
        )
        == "internship"
    )


def test_reviewed_link_records_ownership_without_technical_or_catalogue_permission(
    database,
):
    restricted_seed = SEED.model_copy(update={"board_validation_permitted": False})
    result = record_link(
        database,
        restricted_seed,
        "https://employer.example/careers",
        POSTING["absolute_url"],
    )
    assert result == {"pages": 0, "failures": 0, "new": 1, "ambiguous": 0}
    report = coverage(database)
    assert (
        report["candidate_boards"],
        report["verified_boards"],
        report["authorized_boards"],
    ) == (1, 0, 0)


def test_compensation_and_requirements_only_use_explicit_evidence():
    assert inr_pay("Stipend: INR 25,000 to INR 30,000 per month") == (
        25000,
        30000,
        "month",
    )
    assert inr_pay("Stipend: ₹20k") == (None, None, None)
    requirements = additional_requirements(
        "Class of 2027 or 2028\nDuration: 12 weeks\nApply by 2027-04-15"
    )
    assert requirements.graduation_years == (2027, 2028)
    assert requirements.duration == "12 weeks"
    assert str(requirements.application_deadline) == "2027-04-15"
    assert additional_requirements("Apply by 2027-31-99").application_deadline is None


def test_long_retry_after_opens_provider_circuit():
    async def exercise():
        requests = []

        def throttle(request):
            requests.append(request)
            return httpx.Response(429, headers={"Retry-After": "120"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(throttle)) as client:
            http = JsonHttpClient(client)
            url = httpx.URL("https://boards-api.greenhouse.io/v1/boards/example/jobs")
            with pytest.raises(SourceError, match="Retry-After"):
                await http.get(url)
            with pytest.raises(SourceError, match="circuit open"):
                await http.get(url)
        assert len(requests) == 1

    asyncio.run(exercise())


def test_expired_catalogue_metadata_is_hidden_from_briefings_and_account_exports(
    database, monkeypatch
):
    from nextmove_ai.api.beta import _export
    from nextmove_ai.automation.schema import Notification, RecommendationSnapshot
    from nextmove_ai.automation.views import notifications

    async def exercise():
        monkeypatch.setenv("NEXTMOVE_SOURCE_POLICY_REQUIRED", "true")
        async with httpx.AsyncClient(transport=fixture_transport([])) as client:
            http = JsonHttpClient(client)
            await register_and_validate(database, http)
            decide(database, KEY, approved(), uuid4())
            await ingest(database, registered_boards(database), http, "import")
        (row,) = search(database, DiscoveryQuery(), status="active")
        owner = create_user(database)
        now = datetime.now(UTC)
        entries = [
            {
                "opportunity_id": str(row["id"]),
                "source_url": row["source_url"],
                "title": row["title"],
            }
        ]
        with Session(database) as session, session.begin():
            session.add(
                RecommendationSnapshot(user_id=owner, updated_at=now, entries=entries)
            )
            session.add(
                Notification(
                    user_id=owner,
                    key="briefing:fixture",
                    kind="briefing",
                    payload={"recommendations": entries},
                    created_at=now,
                )
            )
        assert notifications(database, owner)[0].data["recommendations"] == entries
        with database.begin() as connection:
            connection.execute(
                update(OpportunitySourceRow).values(
                    retain_until=now - timedelta(seconds=1)
                )
            )
        assert notifications(database, owner)[0].data["recommendations"] == []
        assert row["title"] not in "".join(_export(database, owner))

    asyncio.run(exercise())


def test_expired_canonical_attribution_cannot_hide_or_filter_a_live_duplicate(
    database, monkeypatch
):
    async def exercise():
        monkeypatch.setenv("NEXTMOVE_SOURCE_POLICY_REQUIRED", "true")
        lever_key = "fixture-lever-fixturelabs"
        record_link(
            database,
            SEED,
            "https://employer.example/careers",
            "https://jobs.lever.co/fixturelabs",
        )
        lever_record = {
            "id": "fixture-position",
            "text": POSTING["title"],
            "applyUrl": POSTING["absolute_url"],
            "hostedUrl": "https://jobs.lever.co/fixturelabs/fixture-position",
            "categories": {"location": "Pune, India", "commitment": "Internship"},
            "country": "IN",
        }

        def handler(request):
            if request.url.host == "api.lever.co":
                return httpx.Response(200, json=[lever_record])
            return httpx.Response(200, json={"jobs": [POSTING], "meta": {"total": 1}})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            http = JsonHttpClient(client)
            await register_and_validate(database, http)
            assert (await validate_board(database, lever_key, http))[
                "state"
            ] == "verified"
            decide(database, KEY, approved(), uuid4())
            decide(database, lever_key, approved(), uuid4())
            configs = {board.key: board for board in registered_boards(database)}
            await ingest(database, (configs[KEY],), http, "import")
            await ingest(database, (configs[lever_key],), http, "import")
        (row,) = search(database, DiscoveryQuery(), status="active")
        assert len(row["sources"]) == 2
        with database.begin() as connection:
            connection.execute(
                update(OpportunitySourceRow)
                .where(OpportunitySourceRow.external_id == "17")
                .values(retain_until=datetime.now(UTC) - timedelta(seconds=1))
            )
        (surviving,) = search(
            database, DiscoveryQuery(locations=(IndiaLocation.PUNE,)), status="active"
        )
        assert surviving["id"] == row["id"]
        assert surviving["location"] == "Pune, India"
        assert [link["provider"] for link in surviving["sources"]] == ["lever"]
        assert not search(
            database,
            DiscoveryQuery(locations=(IndiaLocation.BENGALURU,)),
            status="active",
        )

    asyncio.run(exercise())


def test_revoked_board_is_excluded_from_validation_without_network_requests(database):
    from nextmove_ai.source_intelligence.cli import pending_validation

    async def exercise():
        discover_candidate(database)
        assert KEY in pending_validation(database)
        decide(
            database,
            KEY,
            PermissionDecision(status="revoked", reference="Synthetic withdrawal"),
            uuid4(),
        )
        assert KEY not in pending_validation(database)
        requests = []
        async with httpx.AsyncClient(transport=fixture_transport(requests)) as client:
            with pytest.raises(ValueError, match="suspended"):
                await validate_board(database, KEY, JsonHttpClient(client))
        assert requests == []
        decide(
            database,
            KEY,
            PermissionDecision(
                status="permission_pending", reference="Synthetic inspection re-opened"
            ),
            uuid4(),
        )
        assert KEY in pending_validation(database)
        assert registered_boards(database) == ()

    asyncio.run(exercise())


def test_reviewed_csv_seeds_rank_india_engineering_first_and_require_reuse_reference(
    tmp_path,
):
    from nextmove_ai.source_intelligence.seeds import read_seeds

    directory = tmp_path / "reviewed.csv"
    header = "key,employer,official_url,identity_reference,inspection_reference,locations,disciplines,seed_origin,reuse_reference\n"
    generic = (
        "a,Synthetic Overseas,https://a.example/,fixture,fixture,London,Sales,manual,\n"
    )
    relevant = "z,Synthetic India,https://z.example/,fixture,fixture,Bengaluru|Pune,Software Engineering|AI,startup-export,Synthetic agreement\n"
    directory.write_text(header + generic + relevant)
    assert [seed.key for seed in read_seeds(directory)] == ["z", "a"]
    directory.write_text(header + relevant.replace("Synthetic agreement", ""))
    with pytest.raises(ValueError, match="written reuse reference"):
        read_seeds(directory)
