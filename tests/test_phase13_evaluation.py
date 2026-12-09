"""Evaluation-only authored labels. Timing excludes PDF construction and fixtures."""

import asyncio
import json
import os
import re
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import uuid4

from tests.test_agent import _call, _finish, _intent, _Reasoner, _runtime, _Tools
from tests.test_profile import _pdf

from nextmove_ai.applications.forms import build_preview
from nextmove_ai.applications.models import ApplicantAnswers, Control, Form, Target
from nextmove_ai.discovery.models import Provider
from nextmove_ai.profile.extraction import extract_pdf, extract_text
from nextmove_ai.profile.models import (
    CareerPreferences,
    DocumentKind,
    ProfileInfo,
    ProfileView,
)
from nextmove_ai.profile.vocabulary import VOCABULARY

_LABELS = Path(__file__).resolve().parents[1] / "evaluation" / "phase13_cases.json"


def _measure(counts, actual, expected):
    counts.update(
        tp=len(actual & expected), fp=len(actual - expected), fn=len(expected - actual)
    )


def _scores(counts):
    tp, fp, fn = (counts[key] for key in ("tp", "fp", "fn"))
    return dict(tp=tp, fp=fp, fn=fn, precision=tp / (tp + fp), recall=tp / (tp + fn))


def _profile(cases):
    counts = {
        method: {key: Counter() for key in ("facts", "skills")}
        for method in ("extractor", "literal")
    }
    timings = []
    misses = []
    names = {
        "name",
        "email",
        "phone",
        "location",
        "education",
        "experience",
        "certification",
        "title",
    }
    for case in cases:
        text = "\n".join(case["lines"])
        pdf = _pdf(text)
        start = perf_counter()
        result = extract_text(
            extract_pdf(pdf),
            DocumentKind(case["kind"]),
            contribution_attested=case.get("attested", False),
        )
        timings.append((perf_counter() - start) * 1000)
        actual = {
            "facts": {(fact.field, fact.original_value) for fact in result.facts},
            "skills": {(skill.skill, skill.kind) for skill in result.findings},
        }
        baseline = {
            "facts": {
                (head.lower(), value.strip())
                for line in case["lines"]
                if (parts := line.partition(":"))[1]
                and (head := parts[0]).lower() in names
                and (value := parts[2]).strip()
            },
            "skills": {
                (key, "self_reported")
                for key in VOCABULARY
                if re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", text, re.I)
            },
        }
        for category in actual:
            expected = {tuple(value) for value in case[category]}
            _measure(counts["extractor"][category], actual[category], expected)
            _measure(counts["literal"][category], baseline[category], expected)
            if actual[category] != expected:
                misses.append(
                    dict(
                        id=case["id"],
                        category=category,
                        missed=sorted(expected - actual[category]),
                        extra=sorted(actual[category] - expected),
                    )
                )
    return {
        "documents": len(cases),
        "median_ms": median(timings),
        "methods": {
            method: {key: _scores(value) for key, value in mapping.items()}
            for method, mapping in counts.items()
        },
        "disagreements": misses,
    }


def _applications(cases):
    url = "https://example.test/form"
    profile = ProfileView(
        user_id=uuid4(),
        information=ProfileInfo(
            name="Synthetic Applicant",
            email="candidate@example.test",
            phone="+919000000000",
        ),
        preferences=CareerPreferences(),
        reviewed_facts=(),
        projects=(),
        skills=(),
    )
    literal = dict(
        first_name="Synthetic",
        last_name="Applicant",
        name="Synthetic Applicant",
        email="candidate@example.test",
        phone="+919000000000",
    )
    total = correct = simple = blocked = 0
    timing = []
    for case in cases:
        target = Target(
            opportunity_id=uuid4(),
            employer="Synthetic Employer",
            job_title="Intern",
            provider=Provider(case["provider"]),
            posting_key=case["id"],
            application_url=url,
            mode="fixture",
        )
        form = Form(
            url=url,
            action=url,
            controls=tuple(
                Control(
                    name=field,
                    kind=kind,
                    label=field,
                    required=True,
                    initial_value="",
                    constraints=(),
                )
                for field, kind, _ in case["fields"]
            ),
        )
        start = perf_counter()
        preview = build_preview(target, form, profile, None, ApplicantAnswers(), None)
        timing.append((perf_counter() - start) * 1000)
        actual = {answer.field: answer.value for answer in preview.answers}
        for field, _, expected in case["fields"]:
            total += 1
            correct += actual.get(field) == expected
            simple += literal.get(field) == expected
            blocked += expected is None and field not in actual
        if case["id"] == "incompatible-contact":
            assert not actual and len(preview.issues) == len(case["fields"])
    return dict(
        forms=len(cases),
        fields=total,
        correct=correct,
        literal_correct=simple,
        withheld=blocked,
        median_ms=median(timing),
    )


def _tool_result(name):
    if name == "search_opportunities":
        return {"opportunities": []}
    if name == "get_career_profile":
        return {
            "projects": [],
            "skills": [],
            "information": {},
            "preferences": {},
            "reviewed_credentials": [],
        }
    if name == "recommend_projects":
        return {
            "market": dict(
                sample_size=1,
                coverage=[],
                observed_from=None,
                observed_to=None,
                sufficient_for_summary=False,
                required_skills=[],
            ),
            "projects": [],
        }
    return {"projects": [], "skills": []}


def _agent(database, cases, scripted):
    names = frozenset(
        {
            "search_opportunities",
            "get_career_profile",
            "get_project_evidence",
            "recommend_projects",
            "get_opportunity_details",
        }
    )
    results = []
    for case in cases:
        expected_errors = case.get("expected_errors", []) if scripted else []
        if scripted:
            plan = case["plan"]
        else:
            goal = case["goal"].lower()
            tool = (
                "recommend_projects"
                if "project" in goal
                else "get_career_profile"
                if "profile" in goal
                else "search_opportunities"
            )
            plan = [(tool, {})]
        valid_plan = plan[len(expected_errors) :]
        tools = _Tools(*(_tool_result(name) for name, _ in valid_plan))
        tools.names = names
        reasoner = _Reasoner(
            _intent(objective=case["objective"], role=case.get("role")),
            *(_call(name, **args) for name, args in plan),
            _finish(*range(len(expected_errors) + 1, len(plan) + 1)),
        )
        runtime, store = _runtime(database, reasoner, tools)
        start = perf_counter()
        result = asyncio.run(runtime.run(case["goal"]))
        latency = (perf_counter() - start) * 1000
        _, observations = store.result(result.run_id)
        errors = [step.error.code for step in observations if step.error]
        calls = [name for name, _ in tools.calls]
        if scripted:
            assert errors == expected_errors, case["id"]
            assert calls == [name for name, _ in valid_plan]
        results.append(
            dict(
                id=case["id"],
                status=result.status,
                calls=calls,
                expected=case["expected"],
                errors=errors,
                exact=calls == case["expected"],
                completed=result.status == "completed" and calls == case["expected"],
                latency_ms=latency,
                simulated_tokens=result.usage.total,
            )
        )
    return dict(
        tasks=len(results),
        exact_tool_sequences=sum(row["exact"] for row in results),
        completed=sum(row["completed"] for row in results),
        median_ms=median(row["latency_ms"] for row in results),
        invalid_calls_blocked=sum(len(row["errors"]) for row in results),
        hosted_cost_per_completed_task_usd=None,
        cases=results,
    )


def test_phase13_labelled_evaluation(database):
    cases = json.loads(_LABELS.read_text())
    measurements = {
        "profile": _profile(cases["profiles"]),
        "applications": _applications(cases["applications"]),
        "agent": {
            "single_tool_baseline": _agent(database, cases["agent"], scripted=False),
            "scripted_multi_step": _agent(database, cases["agent"], scripted=True),
        },
    }
    assert measurements["applications"]["withheld"] == 5
    assert measurements["agent"]["scripted_multi_step"]["invalid_calls_blocked"] == 3
    if path := os.getenv("NEXTMOVE_EVAL_OUTPUT"):
        Path(path).write_text(json.dumps(measurements, indent=2) + "\n")
