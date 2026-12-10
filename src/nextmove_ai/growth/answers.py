"""Budgeted context and constrained provider-independent grounded answers."""

import re
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from nextmove_ai.source_intelligence.access import policy_required

from .models import Passage
from .text import topical_terms


class GroundingError(ValueError):
    """The generated answer could not be supported by the supplied evidence."""


class SourcePassage(BaseModel):
    id: str
    passage: Passage


class Action(StrEnum):
    VERIFY = "verify_source"
    PRACTICE = "practice_requirement"
    COMPARE = "compare_requirements"


_SUGGESTIONS = {
    Action.VERIFY: "Open the cited original listing and verify the requirement and its current status.",
    Action.PRACTICE: "Turn one concrete requirement in the cited passage into a small project task with a reproducible demo and tests.",
    Action.COMPARE: "Compare this requirement with a second relevant listing before treating it as a general hiring pattern.",
}


class FactChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str
    quote: str


class SuggestionChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str
    action: Action


class AnswerPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    insufficient: bool
    facts: list[FactChoice] = Field(max_length=4)
    suggestions: list[SuggestionChoice] = Field(max_length=3)


class Composer(Protocol):
    def plan(self, question: str, sources: tuple[SourcePassage, ...]) -> AnswerPlan: ...


class GroundedFact(BaseModel):
    source_id: str
    quote: str
    attribution: Passage


class GroundedSuggestion(BaseModel):
    source_id: str
    suggestion: str


class GroundedAnswer(BaseModel):
    insufficient: bool
    facts: tuple[GroundedFact, ...]
    suggestions: tuple[GroundedSuggestion, ...]
    context_sources: int


def assemble_context(
    passages: tuple[Passage, ...],
    *,
    budget: int = 6_000,
    maximum_sources: int = 8,
    per_opportunity: int = 2,
) -> tuple[SourcePassage, ...]:
    """Keep exact excerpts, avoid overlapping duplicates, and cap source concentration."""
    if min(budget, maximum_sources, per_opportunity) < 1:
        raise ValueError("Context bounds must be positive.")
    kept = []
    locations = {}
    exact = set()
    remaining = budget
    for passage in passages:
        if len(kept) >= maximum_sources or remaining < 80:
            break
        prior = locations.setdefault(passage.opportunity_id, [])
        if len(prior) >= per_opportunity or any(
            passage.start < end and passage.end > start for start, end in prior
        ):
            continue
        text = passage.excerpt
        if len(text) > remaining:
            text = text[:remaining]
            if (boundary := text.rfind(" ")) >= 80:
                text = text[:boundary]
            text = text.rstrip()
        if not text or text.casefold() in exact:
            continue
        exact.add(text.casefold())
        prior.append((passage.start, passage.start + len(text)))
        remaining -= len(text)
        kept.append(
            SourcePassage(
                id=f"E{len(kept) + 1}",
                passage=passage.model_copy(
                    update={"excerpt": text, "end": passage.start + len(text)}
                ),
            )
        )
    return tuple(kept)


class ExtractiveComposer:
    """A transparent local baseline for choosing source statements."""

    def plan(self, question: str, sources: tuple[SourcePassage, ...]) -> AnswerPlan:
        query = set(topical_terms(question))
        matches = []
        for source in sources:
            for line in re.split(r"\n+|(?<=[.!?])\s+", source.passage.excerpt):
                quote = line.strip()
                tokens = set(topical_terms(quote))
                if 20 <= len(quote) <= 420 and (overlap := len(tokens & query)):
                    matches.append((overlap, source.id, quote))
        facts = []
        prior = set()
        for _, identifier, quote in sorted(matches, key=lambda item: -item[0]):
            if identifier in prior:
                continue
            prior.add(identifier)
            facts.append(FactChoice(source_id=identifier, quote=quote))
            if len(facts) == 3:
                break
        if not facts:
            return AnswerPlan(insufficient=True, facts=[], suggestions=[])
        return AnswerPlan(
            insufficient=False,
            facts=facts,
            suggestions=[
                SuggestionChoice(source_id=facts[0].source_id, action=Action.VERIFY)
            ],
        )


def validate_plan(
    plan: AnswerPlan, sources: tuple[SourcePassage, ...]
) -> GroundedAnswer:
    """Only exact source quotations and cited, predefined suggestions may be rendered."""
    by_id = {source.id: source.passage for source in sources}
    try:
        plan = AnswerPlan.model_validate(plan.model_dump())
    except (ValidationError, AttributeError) as exc:
        raise GroundingError("The answer did not match the grounding schema.") from exc
    if plan.insufficient:
        if plan.facts or plan.suggestions:
            raise GroundingError(
                "An abstention must have no factual statements or suggestions."
            )
        return GroundedAnswer(
            insufficient=True, facts=(), suggestions=(), context_sources=len(sources)
        )
    if not plan.facts:
        raise GroundingError("An answer requires at least one cited source quotation.")
    facts = []
    citation_ids = set()
    for fact in plan.facts:
        source = by_id.get(fact.source_id)
        if (
            source is None
            or not 20 <= len(fact.quote.strip()) <= 420
            or fact.quote not in source.excerpt
        ):
            raise GroundingError(
                "A factual quotation is unsupported by its cited passage."
            )
        citation_ids.add(fact.source_id)
        facts.append(
            GroundedFact(source_id=fact.source_id, quote=fact.quote, attribution=source)
        )
    suggestions = []
    for item in plan.suggestions:
        if item.source_id not in citation_ids:
            raise GroundingError("A suggestion must point to a cited factual passage.")
        suggestions.append(
            GroundedSuggestion(
                source_id=item.source_id, suggestion=_SUGGESTIONS[item.action]
            )
        )
    return GroundedAnswer(
        insufficient=False,
        facts=tuple(facts),
        suggestions=tuple(suggestions),
        context_sources=len(sources),
    )


def answer(
    question: str, passages: tuple[Passage, ...], composer: Composer | None = None
) -> GroundedAnswer:
    if (
        policy_required()
        and composer is not None
        and type(composer) is not ExtractiveComposer
    ):
        raise ValueError(
            "Source-controlled passages can only be used by the local extractive composer."
        )
    context = assemble_context(passages)
    if not context:
        return GroundedAnswer(
            insufficient=True, facts=(), suggestions=(), context_sources=0
        )
    provider = composer or ExtractiveComposer()
    return validate_plan(provider.plan(question, context), context)
