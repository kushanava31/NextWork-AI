"""Evaluate retrieval against known targets and check extractive grounding."""

import argparse
import json
import statistics
from pathlib import Path
from time import perf_counter
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import Engine

from nextmove_ai.recommendations.embeddings import Embedder, MiniLM
from nextmove_ai.storage.database import open_database

from .answers import answer
from .models import Filters, RetrievalMethod
from .retrieval import catalogue, retrieve


class _Query(BaseModel):
    label: str
    text: str
    filters: Filters = Field(default_factory=Filters)
    targets: frozenset[UUID] = Field(min_length=1)


class Dataset(BaseModel):
    purpose: str
    catalogue_note: str
    queries: tuple[_Query, ...] = Field(min_length=1)


def evaluate(engine: Engine, data: Dataset, embedder: Embedder) -> dict:
    if data.purpose != "evaluation-only":
        raise ValueError("Use an evaluation-only query dataset.")
    results = {}
    missing_targets = {}
    for query in data.queries:
        available = {row["id"] for row in catalogue(engine, query.filters)}
        if absent := query.targets - available:
            missing_targets[query.label] = [str(value) for value in sorted(absent)]
    if missing_targets:
        raise ValueError(
            f"Evaluation targets are absent from the current catalogue: {missing_targets}."
        )

    for method in RetrievalMethod:
        outcome = []
        for query in data.queries:
            started = perf_counter()
            retrieval = retrieve(
                engine,
                query.text,
                filters=query.filters,
                method=method,
                embedder=embedder if method != RetrievalMethod.KEYWORD else None,
                limit=12,
            )
            retrieval_ms = (perf_counter() - started) * 1000
            ordered = list(dict.fromkeys(p.opportunity_id for p in retrieval.passages))[
                :5
            ]
            captured = set(ordered) & query.targets
            top = next(
                (
                    1 / index
                    for index, identifier in enumerate(ordered, 1)
                    if identifier in query.targets
                ),
                0,
            )
            response = answer(query.text, retrieval.passages)
            outcome.append(
                {
                    "query": query.label,
                    "retrieval_ms": retrieval_ms,
                    "hit_at_5": int(bool(captured)),
                    "recall_known_at_5": len(captured) / len(query.targets),
                    "reciprocal_rank_at_5": top,
                    "facts": len(response.facts),
                    "literal_supported_facts": sum(
                        f.quote in f.attribution.excerpt for f in response.facts
                    ),
                    "answers_citing_known_target": int(
                        any(
                            f.attribution.opportunity_id in query.targets
                            for f in response.facts
                        )
                    ),
                    "abstained": int(response.insufficient),
                    "top_opportunities": [str(identifier) for identifier in ordered],
                }
            )
        keys = ("hit_at_5", "recall_known_at_5", "reciprocal_rank_at_5")
        results[method.value] = {
            "median_retrieval_ms": statistics.median(
                row["retrieval_ms"] for row in outcome
            ),
            **{key: statistics.mean(row[key] for row in outcome) for key in keys},
            **{
                key: sum(row[key] for row in outcome)
                for key in (
                    "facts",
                    "literal_supported_facts",
                    "answers_citing_known_target",
                    "abstained",
                )
            },
            "per_query": outcome,
        }
    return {"queries": len(data.queries), "model": embedder.key, "methods": results}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--device", choices=["cpu", "mps"], default="cpu")
    args = parser.parse_args()
    engine = open_database()
    try:
        data = Dataset.model_validate_json(args.dataset.read_bytes())
        print(
            json.dumps(
                evaluate(
                    engine, data, MiniLM(device=args.device, local_files_only=True)
                ),
                indent=2,
            )
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
