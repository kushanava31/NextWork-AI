"""A curated vocabulary for exact, boundary-aware skill entity recognition."""

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Skill:
    key: str
    name: str
    aliases: tuple[str, ...] = ()
    related: tuple[str, ...] = ()


VOCABULARY_VERSION = "2"
_SKILLS = (
    Skill("python", "Python", related=("pandas", "numpy")),
    Skill("pandas", "pandas", related=("python", "numpy")),
    Skill("numpy", "NumPy", related=("python", "pandas")),
    Skill(
        "scikit-learn", "scikit-learn", ("sklearn", "scikit learn"), ("python", "numpy")
    ),
    Skill("pytorch", "PyTorch", ("torch",), ("python", "tensorflow")),
    Skill("tensorflow", "TensorFlow", related=("python", "pytorch")),
    Skill("fastapi", "FastAPI", ("Fast API",), ("python", "django")),
    Skill("django", "Django", related=("python", "fastapi")),
    Skill("flask", "Flask", related=("python", "fastapi")),
    Skill("sqlalchemy", "SQLAlchemy", ("SQL Alchemy",), ("python", "sql")),
    Skill("pytest", "pytest", related=("python",)),
    Skill("httpx", "HTTPX", related=("python",)),
    Skill("sql", "SQL", ("Structured Query Language",), ("postgresql", "mysql")),
    Skill("postgresql", "PostgreSQL", ("Postgres",), ("sql", "sqlalchemy")),
    Skill("mysql", "MySQL", related=("sql",)),
    Skill("mongodb", "MongoDB", ("Mongo DB",)),
    Skill("redis", "Redis"),
    Skill(
        "javascript", "JavaScript", ("ECMAScript",), ("typescript", "react", "nodejs")
    ),
    Skill("typescript", "TypeScript", related=("javascript", "react")),
    Skill("nodejs", "Node.js", ("NodeJS",), ("javascript",)),
    Skill("react", "React", ("React.js", "ReactJS"), ("javascript", "typescript")),
    Skill("java", "Java", related=("spring-boot",)),
    Skill("spring-boot", "Spring Boot", related=("java",)),
    Skill("cpp", "C++", ("CPP", "C plus plus")),
    Skill("csharp", "C#", ("CSharp", "C sharp")),
    Skill("rust", "Rust"),
    Skill("golang", "Golang"),
    Skill("docker", "Docker", related=("kubernetes",)),
    Skill("kubernetes", "Kubernetes", ("K8s",), ("docker",)),
    Skill("git", "Git"),
    Skill("aws", "AWS", ("Amazon Web Services",)),
    Skill("latex", "LaTeX"),
    Skill("html", "HTML"),
    Skill("css", "CSS"),
    Skill("react-native", "React Native", related=("react",)),
    Skill("nextjs", "Next.js", ("NextJS",), ("react", "nodejs")),
    Skill("vue", "Vue.js", ("VueJS",)),
    Skill("angular", "Angular"),
    Skill("flutter", "Flutter", related=("dart",)),
    Skill("dart", "Dart"),
    Skill("kotlin", "Kotlin"),
    Skill("swift", "Swift"),
    Skill("figma", "Figma"),
    Skill("ux-research", "UX research", ("user research",)),
    Skill("accessibility", "Web accessibility", ("WCAG",)),
    Skill("product-analytics", "Product analytics"),
    Skill("ab-testing", "A/B testing", ("split testing",)),
    Skill("statistics", "Statistics"),
    Skill("reproducibility", "Reproducibility"),
    Skill("airflow", "Apache Airflow", ("Airflow",), ("python",)),
    Skill("spark", "Apache Spark", ("PySpark",)),
    Skill("kafka", "Apache Kafka", ("Kafka",)),
    Skill("dbt", "dbt"),
    Skill("terraform", "Terraform"),
    Skill("azure", "Microsoft Azure", ("Azure",)),
    Skill("gcp", "Google Cloud Platform", ("GCP", "Google Cloud")),
    Skill("cicd", "CI/CD", ("continuous integration and delivery",)),
    Skill("linux", "Linux"),
    Skill("owasp", "OWASP Top 10", ("OWASP",)),
    Skill("threat-modeling", "Threat modeling", ("threat modelling",)),
    Skill("networking", "Computer networking"),
    Skill("machine-learning", "Machine learning"),
    Skill("rag", "Retrieval-augmented generation", ("RAG",)),
    Skill("nlp", "Natural language processing", ("NLP",)),
    Skill("rest", "REST APIs", ("REST API", "RESTful API", "RESTful APIs")),
    Skill("graphql", "GraphQL"),
)
VOCABULARY = {skill.key: skill for skill in _SKILLS}


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


_ALIASES = {
    _normalize(alias): skill.key
    for skill in _SKILLS
    for alias in (skill.name, *skill.aliases)
}
_TERM = re.compile(
    r"(?<![\w+#.-])(?:"
    + "|".join(re.escape(term) for term in sorted(_ALIASES, key=len, reverse=True))
    + r")(?![\w+#-]|\.\w)",
)


def skill_key(value: str) -> str:
    key = _normalize(value)
    if key in VOCABULARY:
        return key
    if key not in _ALIASES:
        raise ValueError("Skill is outside the current vocabulary.")
    return _ALIASES[key]


def find_skills(text: str) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(_ALIASES[match[0]] for match in _TERM.finditer(_normalize(text)))
    )


def dictionary_skills(text: str) -> tuple[str, ...]:
    """Single-token lookup baseline, intentionally unable to match longer aliases."""
    return tuple(
        dict.fromkeys(
            _ALIASES[token] for token in _normalize(text).split() if token in _ALIASES
        )
    )
