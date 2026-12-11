"""Versioned, evaluation-only synthetic fixtures for Indian early-career ranking."""

from uuid import NAMESPACE_URL, uuid5

from nextmove_ai.recommendations.evaluate import EvaluationData

VERSION = 2
ROLES = (
    (
        "frontend",
        "Frontend Engineer",
        ("javascript", "react", "css"),
        "accessibility",
        "Design accessible interfaces and test keyboard navigation",
    ),
    (
        "backend",
        "Backend Engineer",
        ("python", "fastapi", "postgresql"),
        "docker",
        "Develop service endpoints and test database migrations",
    ),
    (
        "full-stack",
        "Full Stack Engineer",
        ("typescript", "react", "nodejs"),
        "sql",
        "Build dashboards and implement a service API",
    ),
    (
        "machine-learning",
        "ML Engineer",
        ("python", "pytorch", "statistics"),
        "numpy",
        "Compare model baselines and evaluate prediction errors",
    ),
    (
        "data-science",
        "Data Scientist",
        ("python", "pandas", "statistics"),
        "ab-testing",
        "Analyze observations and reproduce statistical results",
    ),
    (
        "data-engineering",
        "Data Engineer",
        ("sql", "airflow", "spark"),
        "kafka",
        "Maintain import pipelines and validate input schemas",
    ),
    (
        "security",
        "Security Analyst",
        ("owasp", "threat-modeling", "linux"),
        "networking",
        "Review authentication controls and document control failures",
    ),
    (
        "devops",
        "DevOps Engineer",
        ("cicd", "docker", "kubernetes"),
        "terraform",
        "Automate build checks and document rollback procedures",
    ),
    (
        "mobile",
        "Mobile Developer",
        ("flutter", "dart", "git"),
        "accessibility",
        "Implement offline screens and test navigation flows",
    ),
    (
        "design",
        "UX Designer",
        ("figma", "ux-research", "accessibility"),
        "product-analytics",
        "Prototype a user flow and evaluate usability findings",
    ),
)
CITIES = (
    ("Bengaluru", "bengaluru"),
    ("Hyderabad", "hyderabad"),
    ("Pune", "pune"),
    ("Mumbai", "mumbai"),
    ("Delhi", "delhi-ncr"),
)


def _id(label):
    return uuid5(NAMESPACE_URL, f"synthetic.nextwork.example/phase17/{label}")


def dataset():
    listings, profiles = [], []
    metadata = {}
    for role, title, skills, preferred, task in ROLES:
        for index in range(50):
            domain, older, location = role, index >= 30, index % 5
            tier = index // 10
            city, city_key = CITIES[location]
            label = f"{role}-{index:02}"
            employer = f"Synthetic Employer {index % 16:02}"
            condition = (
                "At least 2 years of experience"
                if older
                else "No prior experience required"
            )
            requirements = skills if tier % 2 == 0 else skills[:2]
            described = ", ".join(requirements)
            if index % 7 == 0:
                described = described.replace("javascript", "ECMAScript").replace(
                    "postgresql", "Postgres"
                )
            year = 2027 + (index % 2) if index % 4 == 1 else None
            academic = f". Applicants must graduate in {year}" if year else ""
            labelling = (
                f"Minimum qualifications: {described}\n"
                f"{condition}{academic}\n"
                f"Preferred skills: {preferred}\n"
                f"Responsibilities: {task}. This is an early career team."
            )
            if index % 9 == 0:
                labelling += (
                    "\nAbout us: Our partners sometimes use GraphQL and Terraform."
                )
            listing_id = _id(label)
            listings.append(
                {
                    "label": label,
                    "listing": {
                        "id": str(listing_id),
                        "title": title if older else f"{title} Internship",
                        "company": employer,
                        "description": labelling,
                        "country": "IN",
                        "location": f"{city}, India",
                        "india_locations": [city_key],
                        "employment_type": "full-time" if older else "internship",
                        "application_url": f"https://fixture.example/jobs/{label}",
                        "source_url": f"https://fixture.example/postings/{label}",
                    },
                }
            )
            metadata[label] = (domain, older, city, year, employer)
        for variant in range(5):
            older = variant >= 3
            city = CITIES[variant][0]
            year = (2026, 2027, 2028, 2024, 2025)[variant]
            prof_label = f"{role}-{variant}"
            profiles.append(
                {
                    "label": prof_label,
                    "candidate": {
                        "verified_skills": list(skills[: (2 if variant == 1 else 3)])
                        + ([preferred] if variant in {0, 3} else []),
                        "reported_skills": list(skills),
                        "projects": [
                            {
                                "skill": skills[0],
                                "project": f"Synthetic {role} project",
                                "excerpt": task,
                            }
                        ],
                        "professional_experience_years": 3 if older else 0,
                        "work_authorized_countries": ["IN"],
                        "education": [
                            {
                                "institution": "Synthetic Institute",
                                "degree": [
                                    "bachelor's",
                                    "diploma",
                                    "bachelor's",
                                    "master's",
                                    "bachelor's",
                                ][variant],
                                "graduation_year": year,
                                "completed": older,
                            }
                        ],
                        "preferences": {
                            "target_roles": [title],
                            "countries": ["IN"],
                            "locations": [city],
                            "employment_types": [
                                "full-time" if older else "internship"
                            ],
                        },
                    },
                }
            )
    for case in profiles:
        role, variant = case["label"].rsplit("-", 1)
        candidate = case["candidate"]
        year = candidate["education"][0]["graduation_year"]
        city = candidate["preferences"]["locations"][0]
        older = int(variant) >= 3
        # Evaluation labels derive from synthetic scenario metadata, not ranker predictions.
        adjacent = {
            "backend": "full-stack",
            "frontend": "full-stack",
            "full-stack": "frontend",
            "machine-learning": "data-science",
            "data-science": "machine-learning",
            "data-engineering": "backend",
            "devops": "backend",
            "security": "devops",
            "mobile": "frontend",
            "design": "frontend",
        }[role]
        case["grades"] = {}
        for label, (domain, experience, location, stated_year, _) in metadata.items():
            eligible = (
                older == experience and city == location and stated_year in (None, year)
            )
            index = int(label.rsplit("-", 1)[1])
            grade = 0
            if eligible and domain == role:
                grade = 3 if int(variant) != 1 or index // 10 % 2 else 2
            elif eligible and domain == adjacent:
                grade = 1
            case["grades"][label] = grade
    return EvaluationData.model_validate(
        {
            "version": VERSION,
            "purpose": "evaluation-only",
            "provenance": "Generated from hand-authored synthetic role templates and scenario labels. No personal, employer or annotation data.",
            "listings": listings,
            "profiles": profiles,
        }
    ), metadata
