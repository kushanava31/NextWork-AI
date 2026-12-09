"""Profile tests with labelled synthetic resumes, projects, and research documents."""

from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import pytest
from pydantic import ValidationError
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from nextmove_ai.profile.extraction import DocumentError, extract_pdf, extract_text
from nextmove_ai.profile.models import (
    AssessmentResult,
    CareerPreferences,
    DocumentKind,
    Education,
    EvidenceKind,
    EvidenceReview,
    FactField,
    FactReview,
    ProfileInfo,
    ProjectInput,
    ReviewDecision,
    ReviewState,
)
from nextmove_ai.profile.service import (
    ProfileNotFound,
    create_user,
    get_document,
    get_profile,
    ingest_pdf,
    ingest_project,
    ingest_research_text,
    list_documents,
    record_assessment,
    record_skill_claim,
    review_evidence,
    review_fact,
    set_career_preferences,
    set_profile,
)
from nextmove_ai.profile.vocabulary import find_skills, skill_key

_FIXTURES = Path(__file__).parent / "fixtures" / "profile"


def _example(name: str) -> str:
    return (_FIXTURES / f"synthetic_{name}.txt").read_text()


def _pdf(*pages: str, encrypt: bool = False) -> bytes:
    """Create simple searchable PDF pages from the labelled text fixtures."""
    writer = PdfWriter()
    for page_text in pages:
        page = writer.add_blank_page(width=612, height=792)
        if not page_text:
            continue
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject(
                    {
                        NameObject("/F1"): DictionaryObject(
                            {
                                NameObject("/Type"): NameObject("/Font"),
                                NameObject("/Subtype"): NameObject("/Type1"),
                                NameObject("/BaseFont"): NameObject("/Helvetica"),
                            }
                        ),
                    }
                ),
            }
        )
        instructions = ["BT /F1 11 Tf 14 TL 45 745 Td"]
        for line in page_text.splitlines():
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            instructions.append(f"({escaped}) Tj T*")
        instructions.append("ET")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(instructions).encode("ascii"))
        page.replace_contents(stream)
    if encrypt:
        writer.encrypt("fixture-password")
    data = BytesIO()
    writer.write(data)
    return data.getvalue()


def test_pdf_resume_extracts_facts_as_pending_and_records_page_lines():
    pages = extract_pdf(_pdf(_example("resume"), "Technical skills\nDocker"))
    result = extract_text(pages, DocumentKind.RESUME)
    known = {fact.field: fact for fact in result.facts}
    assert known[FactField.NAME].original_value == "Sample Candidate"
    assert (
        known[FactField.EDUCATION].original_value
        == "B.Tech, Sample Engineering College, 2026"
    )
    assert known[FactField.NAME].provenance.page == 1
    assert known[FactField.NAME].state == ReviewState.PENDING
    assert {item.skill for item in result.findings} == {
        "python",
        "postgresql",
        "cpp",
        "scikit-learn",
        "docker",
    }
    docker = next(item for item in result.findings if item.skill == "docker")
    assert docker.provenance.page == 2 and docker.provenance.line == 2
    assert all(item.kind == EvidenceKind.SELF_REPORTED for item in result.findings)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"not a PDF", "valid signature"),
        (b"%PDF-1.7\nbad data", "malformed"),
        (_pdf(""), "no extractable text"),
        (_pdf("Synthetic encrypted fixture", encrypt=True), "Encrypted PDFs"),
    ],
)
def test_pdf_rejects_unsupported_input(data, message):
    with pytest.raises(DocumentError, match=message):
        extract_pdf(data)


def test_research_and_project_evidence_requires_attribution_and_use():
    text = (_example("research"),)
    unattested = extract_text(text, DocumentKind.RESEARCH)
    assert all(item.kind == EvidenceKind.UNAVAILABLE for item in unattested.findings)
    attested = extract_text(text, DocumentKind.RESEARCH, contribution_attested=True)
    assert {item.skill: item.kind for item in attested.findings} == {
        "scikit-learn": EvidenceKind.RESEARCH,
        "pytorch": EvidenceKind.UNAVAILABLE,
    }
    assert [item.field for item in attested.facts] == [FactField.TITLE]
    project = extract_text(
        (_example("project"),), DocumentKind.PROJECT, contribution_attested=True
    )
    assert {item.skill: item.kind for item in project.findings} == {
        "fastapi": EvidenceKind.PROJECT,
        "postgresql": EvidenceKind.PROJECT,
        "docker": EvidenceKind.UNAVAILABLE,
    }


def test_no_unlabelled_personal_facts_or_capabilities_are_invented():
    result = extract_text(
        (
            "A display header\nUnverified University and Employer\n"
            "Seeking Python roles. Planned to learn React. Never used TensorFlow.",
        ),
        DocumentKind.RESUME,
    )
    assert not result.facts
    assert all(item.kind == EvidenceKind.UNAVAILABLE for item in result.findings)
    assert skill_key("PostgreSQL") == skill_key(" Postgres ")
    assert find_skills(
        "JavaScript; Fast API; C# and C++; numpyish; nonpostgres; SQLAlchemy"
    ) == (
        "javascript",
        "fastapi",
        "csharp",
        "cpp",
        "sqlalchemy",
    )
    with pytest.raises(ValueError, match="outside"):
        skill_key("unknown synthetic skill")


def test_profile_ingest_and_review_preserve_original_evidence(database):
    user = create_user(database, ProfileInfo(name="Explicit user name"))
    set_profile(
        database,
        user,
        ProfileInfo(
            name="Reviewed user name",
            education=(Education(institution="Sample College", degree="B.Tech"),),
        ),
    )
    set_career_preferences(
        database, user, CareerPreferences(target_roles=("Backend Engineer",))
    )
    data = _pdf(_example("resume"))
    document = ingest_pdf(
        database, user, "/fake/private/path/synthetic_resume.pdf", data
    )
    assert document.filename == "synthetic_resume.pdf"
    assert not get_profile(database, user).reviewed_facts
    assert ingest_pdf(database, user, "copy.pdf", data).id == document.id
    assert [item.id for item in list_documents(database, user)] == [document.id]

    email = next(item for item in document.facts if item.field == FactField.EMAIL)
    with pytest.raises(ValidationError, match="email address"):
        review_fact(
            database,
            user,
            document.id,
            FactReview(
                fact_id=email.id,
                decision=ReviewDecision.ACCEPTED,
                corrected_value="invalid",
            ),
        )
    reviewed = review_fact(
        database,
        user,
        document.id,
        FactReview(
            fact_id=email.id,
            decision=ReviewDecision.ACCEPTED,
            corrected_value="corrected@example.test",
        ),
    )
    assert reviewed.original_value == "candidate@example.test"
    assert reviewed.corrected_value == "corrected@example.test"
    assert reviewed.reviewed_at is not None

    cpp = next(item for item in document.evidence if item.skill == "cpp")
    reject = review_evidence(
        database,
        user,
        EvidenceReview(
            evidence_id=cpp.id,
            decision=ReviewDecision.REJECTED,
        ),
    )
    assert reject.state == ReviewState.REJECTED
    profile = get_profile(database, user)
    assert profile.information.name == "Reviewed user name"
    assert profile.information.education[0].degree == "B.Tech"
    assert profile.preferences.target_roles == ("Backend Engineer",)
    assert profile.reviewed_facts[0].fact == reviewed
    assert "cpp" not in {item.key for item in profile.skills}
    original = get_document(database, user, document.id)
    assert original.pages[0].startswith("SYNTHETIC RESUME")
    assert any(
        item.id == cpp.id and item.state == ReviewState.REJECTED
        for item in original.evidence
    )


def test_skill_review_correction_does_not_transfer_project_evidence(database):
    user = create_user(database)
    project = ProjectInput(
        title="Synthetic lab inventory",
        description=_example("project"),
        contribution_attested=True,
    )
    doc = ingest_project(database, user, project)
    assert ingest_project(database, user, project).project_id == doc.project_id
    original = next(item for item in doc.evidence if item.skill == "fastapi")
    corrected = review_evidence(
        database,
        user,
        EvidenceReview(
            evidence_id=original.id,
            decision=ReviewDecision.ACCEPTED,
            corrected_skill="Flask",
        ),
    )
    assert (corrected.skill, corrected.kind) == ("flask", EvidenceKind.SELF_REPORTED)
    assert (corrected.original_skill, corrected.original_kind) == (
        "fastapi",
        EvidenceKind.PROJECT,
    )
    assert corrected.provenance == original.provenance
    profile = get_profile(database, user)
    assert len(profile.projects) == 1 and profile.projects[0].document_id == doc.id


def test_evidence_categories_remain_distinct(database):
    user = create_user(database)
    record_skill_claim(database, user, "Python")
    record_skill_claim(database, user, "K8s", available=False)
    project = ingest_project(
        database,
        user,
        ProjectInput(
            title="Synthetic lab inventory",
            description=_example("project"),
            contribution_attested=True,
        ),
    )
    research = ingest_pdf(
        database,
        user,
        "research.pdf",
        _pdf(_example("research")),
        kind=DocumentKind.RESEARCH,
        contribution_attested=True,
    )
    assessment = AssessmentResult(
        name="Synthetic SQL practical",
        issuer="Sample assessor",
        skill="SQL",
        score=8,
        maximum=10,
        passing_score=6,
        artifact_url="https://example.test/assessment/result",
        assessed_at=datetime.now(UTC),
    )
    assert record_assessment(database, user, assessment).kind == EvidenceKind.ASSESSMENT
    failed = assessment.model_copy(update={"score": 2})
    assert record_assessment(database, user, failed).kind == EvidenceKind.UNAVAILABLE
    assert {item.kind for item in project.evidence} == {
        EvidenceKind.PROJECT,
        EvidenceKind.UNAVAILABLE,
    }
    assert {item.kind for item in research.evidence} == {
        EvidenceKind.RESEARCH,
        EvidenceKind.UNAVAILABLE,
    }
    assert {
        item.kind
        for skill in get_profile(database, user).skills
        for item in skill.evidence
    } == set(EvidenceKind)


def test_profile_records_are_scoped_to_the_owner(database):
    owner, other = create_user(database), create_user(database)
    document = ingest_pdf(database, owner, "synthetic.pdf", _pdf(_example("resume")))
    assert list_documents(database, other) == ()
    with pytest.raises(ProfileNotFound):
        get_document(database, other, document.id)
    with pytest.raises(ProfileNotFound):
        review_evidence(
            database,
            other,
            EvidenceReview(
                evidence_id=document.evidence[0].id,
                decision=ReviewDecision.ACCEPTED,
            ),
        )
    with pytest.raises(ProfileNotFound):
        review_fact(
            database,
            other,
            document.id,
            FactReview(
                fact_id=document.facts[0].id,
                decision=ReviewDecision.REJECTED,
            ),
        )


def test_utf8_research_document_uses_line_provenance(database):
    user = create_user(database)
    source = _example("research").encode()
    document = ingest_research_text(
        database, user, "benchmark.txt", source, contribution_attested=True
    )
    assert document.metadata["format"] == "text/plain"
    assert (
        ingest_research_text(
            database, user, "benchmark.txt", source, contribution_attested=True
        ).id
        == document.id
    )
    evidence = next(
        item for item in document.evidence if item.kind == EvidenceKind.RESEARCH
    )
    assert evidence.provenance.page is None and evidence.provenance.line == 3
    with pytest.raises(DocumentError, match="UTF-8"):
        ingest_research_text(database, user, "invalid.txt", b"\xff")
