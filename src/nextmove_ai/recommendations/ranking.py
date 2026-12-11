"""Eligibility gates and three deterministic scoring strategies."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np

from nextmove_ai.trust.engine import quality_findings, quality_score
from nextmove_ai.trust.models import Finding, Result, TrustInput

from .eligibility import Requirements, check_eligibility, extract_requirements
from .embeddings import Embedder, VectorMatrix
from .models import (
    Candidate,
    CheckState,
    EligibilityCheck,
    EligibilityState,
    ExcludedListing,
    Listing,
    Method,
    Recommendation,
    RecommendationBatch,
    ScoreFactor,
    Weights,
)
from .skill_signals import skill_mentions

LookupVectors = Callable[[Sequence[Listing], Sequence[str]], VectorMatrix]


@dataclass(frozen=True)
class _Prepared:
    listing: Listing
    requirements: Requirements
    eligibility: EligibilityState
    checks: tuple[EligibilityCheck, ...]
    preferred: set[str]


def _candidate_text(candidate: Candidate) -> str:
    excerpts = list(
        dict.fromkeys(
            item.excerpt
            for item in candidate.projects
            if item.skill in candidate.verified_skills
        )
    )
    return "\n".join(
        [
            " ".join(candidate.preferences.target_roles),
            " ".join(sorted(candidate.verified_skills)),
            *excerpts,
        ]
    ).strip()


def _listing_text(row: _Prepared) -> str:
    listing = row.listing
    return "\n".join(
        filter(
            None,
            (
                listing.title,
                " ".join(row.requirements.skills),
                "\n".join(row.requirements.lines),
                listing.description,
            ),
        )
    )


def _tfidf(query: str, documents: Sequence[str]) -> list[float]:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    model = TfidfVectorizer(
        ngram_range=(1, 2),
        sublinear_tf=True,
        strip_accents="unicode",
        token_pattern=r"(?u)\b\w[\w-]*\b",
    )
    analyze = model.build_analyzer()
    if not query or not any(analyze(document) for document in documents):
        return [0.0] * len(documents)
    matrix = model.fit_transform(documents)
    query_vector = model.transform([query])
    return cosine_similarity(query_vector, matrix).ravel().tolist()


def _semantic(
    embedder: Embedder,
    query: str,
    rows: list[_Prepared],
    documents: list[str],
    lookup: LookupVectors | None,
) -> list[float]:
    if not query:
        return [0.0] * len(documents)
    candidates = (
        lookup([row.listing for row in rows], documents)
        if lookup
        else embedder.encode(documents)
    )
    profile = embedder.encode([query])
    if (
        candidates.ndim != 2
        or profile.shape != (1, candidates.shape[1])
        or len(candidates) != len(documents)
    ):
        raise ValueError("The embedding provider returned incompatible vectors.")
    if not np.isfinite(candidates).all() or not np.isfinite(profile).all():
        raise ValueError("The embedding provider returned non-finite vectors.")
    candidate_norm = np.linalg.norm(candidates, axis=1)
    denominator = candidate_norm * np.linalg.norm(profile[0])
    similarity = np.divide(
        candidates @ profile[0],
        denominator,
        out=np.zeros(len(documents)),
        where=denominator > 0,
    )
    return np.clip(similarity, 0.0, 1.0).tolist()


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.casefold())) - {
        "a",
        "an",
        "and",
        "the",
        "for",
        "in",
        "with",
        "developer",
        "engineer",
        "intern",
        "internship",
    }


def _score_factors(
    candidate: Candidate,
    row: _Prepared,
    matched: set[str],
    project_count: int,
    similarity: float,
    method: Method,
    weights: Weights,
    quality: tuple[Finding, ...],
) -> tuple[ScoreFactor, ...]:
    listing = row.listing
    required_count = len(row.requirements.skills)
    coverage = len(matched) / required_count if required_count else 0
    if method == Method.KEYWORD:
        return (
            ScoreFactor(
                factor="required_skill_coverage",
                value=coverage,
                weight=1,
                contribution=coverage,
                explanation=f"{len(matched)} of {required_count} identifiable required skills have reviewed evidence.",
            ),
        )
    if method in {Method.TFIDF, Method.SEMANTIC}:
        similarity = min(max(similarity, 0.0), 1.0)
        return (
            ScoreFactor(
                factor=f"{method}_cosine_similarity",
                value=similarity,
                weight=1,
                contribution=similarity,
                explanation="Cosine similarity of TF-IDF term vectors."
                if method == Method.TFIDF
                else "Cosine similarity of local sentence embeddings.",
            ),
        )

    titles = [_tokens(role) for role in candidate.preferences.target_roles]
    title = _tokens(listing.title)
    role_score = max(
        (len(role & title) / len(role | title) for role in titles if role | title),
        default=0,
    )
    preference_checks = [
        item.state == CheckState.MET
        for item in row.checks
        if item.constraint in {"location preferences", "employment type", "stipend"}
        and item.state != CheckState.NOT_APPLICABLE
    ]
    if candidate.preferences.countries:
        preference_checks.extend(
            item.state == CheckState.MET
            for item in row.checks
            if item.constraint == "country"
        )
    preference_scores = [float(state) for state in preference_checks]
    if titles:
        preference_scores.append(role_score)
    alignment = (
        sum(preference_scores) / len(preference_scores) if preference_scores else 0
    )

    if method == Method.EVIDENCE:
        preferred_count = len(row.preferred)
        evidence = [
            (
                "required_skill_coverage",
                coverage,
                0.50,
                required_count > 0,
                f"{len(matched)} of {required_count} required skills have reviewed evidence.",
            ),
            (
                "preferred_skill_coverage",
                len(row.preferred & candidate.verified_skills) / preferred_count
                if preferred_count
                else 0,
                0.15,
                preferred_count > 0,
                f"{len(row.preferred & candidate.verified_skills)} of {preferred_count} preferred skills have reviewed evidence.",
            ),
            (
                "project_evidence_relevance",
                project_count / required_count if required_count else 0,
                0.20,
                required_count > 0,
                f"{project_count} of {required_count} required skills have reviewed project evidence.",
            ),
            (
                "role_alignment",
                role_score,
                0.15,
                bool(titles),
                "Best Jaccard overlap between a stated target role and the listing title.",
            ),
        ]
        observed_weight = sum(weight for _, _, weight, known, _ in evidence if known)
        return tuple(
            ScoreFactor(
                factor=name,
                value=value,
                weight=weight / observed_weight,
                contribution=value * weight / observed_weight,
                explanation=explanation,
            )
            for name, value, weight, known, explanation in evidence
            if known
        )

    confirmed = [
        check.check_id
        for check in quality
        if check.applicable and check.result == Result.CONFIRMED
    ]
    values = {
        "required_skill_coverage": (
            coverage,
            f"{len(matched)} of {required_count} identifiable required skills have reviewed evidence.",
        ),
        "semantic_similarity": (
            similarity,
            "Cosine similarity of local sentence embeddings, clipped to [0, 1].",
        ),
        "project_evidence_relevance": (
            project_count / required_count if required_count else 0,
            f"Reviewed project excerpts support {project_count} of {required_count} identifiable required skills.",
        ),
        "career_preference_alignment": (
            alignment,
            f"Mean of {len(preference_scores)} stated preference signals, including title overlap when supplied.",
        ),
        "opportunity_quality": (
            quality_score(quality),
            f"Confirmed quality checks: {', '.join(confirmed) or 'none'}.",
        ),
    }
    return tuple(
        ScoreFactor(
            factor=name,
            weight=weight,
            value=values[name][0],
            contribution=weight * values[name][0],
            explanation=values[name][1],
        )
        for name, weight in weights.model_dump().items()
    )


def rank(
    candidate: Candidate,
    listings: Sequence[Listing],
    *,
    method: Method = Method.KEYWORD,
    weights: Weights | None = None,
    embedder: Embedder | None = None,
    lookup_embeddings: LookupVectors | None = None,
    limit: int = 10,
    strict: bool = False,
    assessed_at: datetime | None = None,
) -> RecommendationBatch:
    """Exclude explicit failures. Keep uncertainties visible or exclude them in strict mode."""
    method = Method(method)
    if limit < 0:
        raise ValueError("Recommendation limit cannot be negative.")
    if method in {Method.HYBRID, Method.SEMANTIC} and embedder is None:
        raise ValueError("Semantic ranking requires an embedding model.")
    weights = weights or Weights()
    eligible = []
    excluded = []
    for listing in listings:
        requirements = extract_requirements(listing)
        state, checks = check_eligibility(candidate, listing, requirements)
        if state == EligibilityState.INELIGIBLE or (
            strict and state == EligibilityState.UNKNOWN
        ):
            excluded.append(
                ExcludedListing(
                    opportunity_id=listing.id,
                    title=listing.title,
                    eligibility=state,
                    constraints=checks,
                )
            )
        else:
            preferred = {
                mention.skill
                for mention in skill_mentions(listing.description or "")
                if mention.signal == "preferred"
            } - set(requirements.skills)
            eligible.append(_Prepared(listing, requirements, state, checks, preferred))

    similarities = [0.0] * len(eligible)
    if eligible and method in {Method.TFIDF, Method.SEMANTIC, Method.HYBRID}:
        texts = [_listing_text(item) for item in eligible]
        query = _candidate_text(candidate)
        if method == Method.TFIDF:
            similarities = _tfidf(query, texts)
        else:
            similarities = _semantic(
                embedder, query, eligible, texts, lookup_embeddings
            )

    recommendations = []
    now = assessed_at or datetime.now(UTC)
    for row, similarity in zip(eligible, similarities, strict=True):
        skills = set(row.requirements.skills)
        matched = skills & candidate.verified_skills
        projects = tuple(item for item in candidate.projects if item.skill in matched)
        quality = quality_findings(
            TrustInput.model_validate(row.listing.model_dump(mode="json")), now
        )
        factors = _score_factors(
            candidate,
            row,
            matched,
            len({item.skill for item in projects}),
            similarity,
            method,
            weights,
            quality,
        )
        unknown = tuple(
            dict.fromkeys(
                check.constraint
                for check in row.checks
                if check.state == CheckState.UNKNOWN
            )
        )
        if not skills:
            unknown += ("required skill vocabulary",)
        listing = row.listing
        score = min(
            100.0, round(100 * sum(factor.contribution for factor in factors), 6)
        )
        recommendations.append(
            Recommendation(
                opportunity_id=listing.id,
                title=listing.title,
                company=listing.company,
                application_url=listing.application_url,
                source_url=listing.source_url,
                eligibility=row.eligibility,
                constraints=row.checks,
                unknown_requirements=unknown,
                matching_skills=tuple(sorted(matched)),
                missing_skills=tuple(sorted(skills - matched)),
                preferred_skills=tuple(sorted(row.preferred)),
                matching_preferred_skills=tuple(
                    sorted(row.preferred & candidate.verified_skills)
                ),
                unverified_matching_skills=tuple(
                    sorted((skills & candidate.reported_skills) - matched)
                ),
                project_evidence=projects,
                factors=factors,
                quality_evidence=quality,
                relevance_score=score,
            )
        )
    recommendations.sort(
        key=lambda item: (
            item.eligibility != EligibilityState.ELIGIBLE,
            -item.relevance_score,
            str(item.opportunity_id),
        )
    )
    return RecommendationBatch(
        method=method,
        results=tuple(recommendations[:limit] if limit else recommendations),
        excluded=tuple(sorted(excluded, key=lambda item: item.opportunity_id)),
    )
