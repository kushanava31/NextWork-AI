"""Synthetic rule cases for locations, work modes, and career-stage evidence."""

import pytest

from nextmove_ai.discovery.classification import classify, employment_type, work_mode
from nextmove_ai.discovery.geography import india_scope
from nextmove_ai.discovery.models import (
    CareerStage,
    EmploymentType,
    IndiaLocation,
    Location,
    WorkMode,
)


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Bangalore, Karnataka, India", IndiaLocation.BENGALURU),
        ("Hyderabad - Telangana", IndiaLocation.HYDERABAD),
        ("Pune, Maharashtra", IndiaLocation.PUNE),
        ("Navi Mumbai", IndiaLocation.MUMBAI),
        ("Gurugram, Haryana", IndiaLocation.DELHI_NCR),
        ("Chennai", IndiaLocation.CHENNAI),
        ("Kolkata", IndiaLocation.OTHER_INDIA),
        ("India", IndiaLocation.OTHER_INDIA),
        ("Hyderabad, Sindh, Pakistan", None),
        ("Indianapolis, IN", None),
    ],
)
def test_india_local_filters(label, expected) -> None:
    regions, evidence = india_scope((Location(name=label),), WorkMode.HYBRID, None)
    assert regions == ((expected,) if expected else ())
    assert evidence is None


@pytest.mark.parametrize(
    ("location", "country", "description", "expected"),
    [
        ("Remote-India only", None, None, True),
        ("Remote", "India", None, True),
        ("Remote", None, "India-based candidates are eligible.", True),
        ("Remote", None, "Open to candidates based in India.", True),
        (
            "Remote",
            None,
            "Remote anywhere. Our team supports customers in India.",
            False,
        ),
        ("Remote", None, "Not open to candidates based in India.", False),
        ("Bengaluru", None, "Remote worldwide", False),
        (
            "Remote, India",
            "IN",
            "Applicants must be based in the United States.",
            False,
        ),
        (
            "Remote, India",
            "IN",
            "This role is not open to candidates based in India.",
            False,
        ),
        ("Remote, India (US only)", "IN", None, False),
        ("Remote, Hyderabad, Pakistan", None, None, False),
        ("Remote, India Standard Time", None, None, False),
    ],
)
def test_remote_india_requires_positive_evidence(
    location, country, description, expected
) -> None:
    regions, evidence = india_scope(
        (Location(name=location, country=country),), WorkMode.REMOTE, description
    )
    assert (IndiaLocation.REMOTE_INDIA in regions) is expected
    assert bool(evidence) is expected


def test_multilocation_with_country_conflict() -> None:
    regions, _ = india_scope(
        (Location(name="Hyderabad", country="PK"), Location(name="Pune / Chennai")),
        WorkMode.ON_SITE,
        None,
    )
    assert regions == (IndiaLocation.PUNE, IndiaLocation.CHENNAI)


@pytest.mark.parametrize(
    ("title", "commitment", "description", "stage", "fresher"),
    [
        (
            "Machine Learning Intern",
            "Intern: Full Time",
            None,
            CareerStage.INTERNSHIP,
            None,
        ),
        ("Lead Generation Intern", "FullTime", None, CareerStage.INTERNSHIP, None),
        ("Internship Program Manager", None, None, CareerStage.EXPERIENCED, False),
        (
            "Junior Developer",
            None,
            "3–5 years of relevant experience",
            CareerStage.EXPERIENCED,
            False,
        ),
        (
            "Software Development Engineer 3",
            None,
            "2–5 years of experience",
            CareerStage.EXPERIENCED,
            False,
        ),
        ("Graduate Engineer Trainee", None, None, CareerStage.ENTRY_LEVEL, True),
        (
            "Software Engineer",
            None,
            "No prior experience required.",
            CareerStage.ENTRY_LEVEL,
            True,
        ),
        (
            "Software Engineer",
            None,
            "Experience: 1–2 years",
            CareerStage.ENTRY_LEVEL,
            False,
        ),
        (
            "Software Engineer",
            None,
            "Eligibility: 0–2 years of experience",
            CareerStage.ENTRY_LEVEL,
            True,
        ),
        (
            "Software Engineer",
            None,
            "2 years of work experience preferred",
            CareerStage.UNKNOWN,
            None,
        ),
        (
            "Associate",
            None,
            "Our team has 20 years of experience.",
            CareerStage.UNKNOWN,
            None,
        ),
        ("Apprentice", "Apprentice", None, CareerStage.ENTRY_LEVEL, None),
        (
            "Junior Engineer",
            None,
            "Freshers are not eligible.",
            CareerStage.ENTRY_LEVEL,
            False,
        ),
    ],
)
def test_career_classification(title, commitment, description, stage, fresher) -> None:
    result = classify(title, employment_type(commitment, title), description, ())
    assert result.stage == stage
    assert result.fresher_eligible is fresher


def test_source_workplace_and_employment_mappings() -> None:
    assert work_mode("OnSite", ("Remote",)) == WorkMode.ON_SITE
    assert work_mode(None, ("Hybrid - Chennai",)) == WorkMode.HYBRID
    assert (
        employment_type("Employee: Full Time", "Engineer") == EmploymentType.FULL_TIME
    )
    assert (
        employment_type("Contingent Worker: Full Time", "Engineer")
        == EmploymentType.CONTRACT
    )
