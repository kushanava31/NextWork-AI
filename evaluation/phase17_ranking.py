"""Measure current methods on a versioned dataset; run methods in fresh processes."""

import argparse
import json
import resource
import statistics
import sys
from collections import defaultdict
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import numpy as np
from phase17_dataset import VERSION, dataset

from nextmove_ai.recommendations.embeddings import MiniLM
from nextmove_ai.recommendations.evaluate import metrics
from nextmove_ai.recommendations.models import EligibilityState, Method
from nextmove_ai.recommendations.ranking import rank

FIXED_ASSESSMENT = datetime(2026, 12, 10, tzinfo=UTC)


def measure(
    method: Method, annotations: Path | None, *, without_projects: bool = False
) -> dict:
    data, metadata = dataset()
    labels = {row.label: row.listing.id for row in data.listings}
    reverse = {identifier: label for label, identifier in labels.items()}
    listings = tuple(row.listing for row in data.listings)
    independent = None
    if annotations:
        independent = json.loads(annotations.read_text())
        if set(independent) != {case.label for case in data.profiles} or any(
            set(grades) != set(labels)
            or any(
                type(grade) is not int or grade not in range(4)
                for grade in grades.values()
            )
            for grades in independent.values()
        ):
            raise ValueError(
                "Provide complete independently supplied grades from zero to three."
            )
    embedding = (
        MiniLM(local_files_only=True)
        if method in {Method.SEMANTIC, Method.HYBRID}
        else None
    )
    vectors = {}

    def lookup(rows, texts):
        missing = {
            row.id: text
            for row, text in zip(rows, texts, strict=True)
            if row.id not in vectors
        }
        if missing:
            vectors.update(
                zip(missing, embedding.encode(list(missing.values())), strict=True)
            )
        return np.stack([vectors[row.id] for row in rows])

    rows, categories, levels, exposure = [], defaultdict(list), defaultdict(list), set()
    for case in data.profiles:
        judgments = case.grades if independent is None else independent[case.label]
        grades = {labels[label]: grade for label, grade in judgments.items()}
        start = perf_counter()
        candidate = (
            case.candidate.model_copy(update={"projects": ()})
            if without_projects
            else case.candidate
        )
        batch = rank(
            candidate,
            listings,
            method=method,
            embedder=embedding,
            lookup_embeddings=lookup if embedding else None,
            assessed_at=FIXED_ASSESSMENT,
        )
        duration = 1000 * (perf_counter() - start)
        ids = [row.opportunity_id for row in batch.results]
        exposure.update(ids)
        employers = {metadata[reverse[identifier]][4] for identifier in ids}
        result = metrics(ids, grades) | {
            "reciprocal_rank_at_10": next(
                (
                    1 / i
                    for i, identifier in enumerate(ids, 1)
                    if grades[identifier] >= 2
                ),
                0,
            ),
            "unknown_eligibility_rate": sum(
                row.eligibility == EligibilityState.UNKNOWN for row in batch.results
            )
            / len(ids)
            if ids
            else 0,
            "distinct_employer_share": len(employers) / len(ids) if ids else 0,
        }
        role, variant = case.label.rsplit("-", 1)
        city = case.candidate.preferences.locations[0]
        year = case.candidate.education[0].graduation_year
        employed = int(variant) >= 3

        def is_expected_eligible(identifier):
            _, experienced, location, required_year, _ = metadata[reverse[identifier]]
            return (
                employed == experienced
                and city == location
                and required_year in (None, year)
            )

        result["eligibility_error_rate"] = (
            sum(not is_expected_eligible(identifier) for identifier in ids) / len(ids)
            if ids
            else 0
        )
        categories[role].append(result)
        levels["experienced" if employed else "no_experience"].append(result)
        rows.append(result | {"profile": case.label, "latency_ms": duration})

    def aggregate(group):
        return {key: statistics.mean(row[key] for row in group) for key in result}

    times = sorted(row["latency_ms"] for row in rows)
    memory = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {
        "method": method.value,
        "model": embedding.key if embedding else None,
        "feature_schema": "phase17-v1",
        "weights_trained": False,
        "project_evidence_ablation": without_projects,
        "generated_at": datetime.now(UTC).isoformat(),
        "dataset_version": VERSION,
        "generator_sha256": sha256(
            Path(__file__).with_name("phase17_dataset.py").read_bytes()
        ).hexdigest(),
        "label_provenance": "external grades supplied by caller"
        if independent
        else data.provenance,
        "annotation_sha256": sha256(annotations.read_bytes()).hexdigest()
        if annotations
        else None,
        "profiles": len(rows),
        "listings": len(listings),
        "graded_pairs": len(rows) * len(listings),
        **aggregate(rows),
        "catalogue_coverage": len(exposure) / len(listings),
        "latency_median_ms": statistics.median(times),
        "latency_p95_ms": times[(len(times) * 95 + 99) // 100 - 1],
        "peak_rss_mib": memory / (1024**2 if sys.platform == "darwin" else 1024),
        "embedding_cache": "shared document vectors across local queries"
        if embedding
        else None,
        "by_role": {key: aggregate(value) for key, value in categories.items()},
        "by_experience": {key: aggregate(value) for key, value in levels.items()},
        "profiles_detail": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("method", choices=list(Method))
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--without-projects", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            measure(
                Method(args.method),
                args.annotations,
                without_projects=args.without_projects,
            ),
            indent=2,
        )
    )
