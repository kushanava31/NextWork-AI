"""Normalize topical terms used by lexical retrieval and extractive answers."""

import re

from nextmove_ai.profile.vocabulary import find_skills

_WORD = re.compile(r"[a-z0-9]+")
_COMMON = {
    "what",
    "which",
    "where",
    "how",
    "give",
    "show",
    "tell",
    "do",
    "the",
    "an",
    "a",
    "are",
    "is",
    "can",
    "should",
    "for",
    "to",
    "i",
    "of",
    "in",
    "and",
    "me",
    "these",
    "job",
    "jobs",
    "role",
    "roles",
    "posting",
    "postings",
    "skills",
    "required",
    "requirement",
    "requirements",
    "mentioned",
}


def topical_terms(text: str) -> tuple[str, ...]:
    words = [
        word
        for word in _WORD.findall(text.casefold())
        if len(word) > 1 and word not in _COMMON
    ]
    canonical = [
        term for skill in find_skills(text) for term in skill.replace("-", " ").split()
    ]
    return tuple(dict.fromkeys((*words, *canonical)))
