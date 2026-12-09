"""Conservative, deterministic keys for company and posting identity."""

import hashlib
import json
import re
import unicodedata
from urllib.parse import unquote_plus, urlsplit

from nextmove_ai.discovery.models import Board, EmploymentType, Opportunity, WorkMode


def normalized_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def company_identity(board: Board) -> str:
    if board.company_key:
        return f"key:{board.company_key.casefold()}"
    return f"name:{normalized_text(board.company)}"


def raw_json(value: object) -> str:
    """Keep the original JSON fields and values in a reversible text representation."""
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def application_url_key(url: str) -> str:
    parts = urlsplit(url)
    query = []
    for parameter in parts.query.split("&") if parts.query else ():
        name = unquote_plus(parameter.partition("=")[0]).casefold()
        if name != "gh_src" and not name.startswith("utm_"):
            query.append(parameter)
    return _digest(parts._replace(query="&".join(query)).geturl())


def _location_key(value: str) -> str:
    return re.sub(r"\bbangalore\b", "bengaluru", normalized_text(value))


def cross_source_key(posting: Opportunity) -> str | None:
    """Require exact content and concrete compatible location and employment evidence."""
    description = normalized_text(posting.description or "")
    if (
        len(description) < 120
        or len(description.split()) < 18
        or not posting.locations
        or not posting.country
        or posting.employment_type == EmploymentType.UNKNOWN
        or (posting.work_mode == WorkMode.REMOTE and not posting.remote_india_evidence)
    ):
        return None
    places = sorted(
        (_location_key(location.name), location.country or posting.country)
        for location in posting.locations
    )
    return _digest(
        raw_json(
            [
                normalized_text(posting.title),
                places,
                posting.country,
                posting.employment_type,
                posting.work_mode,
                description,
            ]
        )
    )
