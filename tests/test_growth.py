"""Public retrieval, profile evidence, and strict citation-grounding regression tests."""

import asyncio
import json
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import numpy as np
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from nextmove_ai.discovery.models import Board, IndiaLocation, Provider
from nextmove_ai.discovery.sources.base import JsonHttpClient
from nextmove_ai.growth.answers import (
    Action,
    AnswerPlan,
    FactChoice,
    GroundingError,
    SuggestionChoice,
    answer,
    assemble_context,
    validate_plan,
)
from nextmove_ai.growth.chunking import chunk_document
from nextmove_ai.growth.models import Filters, GapState, Passage, RetrievalMethod
from nextmove_ai.growth.provider import OpenAIComposer
from nextmove_ai.growth.retrieval import refresh_index, retrieve
from nextmove_ai.growth.schema import GrowthChunk
from nextmove_ai.growth.service import analyze_growth
from nextmove_ai.profile.models import EvidenceReview, ProjectInput, ReviewDecision
from nextmove_ai.profile.service import (
    create_user,
    ingest_project,
    record_skill_claim,
    review_evidence,
)
from nextmove_ai.recommendations.embeddings import DIMENSIONS
from nextmove_ai.storage.ingestion import ingest

_NOW = datetime(2026, 12, 8, tzinfo=UTC)
_BOARD = Board(
    key="synthetic-growth",
    company="Synthetic Growth Employer",
    provider=Provider.GREENHOUSE,
    slug="synthetic-growth",
    board_url="https://job-boards.greenhouse.io/synthetic-growth",
)


def _job(external_id=1, title="Backend Engineer", location="Bengaluru", content=None):
    description = content or (
        "<p>Must-have skills</p><p>Python, FastAPI and PostgreSQL</p>"
        "<p>Experience</p><p>2–4 years building production APIs.</p>"
        "<p>Nice-to-haves</p><p>Docker and PostgreSQL</p>"
        "<p>Responsibilities</p><p>Build an inventory service with transactional APIs.</p>"
    )
    return {
        "id": external_id,
        "title": title,
        "location": {"name": location},
        "absolute_url": f"https://job-boards.greenhouse.io/synthetic-growth/jobs/{external_id}",
        "content": description,
    }


def _sync_source(database, rows):
    async def run():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"jobs": rows})
        )
        async with httpx.AsyncClient(transport=transport) as client:
            return await ingest(database, (_BOARD,), JsonHttpClient(client), "import")

    assert asyncio.run(run())[0].status == "ok"


class _TestEmbedder:
    key = "fixtures:keywords-v1"

    def __init__(self):
        self.encoded = 0

    def encode(self, texts):
        self.encoded += len(texts)
        matrix = np.zeros((len(texts), DIMENSIONS), dtype=np.float32)
        for row, text in zip(matrix, texts, strict=True):
            words = text.casefold()
            row[0] = 1
            row[1] = words.count("python") + words.count("inventory")
            row[2] = words.count("react") + words.count("frontend")
        return matrix


def test_chunking_preserves_exact_offsets_and_sections():
    description = (
        "Introduction\n\n"
        + "A sample task for the synthetic job. " * 90
        + "\nRequirements:\nPython and PostgreSQL."
    )
    chunks = chunk_document(description, size=130, overlap=30)
    assert len(chunks) > 10
    assert [chunk.ordinal for chunk in chunks] == list(range(len(chunks)))
    assert all(
        description[chunk.start : chunk.end] == chunk.text and len(chunk.text) <= 130
        for chunk in chunks
    )
    assert chunks[-1].heading == "requirements"
    assert chunks[-1].text.endswith("Python and PostgreSQL.")
    assert any(left.end > right.start for left, right in zip(chunks, chunks[1:]))


def test_postgres_retrieval_modes_scope_and_index_reuse(database):
    _sync_source(
        database,
        [
            _job(),
            _job(
                2,
                "Frontend Engineer",
                "Mumbai",
                "<p>Requirements: React and browser rendering.</p>",
            ),
        ],
    )
    embedder = _TestEmbedder()
    initial = refresh_index(database, embedder=embedder)
    assert initial.opportunities == 2 and initial.chunks >= 3
    refresh_index(database)
    following = refresh_index(database, embedder=embedder)
    assert following.embeddings_computed == 0
    assert embedder.encoded == initial.chunks

    scope = Filters(location=IndiaLocation.BENGALURU)
    for method in RetrievalMethod:
        result = retrieve(
            database,
            "Python inventory API",
            filters=scope,
            embedder=embedder,
            method=method,
        )
        assert (
            result.available_opportunities
            == result.indexed_opportunities
            == result.embedded_opportunities
            == 1
        )
        assert result.passages and all(
            p.source_url.endswith("/jobs/1") for p in result.passages
        )
        assert len(result.passages) <= 2

    _sync_source(
        database, [_job(content="<p>Requirements: Go and queue processing.</p>")]
    )
    # All old observations are version-gated, including the board's first missing observation.
    # The other role is outside this location filter.
    with pytest.raises(ValueError, match="No current indexed passages"):
        retrieve(database, "Python inventory", filters=scope)
    changed = refresh_index(database, embedder=embedder)
    assert changed.embeddings_computed > 0
    found = retrieve(database, "Go queue", filters=scope)
    assert found.passages and "queue" in found.passages[0].excerpt
    _sync_source(database, [])
    _sync_source(database, [])
    refresh_index(database, embedder=embedder)
    with Session(database) as session:
        assert session.scalar(select(func.count()).select_from(GrowthChunk)) == 0


def test_hybrid_requires_a_real_embedding_index(database):
    _sync_source(database, [_job()])
    refresh_index(database)
    with pytest.raises(ValueError, match="No matching passage embeddings"):
        retrieve(
            database,
            "Python inventory API",
            embedder=_TestEmbedder(),
            method=RetrievalMethod.HYBRID,
        )


def test_market_cohort_gap_states_and_multiskill_projects(database):
    _sync_source(
        database,
        [
            _job(),
            _job(2, "Frontend Engineer", content="<p>Required skills: React.</p>"),
        ],
    )
    user = create_user(database)
    document = ingest_project(
        database,
        user,
        ProjectInput(
            title="Synthetic project",
            description="Built a Python service.",
            contribution_attested=True,
        ),
    )
    review_evidence(
        database,
        user,
        EvidenceReview(
            evidence_id=document.evidence[0].id, decision=ReviewDecision.ACCEPTED
        ),
    )
    record_skill_claim(database, user, "Postgres")
    report = analyze_growth(database, "Backend Engineer", user_id=user, min_sample=1)
    assert report.market.sample_size == 1
    assert report.market.coverage[0].board == _BOARD.key
    assert report.market.observed_to >= report.market.observed_from
    assert {row.skill for row in report.market.required_skills} == {
        "python",
        "fastapi",
        "postgresql",
    }
    assert {row.skill for row in report.market.preferred_skills} == {"docker"}
    assert report.market.experience[0].minimum_years == 2
    assert any(
        pair.skills == ("postgresql", "python")
        for pair in report.market.technology_combinations
    )
    states = {item.skill: item.state for item in report.gaps}
    assert states["python"] == GapState.SUPPORTED
    assert states["postgresql"] == GapState.INSUFFICIENT
    assert states["fastapi"] == GapState.MISSING
    project = report.projects[0]
    assert (
        len(project.addresses) >= 2
        and project.milestones
        and project.completion_evidence
    )
    assert all(item.source_url.endswith("/jobs/1") for item in project.motivated_by)
    sparse = analyze_growth(database, "Backend Engineer", user_id=user, min_sample=2)
    assert not sparse.market.sufficient_for_summary and not sparse.projects


def _passage(
    *,
    identifier=None,
    start=0,
    quote="Applicants use Python to build reliable backend services.",
):
    return Passage(
        opportunity_id=identifier or uuid4(),
        ordinal=0,
        title="Synthetic Backend Engineer",
        company="Synthetic Growth Employer",
        heading="requirements",
        excerpt=quote,
        start=start,
        end=start + len(quote),
        source_url="https://example.test/jobs/123",
        provider="greenhouse",
        board="synthetic-growth",
        observed_at=_NOW,
        score=0.8,
    )


def test_context_is_bounded_and_skips_duplicate_or_overlapping_spans():
    first = _passage()
    overlapping = _passage(
        identifier=first.opportunity_id,
        start=5,
        quote="More overlapping context within the same job excerpt.",
    )
    duplicate = _passage()
    independent = _passage(
        quote="A comparable job involves TypeScript for accessible interfaces."
    )
    sources = assemble_context((first, overlapping, duplicate, independent), budget=160)
    assert [item.passage for item in sources] == [first, independent]
    assert sum(len(item.passage.excerpt) for item in sources) <= 160


def test_extractive_answer_cites_verbatim_and_abstains_without_evidence():
    passage = _passage()
    result = answer("What are Python requirements for backend services?", (passage,))
    assert result.facts[0].quote in result.facts[0].attribution.excerpt
    assert result.suggestions[0].source_id == result.facts[0].source_id
    assert answer("What does astrophysical redshift mean?", (passage,)).insufficient
    assert answer("Python requirements", ()).insufficient


@pytest.mark.parametrize(
    ("source", "quote"),
    [
        ("E9", "Applicants use Python to build reliable backend services."),
        ("E1", "The employer guarantees an INR 60,000 monthly stipend."),
        ("E1", "Python"),
    ],
)
def test_validator_rejects_made_up_sources_or_unverifiable_quotes(source, quote):
    plan = AnswerPlan(
        insufficient=False,
        facts=[FactChoice(source_id=source, quote=quote)],
        suggestions=[],
    )
    with pytest.raises(GroundingError, match="unsupported"):
        validate_plan(plan, assemble_context((_passage(),)))


def test_suggestion_must_reference_a_factual_citation():
    first = _passage()
    context = assemble_context(
        (first, _passage(quote="Engineers use PostgreSQL to store job data safely."))
    )
    plan = AnswerPlan(
        insufficient=False,
        facts=[FactChoice(source_id="E1", quote=first.excerpt)],
        suggestions=[SuggestionChoice(source_id="E2", action=Action.PRACTICE)],
    )
    with pytest.raises(GroundingError, match="suggestion"):
        validate_plan(plan, context)


def test_mocked_openai_adapter_sends_only_public_context_and_validates_output():
    passage = _passage()

    def respond(request):
        payload = json.loads(request.content)
        assert str(request.url) == "https://api.openai.com/v1/responses"
        assert request.headers["authorization"] == "Bearer fixture-key"
        assert payload["store"] is False
        assert {"question", "sources"} == set(json.loads(payload["input"]))
        plan = {
            "insufficient": False,
            "facts": [{"source_id": "E1", "quote": passage.excerpt}],
            "suggestions": [],
        }
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": json.dumps(plan)}],
                    }
                ],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = answer(
            "Python requirements",
            (passage,),
            OpenAIComposer(client, api_key="fixture-key", model="fixture-model"),
        )
    assert result.facts[0].attribution.source_url == passage.source_url


def test_provider_error_does_not_fall_back_silently():
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(403))
    ) as client:
        with pytest.raises(GroundingError, match="HTTP 403"):
            answer(
                "Python requirements",
                (_passage(),),
                OpenAIComposer(client, api_key="fixture-key", model="fixture-model"),
            )
