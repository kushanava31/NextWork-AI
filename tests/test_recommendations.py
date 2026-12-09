"""Deterministic ranking, evidence and pgvector regression tests."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import numpy as np
import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from nextmove_ai.discovery.models import (
    Board,
    Compensation,
    EmploymentType,
    IndiaLocation,
    Provider,
    WorkMode,
)
from nextmove_ai.discovery.sources.base import JsonHttpClient
from nextmove_ai.profile.models import (
    CareerPreferences,
    Education,
    EvidenceReview,
    ProfileInfo,
    ProjectInput,
    ReviewDecision,
)
from nextmove_ai.profile.service import (
    create_user,
    ingest_project,
    record_skill_claim,
    review_evidence,
    set_career_preferences,
)
from nextmove_ai.recommendations.eligibility import (
    check_eligibility,
    extract_requirements,
)
from nextmove_ai.recommendations.embeddings import DIMENSIONS
from nextmove_ai.recommendations.evaluate import metrics
from nextmove_ai.recommendations.models import (
    Candidate,
    CheckState,
    EligibilityState,
    Listing,
    Method,
    ProjectEvidence,
    Weights,
)
from nextmove_ai.recommendations.ranking import rank
from nextmove_ai.recommendations.schema import OpportunityEmbedding
from nextmove_ai.recommendations.service import recommend
from nextmove_ai.storage.ingestion import ingest


def _candidate(**changes):
    values = {
        "verified_skills": {"Python", "Postgres"},
        "reported_skills": {"FastAPI"},
        "projects": (
            ProjectEvidence(
                skill="Python",
                project="Synthetic backend",
                excerpt="Built a Python order service.",
            ),
        ),
        "education": (
            Education(
                institution="Synthetic Institute",
                degree="B.Tech",
                discipline="Computer Science",
                graduation_year=2026,
                completed=True,
            ),
        ),
        "work_authorized_countries": ("IN",),
        "professional_experience_years": 0,
        "preferences": CareerPreferences(
            countries=("IN",),
            locations=("Bangalore",),
            employment_types=("internship",),
            target_roles=("Backend API",),
        ),
    }
    return Candidate.model_validate(values | changes)


def _listing(**changes):
    fields = {
        "id": uuid4(),
        "title": "Backend API Intern",
        "company": "Synthetic employer",
        "country": "IN",
        "location": "Bengaluru, India",
        "india_locations": (IndiaLocation.BENGALURU,),
        "employment_type": EmploymentType.INTERNSHIP,
        "work_mode": WorkMode.HYBRID,
        "description": "Work on backend endpoints and database migrations.\nRequired skills: Python, PostgreSQL, FastAPI.\n"
        "Qualifications:\nB.Tech degree in Computer Science.\nGraduation year: 2026 only.\nNo prior experience required.\n"
        "Preferred qualifications:\nDocker.",
        "stale": False,
        "source_url": "https://example.test/posting",
        "application_url": "https://example.test/apply",
    }
    return Listing.model_validate(fields | changes)


def _checks(candidate, listing):
    return {
        check.constraint: check.state
        for check in check_eligibility(
            candidate, listing, extract_requirements(listing)
        )[1]
    }


def test_keyword_explains_aliases_missing_skills_and_project_evidence():
    job = _listing()
    outcome = rank(_candidate(), [job])
    (match,) = outcome.results
    assert match.eligibility == EligibilityState.ELIGIBLE
    assert match.matching_skills == ("postgresql", "python")
    assert match.unverified_matching_skills == match.missing_skills == ("fastapi",)
    assert match.project_evidence[0].project == "Synthetic backend"
    assert match.relevance_score == pytest.approx(66.666667)
    assert not match.unknown_requirements
    assert not outcome.excluded


def test_known_hard_mismatches_are_excluded_and_explained():
    candidate = _candidate(
        professional_experience_years=0.5,
        preferences=CareerPreferences(
            countries=("IN",), locations=("Pune",), employment_types=("internship",)
        ),
    )
    job = _listing(
        country="US",
        india_locations=(),
        location="New York",
        employment_type=EmploymentType.FULL_TIME,
        description="Qualifications:\nMaster's degree in Computer Science.\nGraduation year: 2028 only.\nMinimum 2 years of experience.",
    )
    result = rank(candidate, [job])
    assert not result.results
    checks = {item.constraint: item.state for item in result.excluded[0].constraints}
    for name in (
        "country",
        "graduation year",
        "mandatory qualifications",
        "employment type",
        "required experience",
        "location preferences",
    ):
        assert checks[name] == CheckState.UNMET


def test_unknown_remote_authorization_and_unsupported_qualification_are_visible():
    job = _listing(
        work_mode=WorkMode.REMOTE,
        location="Remote",
        india_locations=(),
        locations=(),
        description="Requirements:\nMinimum CGPA of 8.0.\nPython.",
    )
    candidate = _candidate(work_authorized_countries=None)
    result = rank(candidate, [job])
    (match,) = result.results
    assert match.eligibility == EligibilityState.UNKNOWN
    assert {
        "country",
        "work authorization",
        "mandatory qualifications",
        "required experience",
        "location preferences",
    } <= set(match.unknown_requirements)
    assert not rank(candidate, [job], strict=True).results


def test_work_authorization_uses_the_viable_country_and_sponsorship_is_uncertain():
    job = _listing()
    assert (
        _checks(_candidate(work_authorized_countries=("US",)), job)[
            "work authorization"
        ]
        == CheckState.UNMET
    )
    sponsored = job.model_copy(
        update={"description": job.description + "\nVisa sponsorship is available."}
    )
    assert (
        _checks(_candidate(work_authorized_countries=("US",)), sponsored)[
            "work authorization"
        ]
        == CheckState.UNKNOWN
    )


@pytest.mark.parametrize(
    ("compensation", "state"),
    [
        (
            (
                Compensation(
                    minimum=15000, maximum=20000, currency="INR", interval="per-month"
                ),
            ),
            CheckState.MET,
        ),
        (
            (
                Compensation(
                    minimum=5000, maximum=9000, currency="INR", interval="monthly"
                ),
            ),
            CheckState.UNMET,
        ),
        (
            (
                Compensation(
                    minimum=5000, maximum=19000, currency="INR", interval="monthly"
                ),
            ),
            CheckState.UNKNOWN,
        ),
        (
            (
                Compensation(
                    minimum=9000, maximum=12000, currency="USD", interval="monthly"
                ),
            ),
            CheckState.UNKNOWN,
        ),
        (
            (Compensation(description="Stipend: ₹12,000–₹15,000 per month"),),
            CheckState.MET,
        ),
        ((), CheckState.UNKNOWN),
    ],
)
def test_monthly_inr_stipend(compensation, state):
    candidate = _candidate(
        preferences=CareerPreferences(minimum_monthly_stipend_inr=10000)
    )
    assert _checks(candidate, _listing(compensation=compensation))["stipend"] == state


@pytest.mark.parametrize(
    ("information", "expected"),
    [
        (
            "Eligibility:\nAt most 6 months of professional experience.",
            CheckState.UNMET,
        ),
        ("Eligibility:\n0–2 years of experience.", CheckState.MET),
        ("No prior experience required.", CheckState.MET),
        ("2 years of experience is preferred.", CheckState.UNKNOWN),
    ],
)
def test_experience_parses_units_and_bound_types(information, expected):
    assert (
        _checks(
            _candidate(professional_experience_years=1),
            _listing(description=information),
        )["required experience"]
        == expected
    )


class _ConstantEmbedder:
    key = "test-only/constant-vector"

    def __init__(self):
        self.batches = []

    def encode(self, texts):
        self.batches.append(list(texts))
        values = np.zeros((len(texts), DIMENSIONS), dtype=np.float32)
        values[:, 0] = 1
        return values


def test_tfidf_and_hybrid_are_reproducible_and_weights_are_explicit():
    match = _listing()
    unrelated = _listing(
        title="Video Design Intern",
        description="Animation with visual storytelling. No prior experience required.",
    )
    candidate = _candidate()
    result = rank(candidate, [unrelated, match], method=Method.TFIDF)
    assert result.results[0].opportunity_id == match.id
    assert result.results[0].factors[0].factor == "tfidf_cosine_similarity"
    model = _ConstantEmbedder()
    observed_at = datetime(2026, 12, 8, tzinfo=UTC)
    weights = Weights(required_skill_coverage=0.2, semantic_similarity=0.4)
    hybrid = rank(
        candidate,
        [match, unrelated],
        method=Method.HYBRID,
        embedder=model,
        weights=weights,
        assessed_at=observed_at,
    )
    assert hybrid == rank(
        candidate,
        [unrelated, match],
        method=Method.HYBRID,
        embedder=model,
        weights=weights,
        assessed_at=observed_at,
    )
    best = hybrid.results[0]
    assert best.opportunity_id == match.id
    assert len(best.factors) == 5
    assert best.relevance_score == pytest.approx(
        100 * sum(item.contribution for item in best.factors)
    )
    with pytest.raises(ValidationError, match="weights must sum to one"):
        Weights(required_skill_coverage=0.99)


def test_ranking_metrics_with_known_order():
    first, second, irrelevant = uuid4(), uuid4(), uuid4()
    result = metrics([first, second, irrelevant], {first: 3, second: 2, irrelevant: 1})
    assert result == {
        "precision_at_5": 0.4,
        "precision_at_10": 0.2,
        "recall_at_10": 1,
        "ndcg_at_10": 1,
    }


def _ingest_example(database, description):
    board = Board(
        key="synthetic-rank",
        company="Synthetic employer",
        provider=Provider.GREENHOUSE,
        slug="synthetic-rank",
        board_url="https://job-boards.greenhouse.io/synthetic-rank",
    )

    async def run():
        posting = {
            "id": 4,
            "title": "Backend API Intern",
            "absolute_url": "https://example.test/apply/4",
            "location": {"name": "Bengaluru"},
            "content": description,
        }
        transport = httpx.MockTransport(
            lambda req: httpx.Response(200, json={"jobs": [posting]})
        )
        async with httpx.AsyncClient(transport=transport) as client:
            return await ingest(database, (board,), JsonHttpClient(client), "import")

    assert asyncio.run(run())[0].status == "ok"


def test_live_catalogue_service_uses_reviewed_evidence_and_reuses_pgvector(database):
    user_id = create_user(
        database,
        ProfileInfo(work_authorized_countries=("IN",), professional_experience_years=0),
    )
    set_career_preferences(
        database, user_id, CareerPreferences(target_roles=("Backend API",))
    )
    project = ingest_project(
        database,
        user_id,
        ProjectInput(
            title="Synthetic course project",
            description="Built a Python web service.",
            contribution_attested=True,
        ),
    )
    record_skill_claim(database, user_id, "FastAPI")
    _ingest_example(
        database,
        "<p>Required skills: Python, FastAPI.</p><p>No prior experience required.</p>",
    )
    (pending,) = recommend(database, user_id).results
    assert not pending.matching_skills
    assert pending.unverified_matching_skills == ("fastapi",)
    review_evidence(
        database,
        user_id,
        EvidenceReview(
            evidence_id=project.evidence[0].id,
            decision=ReviewDecision.ACCEPTED,
        ),
    )

    ephemeral = recommend(
        database,
        user_id,
        method=Method.HYBRID,
        embedder=_ConstantEmbedder(),
        persist_embeddings=False,
    )
    with Session(database) as session:
        assert session.scalars(select(OpportunityEmbedding)).first() is None
    encoder = _ConstantEmbedder()
    first = recommend(database, user_id, method=Method.HYBRID, embedder=encoder)
    assert [row.relevance_score for row in ephemeral.results] == [
        row.relevance_score for row in first.results
    ]
    second = recommend(database, user_id, method=Method.HYBRID, embedder=encoder)
    (item,) = first.results
    assert tuple(result.factors for result in first.results) == tuple(
        result.factors for result in second.results
    )
    quality = {check.check_id: check for check in item.quality_evidence}
    assert quality["eligibility_disclosure"].category == "quality"
    assert (
        next(
            factor.value
            for factor in item.factors
            if factor.factor == "opportunity_quality"
        )
        == 0.25
    )
    assert item.matching_skills == ("python",)
    assert item.project_evidence[0].document_id == project.id
    assert len(encoder.batches) == 3
    with Session(database) as session:
        initial = session.scalars(select(OpportunityEmbedding)).one().text_digest
        distance = session.scalar(
            select(OpportunityEmbedding.embedding.cosine_distance([1] + [0] * 383))
        )
        assert distance == pytest.approx(0)
    _ingest_example(
        database,
        "<p>Required skills: Python, FastAPI.</p><p>No prior experience required.</p><p>Revised responsibilities.</p>",
    )
    recommend(database, user_id, method=Method.HYBRID, embedder=encoder)
    with Session(database) as session:
        assert (
            session.scalars(select(OpportunityEmbedding)).one().text_digest != initial
        )
    assert len(encoder.batches) == 5


def test_explicit_employer_work_country_disambiguates_generic_remote_location():
    listing = _listing(
        location="Remote",
        country=None,
        india_locations=(),
        work_mode=WorkMode.REMOTE,
        description="Applicants must be authorized to work in India. No prior experience required.",
    )
    checks = _checks(
        _candidate(preferences=CareerPreferences(countries=("IN",))), listing
    )
    assert checks["country"] == checks["work authorization"] == CheckState.MET


def test_declared_unpaid_internship_fails_positive_stipend_requirement():
    candidate = _candidate(
        preferences=CareerPreferences(minimum_monthly_stipend_inr=5000)
    )
    listing = _listing(
        description="This is an unpaid internship. No prior experience required."
    )
    assert _checks(candidate, listing)["stipend"] == CheckState.UNMET


def test_absent_source_text_leaves_formal_rules_unknown():
    checks = _checks(_candidate(), _listing(description=None))
    assert (
        checks["graduation year"]
        == checks["mandatory qualifications"]
        == CheckState.UNKNOWN
    )
