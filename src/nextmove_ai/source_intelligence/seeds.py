"""Read reviewed directory exports and prioritize India engineering employers."""

import csv
from io import StringIO
from pathlib import Path

from pydantic import TypeAdapter

from nextmove_ai.discovery.geography import india_scope
from nextmove_ai.discovery.models import IndiaLocation, Location, WorkMode
from nextmove_ai.storage.identity import normalized_text

from .models import EmployerSeed

_DISCIPLINES = {
    "ai",
    "artificial intelligence",
    "ml",
    "machine learning",
    "software engineering",
    "data science",
    "data engineering",
    "cybersecurity",
    "cloud computing",
    "devops",
    "product management",
    "ui/ux",
    "research",
    "research and development",
}
_ORIGIN_FIELDS = ("locations", "disciplines", "career_urls", "categories")


def read_seeds(path: Path) -> list[EmployerSeed]:
    if path.stat().st_size > 1_000_000:
        raise ValueError("Employer seed file exceeds the 1 MB limit.")
    contents = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".csv":
        reader = csv.DictReader(StringIO(contents), strict=True)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(
            reader.fieldnames
        ):
            raise ValueError("Seed CSV requires unique headers.")
        rows = []
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("Seed CSV row does not match the header.")
            values = {key: value.strip() for key, value in row.items() if value.strip()}
            for key in _ORIGIN_FIELDS:
                if key in values:
                    values[key] = [
                        value.strip()
                        for value in values[key].split("|")
                        if value.strip()
                    ]
            rows.append(values)
        seeds = TypeAdapter(list[EmployerSeed]).validate_python(rows)
    else:
        seeds = TypeAdapter(list[EmployerSeed]).validate_json(contents)
    if not 1 <= len(seeds) <= 250:
        raise ValueError("Provide between 1 and 250 reviewed employer seeds.")
    if len({seed.key.casefold() for seed in seeds}) != len(seeds):
        raise ValueError("Employer keys must be unique in a seed directory.")
    return sorted(seeds, key=priority)


def priority(seed: EmployerSeed) -> tuple[int, int, str]:
    regions, _ = india_scope(
        tuple(
            Location(name=location) for location in seed.locations if location.strip()
        ),
        WorkMode.UNKNOWN,
        None,
    )
    known_metros = set(regions) - {IndiaLocation.OTHER_INDIA}
    locations = {normalized_text(location) for location in seed.locations}
    remote_india = bool(
        locations & {"remote india", "india remote", "remote - india", "remote, india"}
    )
    disciplines = {
        normalized_text(discipline) for discipline in seed.disciplines
    } & _DISCIPLINES
    # Match explicit Indian location first, then the number of relevant specialties.
    geographic_rank = 2 if known_metros or remote_india else int(bool(regions))
    return -geographic_rank, -len(disciplines), seed.key.casefold()
