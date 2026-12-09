"""Offline tests with synthetic postings. No fixture represents a real listing."""

import asyncio
from collections.abc import Callable
from decimal import Decimal

import httpx
import pytest

from nextmove_ai.discovery.models import (
    Board,
    CareerStage,
    DiscoveryReport,
    EmploymentType,
    IndiaLocation,
    Provider,
    WorkMode,
)
from nextmove_ai.discovery.service import DiscoveryQuery, discover
from nextmove_ai.discovery.sources.base import JsonHttpClient
from nextmove_ai.discovery.sources.lever import LeverSource


@pytest.fixture
def synthetic_boards() -> tuple[Board, ...]:
    return (
        Board(
            key="test-greenhouse",
            company="Synthetic Greenhouse Company",
            provider=Provider.GREENHOUSE,
            slug="synthetic-test",
            board_url="https://job-boards.greenhouse.io/synthetic-test",
        ),
        Board(
            key="test-lever",
            company="Synthetic Lever Company",
            provider=Provider.LEVER,
            slug="synthetic-test",
            board_url="https://jobs.lever.co/synthetic-test",
        ),
        Board(
            key="test-ashby",
            company="Synthetic Ashby Company",
            provider=Provider.ASHBY,
            slug="synthetic-test",
            board_url="https://jobs.ashbyhq.com/synthetic-test",
        ),
    )


@pytest.fixture
def synthetic_payloads() -> dict[str, dict]:
    return {
        "boards-api.greenhouse.io": {
            "jobs": [
                {
                    "id": 17,
                    "title": "Software Intern",
                    "absolute_url": "https://job-boards.greenhouse.io/synthetic-test/jobs/17?gh_jid=17",
                    "location": {"name": "Bangalore"},
                    "content": "&lt;p&gt;Eligibility: Currently enrolled in B.Tech&lt;/p&gt;"
                    "&lt;p&gt;Stipend: ₹15,000 per month&lt;/p&gt;",
                    "first_published": "2026-12-01T10:00:00Z",
                    "updated_at": "2026-12-02T10:00:00Z",
                }
            ],
            "meta": {"total": 1},
        },
        "api.lever.co": [
            {
                "id": "synthetic-fresher",
                "text": "Graduate Engineer Trainee",
                "hostedUrl": "https://jobs.lever.co/synthetic-test/synthetic-fresher",
                "applyUrl": "https://jobs.lever.co/synthetic-test/synthetic-fresher/apply",
                "categories": {
                    "location": "London",
                    "commitment": "Employee: Full Time",
                    "allLocations": ["London", "Pune, India"],
                },
                "country": "GB",
                "workplaceType": "hybrid",
                "descriptionPlain": "Synthetic example.",
                "lists": [
                    {
                        "text": "Requirements",
                        "content": "<ul><li>0–2 years of experience</li></ul>",
                    }
                ],
                "salaryRange": {
                    "min": 400000,
                    "max": 500000,
                    "currency": "INR",
                    "interval": "per-year",
                },
                "createdAt": 1796722000000,
            }
        ],
        "api.ashbyhq.com": {
            "jobs": [
                {
                    "title": "Junior Backend Engineer",
                    "location": "Remote",
                    "descriptionPlain": "This role is open to candidates based in India.",
                    "isListed": True,
                    "isRemote": True,
                    "employmentType": "FullTime",
                    "jobUrl": "https://jobs.ashbyhq.com/synthetic-test/synthetic-job",
                    "applyUrl": "https://jobs.ashbyhq.com/synthetic-test/synthetic-job/application",
                    "publishedAt": "2026-12-02T10:00:00Z",
                    "compensation": {
                        "compensationTiers": [
                            {
                                "components": [
                                    {
                                        "compensationType": "Salary",
                                        "minValue": 600000,
                                        "currencyCode": "INR",
                                        "interval": "1 YEAR",
                                    },
                                    {
                                        "compensationType": "Bonus",
                                        "minValue": 50000,
                                        "currencyCode": "INR",
                                    },
                                ]
                            }
                        ]
                    },
                },
                {"isListed": False, "title": "Unlisted synthetic posting"},
            ]
        },
    }


def _run(
    boards: tuple[Board, ...],
    handler: Callable[[httpx.Request], httpx.Response],
    query: DiscoveryQuery | None = None,
) -> tuple[DiscoveryReport, list[float]]:
    sleeps: list[float] = []

    async def record_sleep(delay: float) -> None:
        sleeps.append(delay)

    async def collect() -> DiscoveryReport:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await discover(
                boards,
                JsonHttpClient(client, sleep=record_sleep),
                query or DiscoveryQuery(limit=0),
            )

    return asyncio.run(collect()), sleeps


def test_provider_mapping_and_counts(synthetic_boards, synthetic_payloads) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        return httpx.Response(200, json=synthetic_payloads[request.url.host])

    report, sleeps = _run(synthetic_boards, respond)
    assert not sleeps
    assert report.counts.total == report.counts.india == 3
    assert report.counts.india_internships == 1
    assert report.counts.india_freshers == 1
    assert report.counts.india_entry_level == 2
    assert [source.status for source in report.sources] == ["ok", "ok", "ok"]
    assert report.sources[2].skipped_unlisted == 1
    assert report.sources[2].raw_count == 2
    assert all(
        result.listing_status == "published"
        and result.retrieved_at.utcoffset().total_seconds() == 0
        for result in report.results
    )

    greenhouse, lever, ashby = report.results
    assert greenhouse.external_id == "17"
    assert greenhouse.career_stage == CareerStage.INTERNSHIP
    assert greenhouse.india_locations == (IndiaLocation.BENGALURU,)
    assert greenhouse.country == "IN"
    assert greenhouse.work_mode == WorkMode.UNKNOWN
    assert greenhouse.eligibility_requirements == (
        "Eligibility: Currently enrolled in B.Tech",
    )
    assert greenhouse.compensation[0].description == "Stipend: ₹15,000 per month"
    assert str(greenhouse.source_url).endswith("jobs/17?gh_jid=17")
    assert greenhouse.application_url == greenhouse.source_url
    assert greenhouse.published_at.day == 1

    assert lever.country == "GB"
    assert lever.india_locations == (IndiaLocation.PUNE,)
    assert lever.work_mode == WorkMode.HYBRID
    assert lever.employment_type == EmploymentType.FULL_TIME
    assert lever.fresher_eligible is True
    assert lever.required_experience == "0–2 years"
    assert lever.compensation[0].minimum == Decimal(400000)
    assert lever.published_at is None
    assert str(lever.application_url).endswith("/apply")

    assert ashby.external_id == "synthetic-job"
    assert ashby.india_locations == (IndiaLocation.REMOTE_INDIA,)
    assert (
        ashby.remote_india_evidence == "This role is open to candidates based in India."
    )
    assert ashby.country is None
    assert ashby.fresher_eligible is None
    assert len(ashby.compensation) == 1
    assert ashby.compensation[0].minimum == Decimal(600000)
    assert str(ashby.application_url).endswith("/application")


def test_filtering_keeps_source_counts_and_stable_ids(
    synthetic_boards, synthetic_payloads
) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=synthetic_payloads[request.url.host])

    query = DiscoveryQuery(
        locations=(IndiaLocation.PUNE,), stage="fresher", text="graduate"
    )
    report, _ = _run(synthetic_boards, respond, query)
    assert report.matched == 1
    assert report.counts.total == 3
    job = report.results[0]
    lookup, _ = _run(synthetic_boards, respond, DiscoveryQuery(opportunity_id=job.id))
    assert [result.id for result in lookup.results] == [job.id]


def test_unavailable_board_and_bad_record_keep_other_results(
    synthetic_boards, synthetic_payloads
) -> None:
    attempts: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        attempts.append(host)
        if host == "boards-api.greenhouse.io":
            return httpx.Response(404)
        if host == "api.ashbyhq.com":
            payload = synthetic_payloads[host]
            return httpx.Response(
                200, json={"jobs": [*payload["jobs"], {"title": "bad row"}]}
            )
        return httpx.Response(200, json=synthetic_payloads[host])

    report, sleeps = _run(synthetic_boards, respond)
    assert [source.status for source in report.sources] == ["failed", "ok", "partial"]
    assert "HTTP 404" in report.sources[0].error
    assert "jobUrl" in report.sources[2].issues[0]
    assert attempts.count("boards-api.greenhouse.io") == 1
    assert report.counts.total == 2
    assert not sleeps


@pytest.mark.parametrize(
    ("body", "error"),
    [
        (b"<html>not JSON</html>", "Invalid JSON"),
        (b'{"listings":[]}', "Expected a JSON list"),
        (b"[]", "Expected a JSON object"),
    ],
)
def test_malformed_board_envelope_is_a_failure(synthetic_boards, body, error) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body)

    report, sleeps = _run(synthetic_boards[:1], respond)
    assert report.sources[0].status == "failed"
    assert error in report.sources[0].error
    assert not sleeps


def test_retries_rate_limit_and_timeout(synthetic_boards) -> None:
    calls = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "3"})
        if calls == 2:
            raise httpx.ReadTimeout("Synthetic timeout", request=request)
        return httpx.Response(200, json={"jobs": []})

    report, sleeps = _run(synthetic_boards[:1], respond)
    assert calls == 3
    assert sleeps == [3, 1]
    assert report.sources[0].status == "ok"
    assert report.counts.total == 0


def test_long_rate_limit_reports_failure_without_early_retry(synthetic_boards) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "120"})

    report, sleeps = _run(synthetic_boards[:1], respond)
    assert not sleeps
    assert report.sources[0].status == "failed"
    assert "Retry-After" in report.sources[0].error


def test_lever_offsets_and_partial_results_after_retry_exhaustion(
    synthetic_boards, synthetic_payloads, monkeypatch
) -> None:
    monkeypatch.setattr(LeverSource, "page_size", 1)
    offsets = []

    def respond(request: httpx.Request) -> httpx.Response:
        offsets.append(request.url.params["skip"])
        if offsets[-1] == "0":
            return httpx.Response(200, json=synthetic_payloads["api.lever.co"])
        return httpx.Response(503)

    report, sleeps = _run(synthetic_boards[1:2], respond)
    assert offsets == ["0", "1", "1", "1"]
    assert sleeps == [0.5, 1]
    assert report.sources[0].status == "partial"
    assert "exhausted 3 attempts" in report.sources[0].error
    assert report.counts.total == 1


def test_lever_continues_pagination_until_short_page(
    synthetic_boards, synthetic_payloads, monkeypatch
) -> None:
    monkeypatch.setattr(LeverSource, "page_size", 1)
    offsets = []

    def respond(request: httpx.Request) -> httpx.Response:
        offset = int(request.url.params["skip"])
        offsets.append(offset)
        if offset == 2:
            return httpx.Response(200, json=[])
        row = synthetic_payloads["api.lever.co"][0] | {"id": f"synthetic-{offset}"}
        return httpx.Response(200, json=[row])

    report, _ = _run(synthetic_boards[1:2], respond)
    assert offsets == [0, 1, 2]
    assert report.sources[0].status == "ok"
    assert report.counts.total == 2


def test_greenhouse_pay_transparency_is_opt_in(
    synthetic_boards, synthetic_payloads
) -> None:
    board = synthetic_boards[0].model_copy(update={"greenhouse_pay_transparency": True})

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/17"):
            assert request.url.params["pay_transparency"] == "true"
            return httpx.Response(
                200,
                json={
                    "pay_input_ranges": [
                        {
                            "min_cents": 100000,
                            "max_cents": 220000,
                            "currency_type": "USD",
                        }
                    ]
                },
            )
        assert request.url.params["content"] == "true"
        return httpx.Response(200, json=synthetic_payloads[request.url.host])

    report, _ = _run((board,), respond)
    assert report.sources[0].status == "ok"
    assert report.results[0].compensation[0].minimum == Decimal(1000)


def test_greenhouse_detail_failure_preserves_listing(
    synthetic_boards, synthetic_payloads
) -> None:
    board = synthetic_boards[0].model_copy(update={"greenhouse_pay_transparency": True})

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/17"):
            return httpx.Response(404)
        return httpx.Response(200, json=synthetic_payloads[request.url.host])

    report, _ = _run((board,), respond)
    assert report.sources[0].status == "partial"
    assert "HTTP 404" in report.sources[0].issues[0]
    assert report.counts.total == 1
    assert report.results[0].compensation[0].description == "Stipend: ₹15,000 per month"


def test_boards_can_wait_for_http_concurrently(synthetic_boards) -> None:
    async def collect() -> DiscoveryReport:
        ashby_started = asyncio.Event()

        async def respond(request: httpx.Request) -> httpx.Response:
            if request.url.host == "boards-api.greenhouse.io":
                await asyncio.wait_for(ashby_started.wait(), timeout=2)
            elif request.url.host == "api.ashbyhq.com":
                ashby_started.set()
            return httpx.Response(200, json={"jobs": []})

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await discover(
                (synthetic_boards[0], synthetic_boards[2]),
                JsonHttpClient(client),
                DiscoveryQuery(),
            )

    report = asyncio.run(collect())
    assert [source.status for source in report.sources] == ["ok", "ok"]


def test_duplicate_source_rows_are_counted_once(
    synthetic_boards, synthetic_payloads
) -> None:
    payload = synthetic_payloads["boards-api.greenhouse.io"]
    row = payload["jobs"][0]

    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"jobs": [row, row], "meta": {"total": 2}})

    report, _ = _run(synthetic_boards[:1], respond)
    assert report.counts.total == 1
    assert report.sources[0].raw_count == 2
    assert report.sources[0].status == "partial"
    assert "Duplicate source ID 17" in report.sources[0].issues[0]


def test_ashby_respects_compensation_display_flag(
    synthetic_boards, synthetic_payloads
) -> None:
    job = synthetic_payloads["api.ashbyhq.com"]["jobs"][0] | {
        "shouldDisplayCompensationOnJobPostings": False
    }

    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"jobs": [job]})

    report, _ = _run(synthetic_boards[2:], respond)
    assert report.sources[0].status == "ok"
    assert not report.results[0].compensation
