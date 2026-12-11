"""Benchmark a single method in an isolated process against the evaluation-only dataset."""

import argparse
import json
import math
import platform
import resource
import statistics
import sys
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from .embeddings import MiniLM
from .models import Candidate, Listing, Method
from .ranking import rank


class _LabelledListing(BaseModel):
    label: str
    listing: Listing


class _Case(BaseModel):
    label: str
    candidate: Candidate
    grades: dict[str, int]


class EvaluationData(BaseModel):
    version: int
    purpose: str
    provenance: str
    listings: tuple[_LabelledListing, ...] = Field(min_length=10)
    profiles: tuple[_Case, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_labels(self):
        labels = {row.label for row in self.listings}
        if self.purpose != "evaluation-only" or len(labels) != len(self.listings):
            raise ValueError(
                "An evaluation-only fixture with unique listing labels is required."
            )
        if len({row.listing.id for row in self.listings}) != len(labels):
            raise ValueError("Evaluation listing IDs must be unique.")
        for case in self.profiles:
            if set(case.grades) != labels or any(
                grade not in range(4) for grade in case.grades.values()
            ):
                raise ValueError(
                    "Every opportunity must receive a grade from zero to three."
                )
        return self


def metrics(ranked: list[UUID], grades: dict[UUID, int]) -> dict[str, float]:
    def count_relevant(k: int) -> int:
        return sum(grades[identifier] >= 2 for identifier in ranked[:k])

    def dcg(values: list[int]) -> float:
        return sum(
            (2**grade - 1) / math.log2(index + 2)
            for index, grade in enumerate(values[:10])
        )

    positive = sum(value >= 2 for value in grades.values())
    ideal = dcg(sorted(grades.values(), reverse=True))
    return {
        "precision_at_5": count_relevant(5) / 5,
        "precision_at_10": count_relevant(10) / 10,
        "recall_at_10": count_relevant(10) / positive if positive else 0,
        "ndcg_at_10": dcg([grades[identifier] for identifier in ranked]) / ideal
        if ideal
        else 0,
    }


def benchmark(
    data: EvaluationData,
    method: Method,
    *,
    repeats: int,
    device: str,
    local_files_only: bool,
) -> dict:
    listings = tuple(row.listing for row in data.listings)
    labels = {row.label: row.listing.id for row in data.listings}
    load_ms = None
    model = None
    if method in {Method.HYBRID, Method.SEMANTIC}:
        started = perf_counter()
        model = MiniLM(device=device, local_files_only=local_files_only)
        load_ms = (perf_counter() - started) * 1000
    rank(data.profiles[0].candidate, listings, method=method, embedder=model)
    results = []
    timings = []
    for case in data.profiles:
        grades = {labels[label]: grade for label, grade in case.grades.items()}
        runs = []
        for _ in range(repeats):
            started = perf_counter()
            outcome = rank(case.candidate, listings, method=method, embedder=model)
            timings.append((perf_counter() - started) * 1000)
            runs.append([item.opportunity_id for item in outcome.results])
        if any(order != runs[0] for order in runs[1:]):
            raise RuntimeError("Benchmark repeat produced a different ranking.")
        results.append(
            {
                "profile": case.label,
                "ranked_ids": [str(identifier) for identifier in runs[0]],
                **metrics(runs[0], grades),
            }
        )
    keys = ("precision_at_5", "precision_at_10", "recall_at_10", "ndcg_at_10")
    memory = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rss_mib = memory / (1024**2 if sys.platform == "darwin" else 1024)
    return {
        "method": method,
        "platform": platform.platform(),
        "device": device if model else "cpu",
        "model": model.key if model else None,
        "libraries": (
            {
                "sentence-transformers": version("sentence-transformers"),
                "torch": version("torch"),
            }
            if model
            else {"scikit-learn": version("scikit-learn")}
            if method == Method.TFIDF
            else {}
        ),
        "model_load_ms": load_ms,
        "profiles": len(results),
        "listings": len(listings),
        "requests": len(timings),
        **{key: statistics.mean(record[key] for record in results) for key in keys},
        "inference_ms_median": statistics.median(timings),
        "inference_ms_p95": sorted(timings)[math.ceil(0.95 * len(timings)) - 1],
        "peak_rss_mib": rss_mib,
        "per_profile": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--method", choices=list(Method), required=True)
    parser.add_argument("--device", choices=["cpu", "mps"], default="cpu")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--local-files-only", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Use one or more repeats.")
    content = args.dataset.read_bytes()
    data = EvaluationData.model_validate_json(content)
    print(
        json.dumps(
            benchmark(
                data,
                Method(args.method),
                repeats=args.repeats,
                device=args.device,
                local_files_only=args.local_files_only,
            )
            | {"dataset_sha256": sha256(content).hexdigest()},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
