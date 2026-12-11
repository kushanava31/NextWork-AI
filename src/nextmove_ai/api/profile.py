"""Profile and document endpoints."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, Response, UploadFile

from nextmove_ai.profile import service
from nextmove_ai.profile.extraction import MAX_PDF_BYTES
from nextmove_ai.profile.models import (
    CareerPreferences,
    DocumentKind,
    DocumentSummary,
    DocumentView,
    EvidenceReview,
    EvidenceView,
    Fact,
    FactReview,
    ProfileInfo,
    ProfileView,
    ProjectInput,
)

from .common import APIError, Database, Page, Pagination, Principal, daily_quota, page

router = APIRouter()


def pdf_bytes(upload: UploadFile) -> bytes:
    data = upload.file.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        raise APIError(413, "document_too_large", "PDF uploads are limited to 8 MiB.")
    return data


@router.get("/profile", tags=["Profile"])
def profile(engine: Database, account: Principal) -> ProfileView:
    return service.get_profile(engine, account.user_id)


@router.put("/profile", status_code=204, tags=["Profile"])
def update_profile(body: ProfileInfo, engine: Database, account: Principal) -> Response:
    service.set_profile(engine, account.user_id, body)
    return Response(status_code=204)


@router.put("/profile/preferences", status_code=204, tags=["Profile"])
def preferences(
    body: CareerPreferences, engine: Database, account: Principal
) -> Response:
    service.set_career_preferences(engine, account.user_id, body)
    return Response(status_code=204)


@router.post("/profile/projects", status_code=201, tags=["Profile"])
def project(body: ProjectInput, engine: Database, account: Principal) -> DocumentView:
    return service.ingest_project(engine, account.user_id, body)


@router.patch("/profile/evidence", tags=["Profile"])
def evidence(
    body: EvidenceReview, engine: Database, account: Principal
) -> EvidenceView:
    return service.review_evidence(engine, account.user_id, body)


@router.get("/documents", tags=["Documents"])
def documents(
    engine: Database, account: Principal, paging: Pagination
) -> Page[DocumentSummary]:
    rows = service.list_documents(
        engine, account.user_id, limit=paging.limit + 1, offset=paging.offset
    )
    return page(rows, paging)


@router.post("/documents", status_code=201, tags=["Documents"])
def upload_document(
    engine: Database,
    account: Principal,
    file: Annotated[UploadFile, File()],
    kind: Annotated[Literal["resume", "research"], Form()] = "resume",
    contribution_attested: Annotated[bool, Form()] = False,
) -> DocumentView:
    daily_quota(engine, account.user_id, "uploads")
    return service.ingest_pdf(
        engine,
        account.user_id,
        file.filename or "",
        pdf_bytes(file),
        kind=DocumentKind(kind),
        contribution_attested=contribution_attested,
        preserve_original=kind == "resume",
    )


@router.get("/documents/{document_id}", tags=["Documents"])
def document(document_id: UUID, engine: Database, account: Principal) -> DocumentView:
    return service.get_document(engine, account.user_id, document_id)


@router.patch("/documents/{document_id}/facts", tags=["Documents"])
def fact(
    document_id: UUID, body: FactReview, engine: Database, account: Principal
) -> Fact:
    return service.review_fact(engine, account.user_id, document_id, body)


@router.get(
    "/documents/{document_id}/original", tags=["Documents"], response_class=Response
)
def original(document_id: UUID, engine: Database, account: Principal) -> Response:
    return Response(
        service.original_resume(engine, account.user_id, document_id),
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="original-resume.pdf"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
