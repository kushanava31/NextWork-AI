"""Applicant-owned previews, approvals and manual outcome reporting."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, UploadFile

from nextmove_ai.applications import service
from nextmove_ai.applications.capabilities import Capability, capabilities
from nextmove_ai.applications.models import (
    Application,
    Digest,
    HistoryEntry,
    Record,
    ResumeUpload,
)
from nextmove_ai.profile.service import original_resume

from .common import APIError, Database, Page, Pagination, Principal, page
from .profile import pdf_bytes

router = APIRouter()


class Reviewed(Record):
    reviewed_digest: Digest


@router.get("/applications", tags=["Applications"])
def history(
    engine: Database, account: Principal, paging: Pagination
) -> Page[HistoryEntry]:
    return page(
        service.get_application_history(
            engine, account.user_id, limit=paging.limit + 1, offset=paging.offset
        ),
        paging,
    )


@router.post("/applications", tags=["Applications"])
def prepare(
    engine: Database,
    account: Principal,
    opportunity_id: Annotated[UUID, Form()],
    resume_id: Annotated[UUID | None, Form()] = None,
    resume: Annotated[UploadFile | None, File()] = None,
) -> Application:
    if resume is not None and resume_id is None:
        raise APIError(
            422, "resume_pair_required", "Choose the résumé version for this PDF."
        )
    upload = None
    if resume_id is not None:
        content = (
            pdf_bytes(resume)
            if resume is not None
            else original_resume(engine, account.user_id, resume_id)
        )
        upload = ResumeUpload(document_id=resume_id, content=content)
    return service.prepare_application(
        engine, account.user_id, opportunity_id, resume=upload
    )


def _visible(engine, user_id, application_id):
    result = service.get_application(engine, user_id, application_id)
    if result.preview.target.mode != "manual":
        raise APIError(404, "not_found", "The requested resource is unavailable.")
    return result


@router.get("/applications/{application_id}", tags=["Applications"])
def application(
    application_id: UUID, engine: Database, account: Principal
) -> Application:
    return _visible(engine, account.user_id, application_id)


@router.post("/applications/{application_id}/manual-submission", tags=["Applications"])
def report(
    application_id: UUID, body: Reviewed, engine: Database, account: Principal
) -> Application:
    return service.record_manual_submission(
        engine, account.user_id, application_id, reviewed_digest=body.reviewed_digest
    )


@router.get("/approval-requests/{application_id}", tags=["Approval requests"])
def approval_request(
    application_id: UUID, engine: Database, account: Principal
) -> Application:
    return _visible(engine, account.user_id, application_id)


@router.post("/approval-requests/{application_id}/approve", tags=["Approval requests"])
def approve(
    application_id: UUID, body: Reviewed, engine: Database, account: Principal
) -> Application:
    _visible(engine, account.user_id, application_id)
    return service.approve_application(
        engine, account.user_id, application_id, reviewed_digest=body.reviewed_digest
    )


@router.get("/application-capabilities", tags=["Applications"])
def available_capabilities(_account: Principal) -> tuple[Capability, ...]:
    return capabilities()
