"""User-scoped Python API for ingestion, review, and professional profiles."""

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePosixPath
from uuid import UUID, uuid4

import pypdf
from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from nextmove_ai.storage.identity import raw_json

from .extraction import (
    EXTRACTION_VERSION,
    MAX_TEXT_CHARACTERS,
    DocumentError,
    Extracted,
    extract_pdf,
    extract_text,
)
from .github import GitHubClient
from .models import (
    AssessmentResult,
    CareerPreferences,
    DocumentKind,
    DocumentSummary,
    DocumentView,
    EvidenceKind,
    EvidenceReview,
    EvidenceView,
    Fact,
    FactReview,
    ProfileInfo,
    ProfileView,
    ProjectInput,
    ProjectView,
    Provenance,
    RepositoryRef,
    ReviewedFact,
    ReviewState,
    SkillFinding,
    SkillView,
)
from .schema import (
    DocumentRow,
    EvidenceRow,
    PreferencesRow,
    ProfileRow,
    ProjectRow,
    SkillRow,
    UserRow,
    UserSkillRow,
)
from .vocabulary import VOCABULARY, VOCABULARY_VERSION, skill_key


class ProfileNotFound(LookupError):
    """The requested user or user-owned record does not exist."""


@dataclass(frozen=True)
class _DocumentDraft:
    kind: DocumentKind
    filename: str
    sha256: str
    source_key: str
    pages: tuple[str, ...]
    extraction: Extracted
    metadata: dict


def _digest(value: str | bytes) -> str:
    return hashlib.sha256(
        value.encode("utf-8") if isinstance(value, str) else value
    ).hexdigest()


def _require_user(session: Session, user_id: UUID, *, write: bool = False) -> None:
    statement = select(UserRow.id).where(UserRow.id == user_id)
    if write:
        statement = statement.with_for_update()
    if session.scalar(statement) is None:
        raise ProfileNotFound("Profile user was not found.")


def create_user(engine: Engine, information: ProfileInfo | None = None) -> UUID:
    """Create a local profile owner. Authentication belongs to the calling application."""
    with Session(engine) as session, session.begin():
        return initialize_user(session, information)


def initialize_user(session: Session, information: ProfileInfo | None = None) -> UUID:
    user_id = uuid4()
    now = datetime.now(UTC)
    catalogue = [
        {
            "key": item.key,
            "name": item.name,
            "aliases": list(item.aliases),
            "related": list(item.related),
        }
        for _, item in sorted(VOCABULARY.items())
    ]
    session.add(UserRow(id=user_id, created_at=now))
    session.flush()
    session.add_all(
        [
            ProfileRow(
                user_id=user_id,
                information=(information or ProfileInfo()).model_dump(mode="json"),
                updated_at=now,
            ),
            PreferencesRow(
                user_id=user_id,
                preferences=CareerPreferences().model_dump(mode="json"),
                updated_at=now,
            ),
        ]
    )
    statement = insert(SkillRow).values(catalogue)
    session.execute(
        statement.on_conflict_do_update(
            index_elements=[SkillRow.key],
            set_={
                "name": statement.excluded.name,
                "aliases": statement.excluded.aliases,
                "related": statement.excluded.related,
            },
            where=(
                SkillRow.name.is_distinct_from(statement.excluded.name)
                | SkillRow.aliases.is_distinct_from(statement.excluded.aliases)
                | SkillRow.related.is_distinct_from(statement.excluded.related)
            ),
        )
    )
    return user_id


def set_profile(engine: Engine, user_id: UUID, information: ProfileInfo) -> None:
    """Replace the explicit user-entered profile fields."""
    with Session(engine) as session, session.begin():
        _require_user(session, user_id, write=True)
        row = session.get_one(ProfileRow, user_id)
        row.information = information.model_dump(mode="json")
        row.updated_at = datetime.now(UTC)


def set_career_preferences(
    engine: Engine, user_id: UUID, preferences: CareerPreferences
) -> None:
    with Session(engine) as session, session.begin():
        _require_user(session, user_id, write=True)
        row = session.get_one(PreferencesRow, user_id)
        row.preferences = preferences.model_dump(mode="json")
        row.updated_at = datetime.now(UTC)


def _ensure_user_skill(session: Session, user_id: UUID, key: str) -> None:
    item = VOCABULARY[key]
    session.execute(
        insert(SkillRow)
        .values(
            key=key,
            name=item.name,
            aliases=list(item.aliases),
            related=list(item.related),
        )
        .on_conflict_do_nothing()
    )
    session.execute(
        insert(UserSkillRow)
        .values(
            skill_key=key,
            user_id=user_id,
        )
        .on_conflict_do_nothing()
    )


def _add_evidence(
    session: Session,
    user_id: UUID,
    finding: SkillFinding,
    *,
    document: DocumentRow | None = None,
    state: ReviewState = ReviewState.PENDING,
) -> EvidenceRow:
    key = skill_key(finding.skill)
    provenance = finding.provenance.model_dump(mode="json")
    fingerprint = _digest(
        raw_json(
            [str(document.id) if document else None, key, finding.kind, provenance]
        )
    )
    existing = session.scalar(
        select(EvidenceRow).where(
            EvidenceRow.user_id == user_id, EvidenceRow.fingerprint == fingerprint
        )
    )
    if existing is not None:
        return existing

    _ensure_user_skill(session, user_id, key)
    now = datetime.now(UTC)
    row = EvidenceRow(
        user_id=user_id,
        skill_key=key,
        original_skill=key,
        kind=finding.kind,
        state=state,
        document_id=document.id if document else None,
        project_id=document.project_id if document else None,
        fingerprint=fingerprint,
        provenance=provenance,
        created_at=now,
        reviewed_at=now if state != ReviewState.PENDING else None,
    )
    session.add(row)
    session.flush()
    return row


def _to_evidence(row: EvidenceRow) -> EvidenceView:
    kind = EvidenceKind(row.kind)
    corrected = row.skill_key != row.original_skill
    effective_kind = (
        EvidenceKind.SELF_REPORTED
        if corrected and kind != EvidenceKind.UNAVAILABLE
        else kind
    )
    return EvidenceView(
        id=row.id,
        skill=row.skill_key,
        original_skill=row.original_skill,
        original_kind=kind,
        kind=effective_kind,
        provenance=Provenance.model_validate(row.provenance),
        state=row.state,
        document_id=row.document_id,
        project_id=row.project_id,
        reviewed_at=row.reviewed_at,
    )


def record_skill_claim(
    engine: Engine, user_id: UUID, skill: str, *, available: bool = True
) -> EvidenceView:
    """Add an explicit user declaration or mark evidence as unavailable."""
    finding = SkillFinding(
        skill=skill_key(skill),
        kind=EvidenceKind.SELF_REPORTED if available else EvidenceKind.UNAVAILABLE,
        provenance=Provenance(
            origin="user",
            method="manual-skill-v1",
            quote="Skill declared by the user."
            if available
            else "The user reported no available evidence.",
        ),
    )
    with Session(engine) as session, session.begin():
        _require_user(session, user_id, write=True)
        return _to_evidence(
            _add_evidence(session, user_id, finding, state=ReviewState.ACCEPTED)
        )


def record_assessment(
    engine: Engine, user_id: UUID, result: AssessmentResult
) -> EvidenceView:
    """Record an actual result supplied by a trusted assessor integration."""
    kind = (
        EvidenceKind.ASSESSMENT
        if result.score >= result.passing_score
        else EvidenceKind.UNAVAILABLE
    )
    finding = SkillFinding(
        skill=skill_key(result.skill),
        kind=kind,
        provenance=Provenance(
            origin="assessment",
            method="assessment-result-v1",
            url=result.artifact_url,
            quote=f"{result.name}, issued by {result.issuer}. Score {result.score}/{result.maximum}. "
            f"Passing score {result.passing_score}. Assessed {result.assessed_at.isoformat()}.",
        ),
    )
    with Session(engine) as session, session.begin():
        _require_user(session, user_id, write=True)
        return _to_evidence(
            _add_evidence(session, user_id, finding, state=ReviewState.ACCEPTED)
        )


def _view_document(session: Session, row: DocumentRow) -> DocumentView:
    evidence = session.scalars(
        select(EvidenceRow)
        .where(
            EvidenceRow.document_id == row.id,
            EvidenceRow.user_id == row.user_id,
        )
        .order_by(EvidenceRow.skill_key, EvidenceRow.created_at, EvidenceRow.id)
    )
    return DocumentView(
        id=row.id,
        kind=row.kind,
        filename=row.filename,
        sha256=row.sha256,
        project_id=row.project_id,
        metadata=row.extraction,
        pages=tuple(row.pages),
        facts=tuple(Fact.model_validate(fact) for fact in row.facts),
        evidence=tuple(_to_evidence(item) for item in evidence),
    )


def _owned_document(session: Session, user_id: UUID, document_id: UUID) -> DocumentRow:
    row = session.scalar(
        select(DocumentRow).where(
            DocumentRow.id == document_id, DocumentRow.user_id == user_id
        )
    )
    if row is None:
        raise ProfileNotFound("Document was not found for this user.")
    return row


def get_document(engine: Engine, user_id: UUID, document_id: UUID) -> DocumentView:
    with Session(engine) as session:
        return _view_document(session, _owned_document(session, user_id, document_id))


def list_documents(
    engine: Engine, user_id: UUID, *, limit: int | None = None, offset: int = 0
) -> tuple[DocumentSummary, ...]:
    with Session(engine) as session:
        _require_user(session, user_id)
        documents = session.execute(
            select(
                DocumentRow.id,
                DocumentRow.kind,
                DocumentRow.filename,
                DocumentRow.project_id,
                DocumentRow.created_at,
            )
            .where(DocumentRow.user_id == user_id)
            .order_by(DocumentRow.created_at.desc(), DocumentRow.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return tuple(DocumentSummary.model_validate(row._mapping) for row in documents)


def _store_document(
    session: Session,
    user_id: UUID,
    draft: _DocumentDraft,
    project_id: UUID | None = None,
) -> DocumentView:
    existing = session.scalar(
        select(DocumentRow).where(
            DocumentRow.user_id == user_id,
            DocumentRow.kind == draft.kind,
            DocumentRow.source_key == draft.source_key,
        )
    )
    if existing is not None:
        return _view_document(session, existing)

    row = DocumentRow(
        user_id=user_id,
        project_id=project_id,
        kind=draft.kind,
        filename=draft.filename,
        sha256=draft.sha256,
        source_key=draft.source_key,
        pages=list(draft.pages),
        extraction=draft.metadata,
        facts=[fact.model_dump(mode="json") for fact in draft.extraction.facts],
        created_at=datetime.now(UTC),
    )
    session.add(row)
    session.flush()
    for finding in sorted(draft.extraction.findings, key=lambda item: item.skill):
        _add_evidence(session, user_id, finding, document=row)
    return _view_document(session, row)


def _document_name(filename: str, suffix: str) -> str:
    name = PurePosixPath(filename.replace("\\", "/")).name
    if (
        not name.casefold().endswith(suffix)
        or len(name) > 255
        or any(ord(char) < 32 for char in name)
    ):
        raise DocumentError(f"Provide a valid {suffix} filename.")
    return name


def ingest_pdf(
    engine: Engine,
    user_id: UUID,
    filename: str,
    data: bytes,
    *,
    kind: DocumentKind = DocumentKind.RESUME,
    contribution_attested: bool = False,
    preserve_original: bool = False,
) -> DocumentView:
    """Extract a resume or research PDF into unreviewed facts and evidence."""
    if kind not in {DocumentKind.RESUME, DocumentKind.RESEARCH}:
        raise DocumentError("PDF input must be a resume or research document.")
    name = _document_name(filename, ".pdf")
    with Session(engine) as session:
        _require_user(session, user_id)
    pages = extract_pdf(data)
    digest = _digest(data)
    attested = kind == DocumentKind.RESEARCH and contribution_attested
    draft = _DocumentDraft(
        kind,
        name,
        digest,
        f"{digest}:{attested}",
        pages,
        extract_text(pages, kind, contribution_attested=attested),
        {
            "extractor": EXTRACTION_VERSION,
            "pdf_parser": f"pypdf {pypdf.__version__}",
            "vocabulary_version": VOCABULARY_VERSION,
            "contribution_attested": attested,
            "pages_without_text": [
                index for index, page in enumerate(pages, 1) if not page
            ],
        },
    )
    with Session(engine) as session, session.begin():
        _require_user(session, user_id, write=True)
        result = _store_document(session, user_id, draft)
        if preserve_original and kind == DocumentKind.RESUME:
            session.get_one(DocumentRow, result.id).original_pdf = data
        return result


def original_resume(engine: Engine, user_id: UUID, document_id: UUID) -> bytes:
    with Session(engine) as session:
        original = session.scalar(
            select(DocumentRow.original_pdf).where(
                DocumentRow.id == document_id,
                DocumentRow.user_id == user_id,
                DocumentRow.kind == DocumentKind.RESUME,
            )
        )
        if original is None:
            raise ProfileNotFound("An original PDF is unavailable for this résumé.")
        return original


def ingest_research_text(
    engine: Engine,
    user_id: UUID,
    filename: str,
    data: bytes,
    *,
    contribution_attested: bool = False,
) -> DocumentView:
    """Ingest a UTF-8 research document through the same rules as a research PDF."""
    name = _document_name(filename, ".txt")
    if len(data) > MAX_TEXT_CHARACTERS or b"\x00" in data:
        raise DocumentError("Provide a UTF-8 text document of at most 250,000 bytes.")
    try:
        text = data.decode("utf-8-sig").strip()
    except UnicodeDecodeError as exc:
        raise DocumentError("Research text must be valid UTF-8.") from exc
    if not text:
        raise DocumentError("Research text is empty.")
    pages = (text,)
    digest = _digest(data)
    draft = _DocumentDraft(
        DocumentKind.RESEARCH,
        name,
        digest,
        f"text:{digest}:{contribution_attested}",
        pages,
        extract_text(
            pages,
            DocumentKind.RESEARCH,
            contribution_attested=contribution_attested,
            paginated=False,
        ),
        {
            "extractor": EXTRACTION_VERSION,
            "format": "text/plain",
            "vocabulary_version": VOCABULARY_VERSION,
            "contribution_attested": contribution_attested,
        },
    )
    with Session(engine) as session, session.begin():
        _require_user(session, user_id, write=True)
        return _store_document(session, user_id, draft)


def _save_project(
    session: Session,
    user_id: UUID,
    key: str,
    title: str,
    description: str,
    repository_url: str | None = None,
) -> ProjectRow:
    row = session.scalar(
        select(ProjectRow).where(
            ProjectRow.user_id == user_id,
            ProjectRow.source_key == key,
        )
    )
    if row is None:
        row = ProjectRow(
            user_id=user_id,
            source_key=key,
            title=title,
            description=description,
            repository_url=repository_url,
            created_at=datetime.now(UTC),
        )
        session.add(row)
        session.flush()
    elif repository_url is not None:
        row.title = title
        row.description = description
        row.repository_url = repository_url
    return row


def ingest_project(
    engine: Engine, user_id: UUID, project: ProjectInput
) -> DocumentView:
    """Record a user-described project. A contribution attestation is kept with its evidence."""
    key = _digest(raw_json(project.model_dump(mode="json")))
    identity = _digest(raw_json([project.title, project.description]))
    pages = (project.description,)
    draft = _DocumentDraft(
        DocumentKind.PROJECT,
        project.title,
        _digest(project.description),
        key,
        pages,
        extract_text(
            pages,
            DocumentKind.PROJECT,
            contribution_attested=project.contribution_attested,
        ),
        {
            "extractor": EXTRACTION_VERSION,
            "vocabulary_version": VOCABULARY_VERSION,
            "contribution_attested": project.contribution_attested,
        },
    )
    with Session(engine) as session, session.begin():
        _require_user(session, user_id, write=True)
        row = _save_project(
            session, user_id, f"manual:{identity}", project.title, project.description
        )
        return _store_document(session, user_id, draft, row.id)


def ingest_github(
    engine: Engine, user_id: UUID, github: GitHubClient, repository: RepositoryRef
) -> DocumentView:
    """Inspect one explicitly authorized repository and store traceable findings."""
    with Session(engine) as session:
        _require_user(session, user_id)
    analysis = github.analyze(repository)
    metadata = analysis.model_dump(mode="json", exclude={"findings"})
    metadata["vocabulary_version"] = VOCABULARY_VERSION
    digest = _digest(raw_json(analysis.model_dump(mode="json")))
    draft = _DocumentDraft(
        DocumentKind.GITHUB,
        analysis.full_name,
        digest,
        digest,
        (),
        Extracted((), analysis.findings),
        metadata,
    )
    with Session(engine) as session, session.begin():
        _require_user(session, user_id, write=True)
        row = _save_project(
            session,
            user_id,
            f"github:{analysis.repository_id}",
            analysis.full_name,
            analysis.description or "",
            str(analysis.url),
        )
        return _store_document(session, user_id, draft, row.id)


def review_fact(
    engine: Engine, user_id: UUID, document_id: UUID, review: FactReview
) -> Fact:
    """Keep the source extraction and record the user's effective value and decision."""
    with Session(engine) as session, session.begin():
        _require_user(session, user_id, write=True)
        document = _owned_document(session, user_id, document_id)
        facts = [Fact.model_validate(item) for item in document.facts]
        for index, fact in enumerate(facts):
            if fact.id == review.fact_id:
                reviewed = Fact.model_validate(
                    fact.model_dump()
                    | {
                        "state": ReviewState(review.decision),
                        "corrected_value": review.corrected_value,
                        "reviewed_at": datetime.now(UTC),
                    }
                )
                facts[index] = reviewed
                document.facts = [item.model_dump(mode="json") for item in facts]
                return reviewed
        raise ProfileNotFound("Fact was not found in this document.")


def review_evidence(
    engine: Engine, user_id: UUID, review: EvidenceReview
) -> EvidenceView:
    with Session(engine) as session, session.begin():
        _require_user(session, user_id, write=True)
        row = session.scalar(
            select(EvidenceRow).where(
                EvidenceRow.id == review.evidence_id, EvidenceRow.user_id == user_id
            )
        )
        if row is None:
            raise ProfileNotFound("Evidence was not found for this user.")
        if review.corrected_skill is not None:
            key = skill_key(review.corrected_skill)
            _ensure_user_skill(session, user_id, key)
            row.skill_key = key
        row.state = review.decision
        row.reviewed_at = datetime.now(UTC)
        return _to_evidence(row)


def get_profile(engine: Engine, user_id: UUID) -> ProfileView:
    """Return user-entered details, reviewed facts, and the evidence behind each skill."""
    with engine.connect().execution_options(
        isolation_level="REPEATABLE READ"
    ) as connection:
        with Session(connection) as session:
            _require_user(session, user_id)
            profile = session.get_one(ProfileRow, user_id)
            preferences = session.get_one(PreferencesRow, user_id)
            documents = session.execute(
                select(DocumentRow.id, DocumentRow.facts)
                .where(
                    DocumentRow.user_id == user_id,
                )
                .order_by(DocumentRow.created_at, DocumentRow.id)
            )
            reviewed = tuple(
                ReviewedFact(document_id=document_id, fact=Fact.model_validate(item))
                for document_id, items in documents
                for item in items
                if item["state"] == ReviewState.ACCEPTED
            )
            evidence = session.scalars(
                select(EvidenceRow)
                .where(
                    EvidenceRow.user_id == user_id,
                    EvidenceRow.state != ReviewState.REJECTED,
                )
                .order_by(EvidenceRow.skill_key, EvidenceRow.created_at, EvidenceRow.id)
            )
            by_skill = {}
            for row in evidence:
                by_skill.setdefault(row.skill_key, []).append(_to_evidence(row))
            skills = tuple(
                SkillView(
                    key=key,
                    name=VOCABULARY[key].name,
                    aliases=VOCABULARY[key].aliases,
                    related=VOCABULARY[key].related,
                    evidence=tuple(items),
                )
                for key, items in by_skill.items()
            )
            project_docs = session.execute(
                select(ProjectRow, DocumentRow.id)
                .join(DocumentRow, DocumentRow.project_id == ProjectRow.id)
                .where(ProjectRow.user_id == user_id)
                .order_by(DocumentRow.created_at.desc(), DocumentRow.id.desc())
            )
            projects = {}
            for project, document_id in project_docs:
                projects.setdefault(
                    project.id,
                    ProjectView(
                        id=project.id,
                        title=project.title,
                        description=project.description,
                        repository_url=project.repository_url,
                        document_id=document_id,
                    ),
                )
            return ProfileView(
                user_id=user_id,
                information=ProfileInfo.model_validate(profile.information),
                preferences=CareerPreferences.model_validate(preferences.preferences),
                reviewed_facts=reviewed,
                skills=skills,
                projects=tuple(projects.values()),
            )
