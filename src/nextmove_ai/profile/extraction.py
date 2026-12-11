"""Bounded PDF text extraction and deterministic fact and skill extraction."""

import re
from dataclasses import dataclass
from uuid import uuid4

from .models import (
    DocumentKind,
    EvidenceKind,
    Fact,
    FactField,
    Provenance,
    SkillFinding,
    validate_contact,
)
from .pdf import MAX_PDF_BYTES as MAX_PDF_BYTES
from .pdf import MAX_TEXT_CHARACTERS as MAX_TEXT_CHARACTERS
from .pdf import DocumentError as DocumentError
from .pdf_transport import extract_pdf as extract_pdf
from .vocabulary import find_skills

EXTRACTION_VERSION = "rules-v2"


@dataclass(frozen=True)
class Extracted:
    facts: tuple[Fact, ...]
    findings: tuple[SkillFinding, ...]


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
                if re.match(
                    r"\s*(?:no (?:prior )?experience (?:in|with)|never (?:used|worked with)|"
                    r"(?:did|have) not (?:use|used|work with))\b",
                    clause,
                    re.I,
                ):
                    continue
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
