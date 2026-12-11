"""Skill mentions and their locally scoped requirement evidence."""

import re
from dataclasses import dataclass

from nextmove_ai.profile.vocabulary import find_skills

_REQUIRED = re.compile(
    r"^(?:requirements?|required|mandatory|(?:required|essential|must[- ]have|mandatory) skills|"
    r"(?:basic |minimum |mandatory |required )?qualifications?|eligibility(?: requirements)?|"
    r"what (?:we(?:'re|’re| are) looking for|you(?:'ll|’ll) need))(?=\s*:|\s*$)",
    re.I,
)
_PREFERRED = re.compile(
    r"^(?:preferred(?: (?:skills|qualifications|experience))?|nice[- ]to[- ]haves?|"
    r"(?:bonus|desirable)(?: (?:points|skills|qualifications|experience))?|good to have)"
    r"(?:\s*\(not required\))?(?=\s*:|\s*$)",
    re.I,
)
_INCIDENTAL = re.compile(
    r"^(?:responsibilities|benefits|about|what you(?:'ll|’ll) do|"
    r"why (?:join|work)|how to apply|the role|scope)\b",
    re.I,
)
_OPTIONAL = re.compile(
    r"\b(?:preferred|nice[- ]to[- ]have|ideally|bonus|desirable|good to have|a plus)\b",
    re.I,
)
_EXPLICIT = re.compile(
    r"\b(?:must (?:have|know|use)|(?:is|are) required|mandatory|required experience with)\b",
    re.I,
)
_NEGATED = re.compile(
    r"\b(?:not (?:required|needed|necessary)|without|no (?:prior )?experience (?:in|with))\b",
    re.I,
)
_CLAUSE = re.compile(r";|(?<=[.!?])\s+|,\s+(?=(?:but|while)\b)", re.I)


@dataclass(frozen=True)
class SkillMention:
    skill: str
    excerpt: str
    signal: str


def skill_mentions(
    description: str, explicit: tuple[str, ...] = ()
) -> tuple[SkillMention, ...]:
    mentions = []
    for lines, section in (
        (description.splitlines(), "incidental"),
        (explicit, "required"),
    ):
        for raw in lines:
            line = raw.strip(" \t#*•-")
            if heading := _PREFERRED.match(line):
                section, line = "preferred", line[heading.end() :].lstrip(": ")
            elif heading := _REQUIRED.match(line):
                section, line = "required", line[heading.end() :].lstrip(": ")
            elif _INCIDENTAL.match(line) or line.endswith(":"):
                section = "incidental"
            for clause in _CLAUSE.split(line):
                signal = section
                if _OPTIONAL.search(clause):
                    signal = "preferred"
                elif _NEGATED.search(clause):
                    signal = "incidental"
                elif _EXPLICIT.search(clause):
                    signal = "required"
                mentions.extend(
                    SkillMention(key, clause, signal) for key in find_skills(clause)
                )
    return tuple(dict.fromkeys(mentions))
