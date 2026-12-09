"""Deterministic mappings for supported fixture form structures."""

import re
from dataclasses import dataclass

from nextmove_ai.discovery.models import Provider
from nextmove_ai.profile.models import EvidenceKind, ProfileView, ReviewState
from nextmove_ai.profile.vocabulary import VOCABULARY, find_skills

from .models import (
    Answer,
    ApplicantAnswers,
    ContactField,
    Control,
    DocumentRef,
    Form,
    Preview,
    Target,
)


@dataclass(frozen=True)
class Adapter:
    selector: str
    fields: dict[str, str]


ADAPTERS = {
    Provider.GREENHOUSE: Adapter(
        "form#application_form",
        {
            "first_name": "first_name",
            "last_name": "last_name",
            "email": "email",
            "phone": "phone",
            "resume": "resume",
            "motivation": "motivation",
        },
    ),
    Provider.LEVER: Adapter(
        "form#application-form",
        {
            "name": "name",
            "email": "email",
            "phone": "phone",
            "resume": "resume",
            "comments": "motivation",
        },
    ),
    Provider.ASHBY: Adapter(
        "form[data-ashby-application-form]",
        {
            "_systemfield_name": "name",
            "_systemfield_email": "email",
            "_systemfield_phone": "phone",
            "_systemfield_resume": "resume",
            "motivation": "motivation",
        },
    ),
}
_TEXT_TYPES = {"text", "email", "tel", "textarea"}
_PROFILE_CONTROL_TYPES = {
    "first_name": {"text"},
    "last_name": {"text"},
    "name": {"text"},
    "email": {"email", "text"},
    "phone": {"tel", "text"},
    "motivation": {"textarea", "text"},
}
_CONTACT_WORDS = re.compile(
    r"(?:(?:preferred|primary|personal|your|applicant) )?"
    r"(?:contact(?: details| information| address| number)?|e-?mail(?: address)?|"
    r"(?:mobile|phone|telephone)(?: number)?|how can we reach you\?)",
    re.IGNORECASE,
)


def contact_candidates(
    provider: Provider, control: Control
) -> tuple[ContactField, ...]:
    """Confine reviewable ambiguity to applicant contact fields."""
    if (
        control.name in ADAPTERS[provider].fields
        or control.initial_value
        or not _CONTACT_WORDS.fullmatch(" ".join(control.label.split()))
    ):
        return ()
    if control.kind == "email":
        return ("email",)
    if control.kind == "tel":
        return ("phone",)
    if control.kind == "text":
        return ("email", "phone")
    return ()


def draft_answer(
    target: Target, description: str | None, profile: ProfileView
) -> str | None:
    """Suggest a role-specific answer only when accepted project evidence supports it."""
    mentioned = set(find_skills(f"{target.job_title}\n{description or ''}"))
    matches = [
        VOCABULARY[skill.key].name
        for skill in profile.skills
        if skill.key in mentioned
        and any(
            item.state == ReviewState.ACCEPTED
            and item.kind == EvidenceKind.PROJECT
            and item.project_id is not None
            for item in skill.evidence
        )
    ][:4]
    if not matches:
        return None
    return (
        f"I am applying for the {target.job_title} role at {target.employer}. "
        f"My project work includes {', '.join(matches)}."
    )


def build_preview(
    target: Target,
    form: Form,
    profile: ProfileView,
    resume: DocumentRef | None,
    authored: ApplicantAnswers,
    suggested: str | None,
) -> Preview:
    profile_info = profile.information
    names = (profile_info.name or "").split()
    values = {
        "first_name": (
            authored.first_name or (names[0] if len(names) == 2 else None),
            "applicant" if authored.first_name else "profile",
        ),
        "last_name": (
            authored.last_name or (names[-1] if len(names) == 2 else None),
            "applicant" if authored.last_name else "profile",
        ),
        "name": (profile_info.name, "profile"),
        "email": (profile_info.email, "profile"),
        "phone": (profile_info.phone, "profile"),
        "motivation": (
            authored.motivation or suggested,
            "applicant" if authored.motivation else "draft",
        ),
    }
    fields = ADAPTERS[target.provider].fields
    answers = []
    issues = []
    upload = None
    for control in form.controls:
        key = fields.get(control.name)
        reviewed = authored.reviewed_contact_fields.get(control.name)
        if reviewed and reviewed in contact_candidates(target.provider, control):
            key = reviewed
        if control.kind == "hidden":
            answers.append(
                Answer(
                    field=control.name,
                    label=control.label,
                    value=control.initial_value,
                    origin="form",
                )
            )
        elif key == "resume" and control.kind == "file":
            if resume:
                upload = control.name
            elif control.required:
                issues.append("Choose the original PDF for an owned, ingested resume.")
        elif key in values and control.kind in _PROFILE_CONTROL_TYPES[key]:
            value, origin = values[key]
            if value or not control.required:
                answers.append(
                    Answer(
                        field=control.name,
                        label=control.label,
                        value=value or "",
                        origin=origin,
                    )
                )
            else:
                issues.append(
                    f"Provide {control.label or control.name} before approval."
                )
        elif key in values:
            issues.append(
                f"Review the incompatible field {control.label or control.name} manually."
            )
        elif (
            control.kind in _TEXT_TYPES
            and not control.required
            and not control.initial_value
        ):
            # Native forms send enabled empty text fields. Make the blank explicit.
            answers.append(
                Answer(field=control.name, label=control.label, value="", origin="form")
            )
        else:
            issues.append(
                f"Review the unsupported field {control.label or control.name} manually."
            )
    if resume is not None and upload is None:
        issues.append("The selected resume cannot be attached to this form.")
    return Preview(
        target=target,
        form=form,
        resume=resume,
        answers=tuple(answers),
        upload_field=upload,
        suggested_answer=suggested,
        issues=tuple(issues),
    )
