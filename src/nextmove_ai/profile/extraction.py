"""Bounded PDF text extraction and deterministic fact and skill extraction."""

import re
from dataclasses import dataclass
from io import BytesIO
from uuid import uuid4

import pypdf
from pypdf.errors import PyPdfError

from .models import (
    DocumentKind,
    EvidenceKind,
    Fact,
    FactField,
    Provenance,
    SkillFinding,
    validate_contact,
)
from .vocabulary import find_skills

EXTRACTION_VERSION = "rules-v1"
MAX_PDF_BYTES = 8 * 1024 * 1024
MAX_PDF_PAGES = 40
_MAX_STREAM_BYTES = 4 * 1024 * 1024
MAX_TEXT_CHARACTERS = 250_000


class DocumentError(ValueError):
    """The supplied document cannot be used for text extraction."""


@dataclass(frozen=True)
class Extracted:
    facts: tuple[Fact, ...]
    findings: tuple[SkillFinding, ...]


def extract_pdf(data: bytes) -> tuple[str, ...]:
    if not data.startswith(b"%PDF-") or len(data) > MAX_PDF_BYTES:
        raise DocumentError(
            "Provide a PDF with a valid signature and a size of at most 8 MiB."
        )
    try:
        with pypdf.apply_configuration(
            maximum_declared_stream_length=MAX_PDF_BYTES,
            zlib_maximum_output_length=_MAX_STREAM_BYTES,
            lzw_maximum_output_length=_MAX_STREAM_BYTES,
            run_length_maximum_output_length=_MAX_STREAM_BYTES,
            array_based_stream_maximum_output_length=_MAX_STREAM_BYTES,
            page_tree_maximum_entries=MAX_PDF_PAGES * 2,
            xform_maximum_invocations_per_extraction=500,
            jbig2dec_binary=None,
            disable_legacy_handling=True,
        ):
            reader = pypdf.PdfReader(
                BytesIO(data),
                strict=True,
                xref_stream_maximum_entries=50_000,
                xref_rebuild_maximum_entries=50_000,
            )
            if reader.is_encrypted:
                raise DocumentError("Encrypted PDFs require an unlocked copy.")
            if not 1 <= len(reader.pages) <= MAX_PDF_PAGES:
                raise DocumentError("PDFs must have between 1 and 40 pages.")
            pages = []
            total = 0
            for page in reader.pages:
                text = (page.extract_text() or "").replace("\x00", " ")
                text = text.encode("utf-8", errors="replace").decode("utf-8").strip()
                total += len(text)
                if total > MAX_TEXT_CHARACTERS:
                    raise DocumentError("The PDF exceeds the extracted text limit.")
                pages.append(text)
    except DocumentError:
        raise
    except (
        PyPdfError,
        ValueError,
        RecursionError,
        KeyError,
        TypeError,
        NotImplementedError,
        IndexError,
    ) as exc:
        raise DocumentError(
            "The PDF is malformed or uses unsupported PDF features."
        ) from exc

    if not any(page.strip() for page in pages):
        raise DocumentError(
            "The PDF has no extractable text. Provide a text-based copy or run OCR first."
        )
    return tuple(pages)


_LABELS = {
    "name": FactField.NAME,
    "full name": FactField.NAME,
    "email": FactField.EMAIL,
    "e-mail": FactField.EMAIL,
    "phone": FactField.PHONE,
    "mobile": FactField.PHONE,
    "location": FactField.LOCATION,
    "education": FactField.EDUCATION,
    "experience": FactField.EXPERIENCE,
    "certification": FactField.CERTIFICATION,
    "title": FactField.TITLE,
}
_SECTIONS = {
    "education": FactField.EDUCATION,
    "academic background": FactField.EDUCATION,
    "experience": FactField.EXPERIENCE,
    "work experience": FactField.EXPERIENCE,
    "certifications": FactField.CERTIFICATION,
}
_SKILL_SECTIONS = {
    "skills",
    "technical skills",
    "technologies",
    "technical proficiencies",
}
_OTHER_SECTIONS = {
    "summary",
    "profile",
    "objective",
    "projects",
    "publications",
    "research",
    "interests",
    "achievements",
    "awards",
    "links",
    "contact",
    "languages",
    "activities",
}
_ACTION = re.compile(
    r"^(?:(?:i|we)\s+)?(?:built|implemented|developed|designed|used|trained|evaluated|"
    r"benchmarked|analyzed|analysed|deployed|wrote|tested|configured|queried|maintained)\b",
    re.IGNORECASE,
)
_NON_EVIDENCE = re.compile(
    r"\b(?:not|never|without|plan(?:ned)? to|intend to|hope to|learning|would|could|seeking)\b",
    re.IGNORECASE,
)


def _fact(
    kind: DocumentKind, text: str, heading: str | None, provenance: Provenance
) -> Fact | None:
    label, separator, value = text.partition(":")
    field = _LABELS.get(label.strip().casefold()) if separator else None
    if kind == DocumentKind.RESEARCH and field != FactField.TITLE:
        return None
    if field is None:
        field = _SECTIONS.get(heading or "")
        value = text
    value = value.strip()
    if field is None or not value or len(value) > 300:
        return None
    try:
        validate_contact(field, value)
    except ValueError:
        return None
    return Fact(id=uuid4(), field=field, original_value=value, provenance=provenance)


def _evidence_kind(
    kind: DocumentKind, text: str, section: str | None, contribution_attested: bool
) -> EvidenceKind:
    affirmative_action = _ACTION.search(text) and not _NON_EVIDENCE.search(text)
    if kind == DocumentKind.RESUME and not _NON_EVIDENCE.search(text):
        if (
            affirmative_action
            or section in _SKILL_SECTIONS
            or text.partition(":")[0].casefold() in _SKILL_SECTIONS
        ):
            return EvidenceKind.SELF_REPORTED
    if contribution_attested and affirmative_action:
        if kind == DocumentKind.PROJECT:
            return EvidenceKind.PROJECT
        if kind == DocumentKind.RESEARCH:
            return EvidenceKind.RESEARCH
    return EvidenceKind.UNAVAILABLE


def extract_text(
    pages: tuple[str, ...],
    kind: DocumentKind,
    *,
    contribution_attested: bool = False,
    paginated: bool = True,
) -> Extracted:
    facts = []
    findings = {}
    for page, text in enumerate(pages, 1):
        section = None
        for line, raw in enumerate(text.splitlines(), 1):
            statement = raw.strip(" \t•-*")
            header = statement.rstrip(":").casefold()
            if (
                header in _SECTIONS
                or header in _SKILL_SECTIONS
                or header in _OTHER_SECTIONS
            ):
                section = header
                continue
            if not statement:
                continue
            provenance = Provenance(
                origin=kind,
                method=EXTRACTION_VERSION,
                quote=statement[:1000],
                page=page if paginated and kind != DocumentKind.PROJECT else None,
                line=line,
            )
            if kind != DocumentKind.PROJECT and len(facts) < 100:
                if fact := _fact(kind, statement, section, provenance):
                    facts.append(fact)

            for clause in re.split(r"(?<=[.!?])\s+|;\s*", statement):
                keys = find_skills(clause)
                if not keys:
                    continue
                evidence_kind = _evidence_kind(
                    kind, clause, section, contribution_attested
                )
                citation = provenance.model_copy(update={"quote": clause[:1000]})
                for key in keys:
                    findings.setdefault(
                        (key, evidence_kind),
                        SkillFinding(
                            skill=key, kind=evidence_kind, provenance=citation
                        ),
                    )
    return Extracted(tuple(facts), tuple(findings.values()))
