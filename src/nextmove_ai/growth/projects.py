"""Select original portfolio projects that cover multiple observed gaps."""

from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from nextmove_ai.profile.taxonomy import PREREQUISITES

from .models import (
    GapState,
    MarketReport,
    ProjectMilestone,
    ProjectRecommendation,
    SkillGap,
)


@dataclass(frozen=True)
class _Project:
    title: str
    skills: tuple[str, ...]
    steps: tuple[tuple[str, str], ...]
    completion: str


_PROJECTS = (
    _Project(
        "Public dataset API with auditable updates",
        ("python", "fastapi", "postgresql", "sql", "pytest", "docker", "git"),
        (
            (
                "Define a SQL schema for a small public dataset and build a repeatable import.",
                "Versioned migration and sample input.",
            ),
            (
                "Build paginated endpoints with validation and one documented error path.",
                "OpenAPI examples and recorded example calls.",
            ),
            (
                "Containerize the service and test idempotence and invalid input.",
                "A clean setup run, test log and short demo.",
            ),
        ),
        "Share original source commits, a reproducible setup guide, one demo and a test report.",
    ),
    _Project(
        "Reproducible tabular ML benchmark",
        ("python", "pandas", "numpy", "scikit-learn", "pytest", "git"),
        (
            (
                "Define a question, choose a licensed public dataset and document its limits.",
                "Dataset card and a versioned preparation script.",
            ),
            (
                "Compare simple baselines using a fixed split and appropriate metrics.",
                "Reproducible evaluation table and experiment configuration.",
            ),
            (
                "Add leakage checks and write an error-analysis report.",
                "Tests plus a report with representative errors.",
            ),
        ),
        "Publish the scripts, dataset provenance, reproducibility instructions and a held-out results table.",
    ),
    _Project(
        "Image classifier with explicit failure analysis",
        ("python", "pytorch", "numpy", "pytest", "docker", "git"),
        (
            (
                "Set up a public image dataset with train, validation and test splits.",
                "Dataset manifest with split checks.",
            ),
            (
                "Train and compare a small baseline and a lightweight transfer model.",
                "Config, logs, and evaluation plots.",
            ),
            (
                "Build a reproducible inference entry point and describe failure cases.",
                "Demo clips, tests and annotated mistakes.",
            ),
        ),
        "Provide a reproducible inference example, held-out results and model limitations.",
    ),
    _Project(
        "Accessible full-stack opportunity explorer",
        ("javascript", "typescript", "react", "nodejs", "postgresql", "sql", "git"),
        (
            (
                "Define an original small catalogue with search and saved filters.",
                "Typed schema and endpoint contract.",
            ),
            (
                "Implement accessible client views and loading, empty and error states.",
                "Keyboard walkthrough and component tests.",
            ),
            (
                "Connect the interface to a persistent API and test one complete workflow.",
                "Recorded demo, seeded data and test logs.",
            ),
        ),
        "Share source, a walkthrough and tests covering accessibility and data flow.",
    ),
    _Project(
        "Container deployment and incident exercise",
        ("docker", "kubernetes", "aws", "python", "git", "pytest"),
        (
            (
                "Containerize a small authored service with health checks and bounded resources.",
                "Container configuration and smoke checks.",
            ),
            (
                "Deploy to a local Kubernetes cluster and automate rollout and rollback.",
                "Manifests and a scripted rollback demonstration.",
            ),
            (
                "Document a simulated outage and compare local deployment with an optional AWS sandbox.",
                "Incident timeline, metrics and a deployment comparison.",
            ),
        ),
        "Provide reproducible manifests and an incident report. Claim AWS use only after an actual deployment.",
    ),
    _Project(
        "Transactional Java reservation service",
        ("java", "spring-boot", "postgresql", "sql", "docker", "git"),
        (
            (
                "Model reservations and conflict constraints.",
                "Schema migrations and documented invariants.",
            ),
            (
                "Implement REST endpoints with conflict and validation handling.",
                "Sample API calls and concurrency test cases.",
            ),
            (
                "Package the service and document transaction behavior.",
                "Docker setup, test logs and an explanation of one failure mode.",
            ),
        ),
        "Provide a reproducible demo and tests showing duplicate or concurrent requests handled consistently.",
    ),
    _Project(
        "Reproducible event data pipeline",
        ("sql", "airflow", "spark", "dbt", "pytest"),
        (
            (
                "Define an event schema and ingest a public dataset.",
                "Versioned schema and fixture.",
            ),
            (
                "Build a repeatable staged pipeline.",
                "Run log, validation failures and idempotent rerun.",
            ),
        ),
        "Publish sample input, lineage diagram and a reproducible test run.",
    ),
    _Project(
        "Accessible mobile task tracker",
        ("flutter", "dart", "accessibility", "figma", "ux-research"),
        (
            ("Design an accessible end-to-end flow.", "Prototype and test plan."),
            (
                "Implement the flow and document usability findings.",
                "Screen reader checks and test cases.",
            ),
        ),
        "Publish the source, an accessible demo and a concise account of revisions.",
    ),
    _Project(
        "Threat model a local demo service",
        ("threat-modeling", "owasp", "linux", "networking"),
        (
            (
                "Map trust boundaries for a local demo service.",
                "Documented data flows and assumptions.",
            ),
            (
                "Check authentication and logging requirements.",
                "Defensive test checklist and remediation evidence.",
            ),
        ),
        "Document defensive controls and evidence with a reproducible service setup.",
    ),
)


def project_key(title: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"nextwork.ai/project-template/{title}")


def has_project(key: UUID) -> bool:
    return any(project_key(project.title) == key for project in _PROJECTS)


def recommend_projects(
    market: MarketReport, gaps: tuple[SkillGap, ...], *, limit: int = 3
) -> tuple[ProjectRecommendation, ...]:
    if not market.sufficient_for_summary:
        return ()
    weight = {
        gap.skill: 2 * gap.required_postings + gap.preferred_postings
        for gap in gaps
        if gap.state != GapState.SUPPORTED
    }
    by_skill = {
        item.skill: item for item in (*market.preferred_skills, *market.required_skills)
    }
    remaining = set(weight)
    selected = []
    while remaining and len(selected) < limit:
        scored = [
            (project, remaining.intersection(project.skills))
            for project in _PROJECTS
            if project.title not in {item.title for item in selected}
        ]
        viable = [(project, covered) for project, covered in scored if covered]
        if not viable:
            break
        project, covered = min(
            viable,
            key=lambda item: (
                len(item[1]) < 2,
                -sum(weight[skill] for skill in item[1]),
                -len(item[1]),
                item[0].title,
            ),
        )
        ordered = sorted(covered, key=lambda skill: (-weight[skill], skill))
        evidence = {}
        for skill in ordered:
            for citation in by_skill[skill].evidence[:1]:
                evidence.setdefault(
                    (citation.opportunity_id, citation.excerpt), citation
                )
        selected.append(
            ProjectRecommendation(
                project_key=project_key(project.title),
                target_role=market.role,
                prerequisites=tuple(
                    sorted(
                        {
                            prereq
                            for skill in project.skills
                            for prereq in PREREQUISITES.get(skill, ())
                        }
                        - set(project.skills)
                    )
                ),
                evaluation_criteria=tuple(proof for _, proof in project.steps),
                title=project.title,
                develops=project.skills,
                addresses=tuple(ordered),
                why=f"This project gives you artifacts for {len(ordered)} gaps mentioned in the sampled {market.role} postings.",
                motivated_by=tuple(evidence.values()),
                milestones=tuple(
                    ProjectMilestone(step=step, demonstration=proof)
                    for step, proof in project.steps
                ),
                completion_evidence=project.completion,
            )
        )
        remaining -= covered
    return tuple(selected)
