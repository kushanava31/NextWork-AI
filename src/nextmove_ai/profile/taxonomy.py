"""Curated career domains and directed skill relations."""

from typing import Literal

from pydantic import BaseModel

from .vocabulary import VOCABULARY, VOCABULARY_VERSION

DOMAIN_SKILLS = {
    "software-engineering": (
        "git",
        "pytest",
        "java",
        "cpp",
        "csharp",
        "rust",
        "golang",
    ),
    "frontend-development": (
        "html",
        "css",
        "javascript",
        "typescript",
        "react",
        "nextjs",
        "vue",
        "angular",
        "accessibility",
    ),
    "backend-development": (
        "python",
        "fastapi",
        "django",
        "flask",
        "nodejs",
        "spring-boot",
        "rest",
        "graphql",
        "postgresql",
        "mysql",
        "mongodb",
        "redis",
        "sqlalchemy",
        "httpx",
    ),
    "full-stack-development": ("react", "typescript", "nodejs", "rest", "sql"),
    "ai-engineering": ("rag", "nlp", "pytorch", "fastapi"),
    "machine-learning": (
        "machine-learning",
        "scikit-learn",
        "pytorch",
        "tensorflow",
        "numpy",
    ),
    "data-science": ("statistics", "pandas", "numpy", "python", "sql"),
    "data-engineering": ("airflow", "spark", "kafka", "dbt", "sql"),
    "cybersecurity": ("owasp", "threat-modeling", "networking", "linux"),
    "devops": ("docker", "kubernetes", "cicd", "git", "linux"),
    "cloud-computing": ("aws", "azure", "gcp", "terraform"),
    "mobile-development": ("kotlin", "swift", "flutter", "dart", "react-native"),
    "ui-ux": ("figma", "ux-research", "accessibility"),
    "product-management": ("product-analytics", "ux-research", "ab-testing"),
    "research-engineering": ("latex", "reproducibility", "statistics", "python"),
}
PREREQUISITES = {
    "react": ("javascript",),
    "nextjs": ("react",),
    "react-native": ("react",),
    "django": ("python",),
    "fastapi": ("python",),
    "spring-boot": ("java",),
    "postgresql": ("sql",),
    "airflow": ("python",),
    "dbt": ("sql",),
    "flutter": ("dart",),
    "scikit-learn": ("python", "statistics"),
    "rag": ("nlp",),
}


class SkillRelationship(BaseModel):
    skill: str
    relationship: Literal["domain", "related", "prerequisite", "alias"]
    target: str
    provenance: str = f"nextwork-vocabulary:{VOCABULARY_VERSION}"


def relationships(keys: set[str]) -> tuple[SkillRelationship, ...]:
    edges = []
    for key in sorted(keys & VOCABULARY.keys()):
        skill = VOCABULARY[key]
        for relation, targets in (
            (
                "domain",
                tuple(
                    domain
                    for domain, members in DOMAIN_SKILLS.items()
                    if key in members
                ),
            ),
            ("related", skill.related),
            ("prerequisite", PREREQUISITES.get(key, ())),
            ("alias", skill.aliases),
        ):
            edges.extend(
                SkillRelationship(skill=key, relationship=relation, target=target)
                for target in targets
            )
    return tuple(edges)
