"""Run labelled synthetic extraction and exploratory alias normalization."""

import json
from dataclasses import asdict
from hashlib import sha256

import numpy as np

from nextmove_ai.profile.extraction import extract_text
from nextmove_ai.profile.models import DocumentKind
from nextmove_ai.profile.vocabulary import (
    VOCABULARY,
    dictionary_skills,
    find_skills,
    skill_key,
)
from nextmove_ai.recommendations.embeddings import MiniLM
from nextmove_ai.recommendations.skill_signals import skill_mentions

CASES = (
    ("resume", "Skills: ECMAScript, ReactJS and CSS", ("javascript", "react", "css")),
    (
        "resume",
        "Skills: Java, Spring Boot and PostgreSQL",
        ("java", "spring-boot", "postgresql"),
    ),
    ("resume", "Skills: C++ and C sharp", ("cpp", "csharp")),
    ("resume", "Never used Kubernetes", ()),
    ("resume", "No prior experience with GraphQL", ()),
    ("resume", "Keywords: Javascriptish, SQLTooling, PyTorch", ("pytorch",)),
    (
        "project",
        "Built two dashboards using React Native and TypeScript",
        ("react-native", "typescript"),
    ),
    (
        "project",
        "I implemented a Fast API service backed by Postgres",
        ("fastapi", "postgresql"),
    ),
    (
        "project",
        "I used Apache Kafka and dbt for the ingestion pipeline",
        ("kafka", "dbt"),
    ),
    ("project", "Built an app in Flutter and Dart", ("flutter", "dart")),
    ("project", "Did not use Azure in the implementation", ()),
    (
        "project",
        "Created the UI prototype in Figma and ran user research",
        ("figma", "ux-research"),
    ),
    (
        "research",
        "Methods: we trained models using Scikit Learn and NumPy",
        ("scikit-learn", "numpy"),
    ),
    (
        "research",
        "We compared split testing and statistics methods",
        ("ab-testing", "statistics"),
    ),
    (
        "research",
        "The appendix contains LaTeX and reproducibility notes",
        ("latex", "reproducibility"),
    ),
    ("job", "Required skills: SQL and SparkWare", ("sql",)),
    ("job", "Preferred skills: CI/CD and Docker", ("cicd", "docker")),
    ("job", "Minimum qualifications: REST API design and Go templates", ("rest",)),
    (
        "job",
        "Experience with natural language processing and RAG is preferred",
        ("nlp", "rag"),
    ),
    ("job", "Designing ordinary spreadsheets is helpful", ()),
    ("repository", "README: Install Apache Airflow and PySpark", ("airflow", "spark")),
    (
        "repository",
        "Architecture: Microsoft Azure with Terraform",
        ("azure", "terraform"),
    ),
    ("repository", "docs/test.md mentions Git and pytest", ("git", "pytest")),
    ("user", "Postgres", ("postgresql",)),
    ("user", "NodeJS", ("nodejs",)),
    ("user", "structured query language", ("sql",)),
)
ALIASES = (
    ("an Amazon cloud service account", "aws"),
    ("the Python library for tabular dataframe processing", "pandas"),
    ("a container orchestration platform called k8s", "kubernetes"),
    ("SpringBoot", "spring-boot"),
    ("pg database engine", "postgresql"),
    ("design and testing screen readers", "accessibility"),
    ("MATLAB", None),
    ("financial accounting", None),
    ("cat videos", None),
    ("C programming", None),
)


def counts(pairs):
    pairs = list(pairs)
    tp = sum(len(expected & actual) for expected, actual in pairs)
    fp = sum(len(actual - expected) for expected, actual in pairs)
    fn = sum(len(expected - actual) for expected, actual in pairs)
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
    }


def profile_entities(source, text):
    if source == "job":
        return {item.skill for item in skill_mentions(text)}
    if source == "repository":
        return set(find_skills(text))
    if source == "user":
        return {skill_key(text)}
    return {
        item.skill
        for item in extract_text(
            (text,), DocumentKind(source), contribution_attested=True
        ).findings
    }


def measure():
    methods = {
        "dictionary_tokens": lambda s, t: set(dictionary_skills(t)),
        "boundary_phrase_regex": lambda s, t: set(find_skills(t)),
        "contextual_entity_rules": profile_entities,
    }
    results = {}
    for method, detect in methods.items():
        rows = [
            (source, set(expected), detect(source, text))
            for source, text, expected in CASES
        ]
        results[method] = counts((expected, actual) for _, expected, actual in rows) | {
            "by_input": {
                source: counts(
                    (expected, actual)
                    for current, expected, actual in rows
                    if current == source
                )
                for source in sorted({entry[0] for entry in CASES})
            },
            "errors": [
                {
                    "source": source,
                    "missing": sorted(expected - actual),
                    "extra": sorted(actual - expected),
                }
                for source, expected, actual in rows
                if expected != actual
            ],
        }
    model = MiniLM(local_files_only=True)
    skills = list(VOCABULARY.values())
    names = model.encode(["; ".join((skill.name, *skill.aliases)) for skill in skills])
    candidates = model.encode([term for term, _ in ALIASES])
    normalization = []
    for (term, expected), scores in zip(ALIASES, candidates @ names.T, strict=True):
        top, second = np.argsort(scores)[-2:][::-1]
        predicted = (
            skills[top].key
            if (scores[top] >= 0.55 and scores[top] - scores[second] >= 0.06)
            else None
        )
        normalization.append(
            {
                "input": term,
                "expected": expected,
                "predicted": predicted,
                "similarity": float(scores[top]),
            }
        )
    return {
        "provenance": "Hand-authored synthetic expected entity sets. No independent annotation or real resumes.",
        "cases": len(CASES),
        "dataset_sha256": sha256(json.dumps([CASES, ALIASES]).encode()).hexdigest(),
        "methods": results,
        "semantic_normalization": {
            "model": model.key,
            "minimum_cosine": 0.55,
            "minimum_margin": 0.06,
            "correct": sum(
                row["expected"] == row["predicted"] for row in normalization
            ),
            "cases": normalization,
            "production_enabled": False,
        },
        "job_signal_examples": [
            asdict(mention)
            for mention in skill_mentions(
                "Required skills: Python.\nPreferred skills: Docker.\nAbout us: We use Git."
            )
        ],
    }


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
