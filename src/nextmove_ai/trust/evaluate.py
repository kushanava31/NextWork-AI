"""Evaluate deterministic warning and completeness rules on synthetic fixtures."""

import argparse
import json
from pathlib import Path

from pydantic import AwareDatetime, BaseModel, Field

from .engine import assess, duplicate_index, has_risk_warning
from .models import EmployerReference, Result, TrustInput
from .urls import Observation


class Case(BaseModel):
    label: str
    group: str
    suspicious: bool
    incomplete: bool
    listing: TrustInput
    employer: EmployerReference | None = None
    application_probe: Observation | None = None


class Dataset(BaseModel):
    purpose: str
    checked_at: AwareDatetime
    cases: tuple[Case, ...] = Field(min_length=1)


def _counts(pairs: list[tuple[bool, bool]]) -> dict[str, float | int]:
    tp = sum(predicted and actual for predicted, actual in pairs)
    tn = sum(not predicted and not actual for predicted, actual in pairs)
    fp = sum(predicted and not actual for predicted, actual in pairs)
    fn = sum(not predicted and actual for predicted, actual in pairs)
    return {
        "true_positives": tp,
        "true_negatives": tn,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0,
        "false_negative_rate": fn / (fn + tp) if fn + tp else 0.0,
    }


def evaluate(data: Dataset) -> dict:
    if data.purpose != "evaluation-only":
        raise ValueError("Use a dataset labelled for evaluation only.")
    if len({case.label for case in data.cases}) != len(data.cases):
        raise ValueError("Evaluation case labels must be unique.")
    duplicates = duplicate_index(case.listing for case in data.cases)
    results = []
    for case in data.cases:
        report = assess(
            case.listing,
            at=data.checked_at,
            employer=case.employer,
            application_probe=case.application_probe,
            duplicates=duplicates.get(case.listing.id, ()),
        )
        results.append(
            {
                "label": case.label,
                "group": case.group,
                "expected_suspicious": case.suspicious,
                "risk_warning": has_risk_warning(report),
                "expected_incomplete": case.incomplete,
                "quality_gap": report.quality_score < 1,
                "trust_warnings": [
                    item.check_id
                    for item in report.trust
                    if item.result == Result.WARNING
                ],
                "quality_gaps": [
                    item.check_id
                    for item in report.quality
                    if item.applicable and item.result != Result.CONFIRMED
                ],
            }
        )
    return {
        "dataset_size": len(results),
        "suspicious_warning_detection": _counts(
            [(row["risk_warning"], row["expected_suspicious"]) for row in results]
        ),
        "quality_gap_detection": _counts(
            [(row["quality_gap"], row["expected_incomplete"]) for row in results]
        ),
        "cases": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    data = Dataset.model_validate_json(args.dataset.read_bytes())
    print(json.dumps(evaluate(data), indent=2))


if __name__ == "__main__":
    main()
