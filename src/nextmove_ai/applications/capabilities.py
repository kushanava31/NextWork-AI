"""Declared application capabilities and release boundaries."""

from typing import Literal

from pydantic import BaseModel


class Capability(BaseModel):
    provider: str
    support: Literal[
        "manual_only",
        "draft_assisted",
        "authorized_form_fill",
        "authorized_submission",
        "fixture_only",
    ]
    listing: bool
    inspect_form: bool = False
    fill_form: bool = False
    upload_resume: bool = False
    submit: bool = False
    confirm: bool = False
    authorization: str
    interaction: str


def capabilities() -> tuple[Capability, ...]:
    return (
        *(
            Capability(
                provider=provider,
                support="draft_assisted",
                listing=True,
                authorization="Manual employer application only",
                interaction="Review the draft and complete the employer form yourself.",
            )
            for provider in ("greenhouse", "lever", "ashby")
        ),
        Capability(
            provider="other",
            support="manual_only",
            listing=False,
            authorization="No browser automation grant",
            interaction="Open the official application link.",
        ),
        Capability(
            provider="local-test",
            support="fixture_only",
            listing=True,
            inspect_form=True,
            fill_form=True,
            upload_resume=True,
            submit=True,
            confirm=True,
            authorization="Isolated mock portal only",
            interaction="Approve the exact fixture payload.",
        ),
    )
