"""India filters based on listing locations and explicit remote eligibility."""

import re

from .models import IndiaLocation, Location, WorkMode

_REGIONS: dict[IndiaLocation, set[str]] = {
    IndiaLocation.BENGALURU: {"bengaluru", "bangalore"},
    IndiaLocation.HYDERABAD: {"hyderabad", "secunderabad"},
    IndiaLocation.PUNE: {"pune", "pimpri chinchwad", "pimpri-chinchwad"},
    IndiaLocation.MUMBAI: {"mumbai", "bombay", "navi mumbai", "thane"},
    IndiaLocation.DELHI_NCR: {
        "delhi",
        "new delhi",
        "delhi ncr",
        "delhi-ncr",
        "ncr",
        "gurgaon",
        "gurugram",
        "noida",
        "greater noida",
        "faridabad",
        "ghaziabad",
    },
    IndiaLocation.CHENNAI: {"chennai"},
    IndiaLocation.KOLKATA: {"kolkata", "calcutta"},
    IndiaLocation.AHMEDABAD: {"ahmedabad", "gandhinagar"},
    IndiaLocation.OTHER_INDIA: {
        "andhra pradesh",
        "assam",
        "bhubaneswar",
        "bihar",
        "chandigarh",
        "chhattisgarh",
        "coimbatore",
        "dehradun",
        "goa",
        "gujarat",
        "haryana",
        "himachal pradesh",
        "indore",
        "jaipur",
        "jammu",
        "jharkhand",
        "karnataka",
        "kerala",
        "kochi",
        "lucknow",
        "madhya pradesh",
        "maharashtra",
        "mohali",
        "mysore",
        "mysuru",
        "nagpur",
        "nashik",
        "odisha",
        "patna",
        "punjab",
        "rajasthan",
        "rajkot",
        "surat",
        "tamil nadu",
        "telangana",
        "thiruvananthapuram",
        "uttar pradesh",
        "uttarakhand",
        "vadodara",
        "visakhapatnam",
        "vizag",
        "west bengal",
    },
}
_ALIAS_TO_REGION = {
    name: region for region, names in _REGIONS.items() for name in names
}
_FOREIGN_QUALIFIERS = {
    "pakistan",
    "sindh",
    "usa",
    "united states",
    "united kingdom",
    "canada",
    "australia",
    "singapore",
    "malaysia",
    "nepal",
    "bangladesh",
    "sri lanka",
    "united arab emirates",
    "uae",
}
_INDIA_RESTRICTION = re.compile(
    r"\b(?:not (?:available|open|eligible) (?:in|to|for) "
    r"(?:(?:applicants|candidates) (?:(?:based|located) )?(?:in|from) )?india"
    r"|no (?:applicants|candidates) (?:from|in) india"
    r"|(?:india|indian (?:applicants|candidates)) (?:is |are )?(?:excluded|ineligible)"
    r"|(?:candidates?|applicants?) (?:must|need to) (?:be )?(?:live |based )?in "
    r"(?:the )?(?:u\.?s\.?a?|united states|united kingdom|canada|europe|european union)\b"
    r"|\b(?:u\.?s\.?a?|united states|united kingdom|canada|europe|european union) only\b)",
    re.IGNORECASE,
)
_APPLICANT_SCOPE = re.compile(
    r"\b(?:open to|accept(?:s|ing)? applications from|available to) "
    r"(?:applicants|candidates|people) (?:(?:based|located) )?(?:in|from) india\b"
    r"|\b(?:applicants|candidates|you) (?:must|need to) (?:be based|be located|reside|live) in india\b"
    r"|\bindia[- ]based (?:applicants|candidates) (?:are )?(?:eligible|welcome)\b"
    r"|\b(?:work remotely|remote work) (?:anywhere )?(?:from|within) india\b",
    re.IGNORECASE,
)
_REMOTE_LOCATION = re.compile(r"\b(?:fully )?remote\b", re.IGNORECASE)
_INDIA_TOKEN = re.compile(r"\bindia\b", re.IGNORECASE)


def normalize_country(country: str | None) -> str | None:
    if not country or not country.strip():
        return None
    country = country.strip()
    if country.casefold() in {"in", "ind", "india"}:
        return "IN"
    return country.upper() if len(country) == 2 else country


def _regions_for_location(location: Location) -> set[IndiaLocation]:
    country = normalize_country(location.country)
    if country is not None and country != "IN":
        return set()
    regions = set()
    # Commas often join a city and its state or country. Slashes and pipes can
    # separate distinct posting locations with different country qualifiers.
    name = re.sub(r"\bremote\s*[-–—]\s*", "remote, ", location.name.casefold())
    for alternative in re.split(r"[/;|]|\s+(?:and|or)\s+", name):
        parts = {
            part.strip().removesuffix(" only")
            for part in re.split(r"[,()\[\]:]|\s+[-–—]\s+", alternative)
            if part.strip()
        }
        if parts & _FOREIGN_QUALIFIERS and "india" not in parts:
            continue
        matched = {_ALIAS_TO_REGION[part] for part in parts if part in _ALIAS_TO_REGION}
        cities = matched - {IndiaLocation.OTHER_INDIA}
        if cities:
            regions.update(cities)
        elif matched or "india" in parts:
            regions.add(IndiaLocation.OTHER_INDIA)

    if not regions and country == "IN":
        regions.add(IndiaLocation.OTHER_INDIA)
    return regions


def _remote_scope(
    locations: tuple[Location, ...], description: str | None
) -> str | None:
    scopes = [location.name for location in locations]
    scopes.append(" ".join((description or "").split()))
    if any(_INDIA_RESTRICTION.search(scope) for scope in scopes):
        return None
    for location in locations:
        if normalize_country(location.country) == "IN":
            return f"Remote listing with India as its source location: {location.name}"
        if not _regions_for_location(location):
            continue
        if _INDIA_TOKEN.search(location.name) or _REMOTE_LOCATION.search(location.name):
            return f"Remote listing with India in its location scope: {location.name}"

    for line in (description or "").splitlines():
        # Check the sentence prefix too, so "not open to candidates in India"
        # cannot be accepted by a substring match beginning at "open to".
        for match in _APPLICANT_SCOPE.finditer(line):
            prefix = line[: match.start()].rsplit(".", 1)[-1]
            if not re.search(r"\b(?:not|never|cannot|can't)\b", prefix, re.IGNORECASE):
                return line.strip()
    return None


def india_scope(
    locations: tuple[Location, ...],
    work_mode: WorkMode,
    description: str | None,
) -> tuple[tuple[IndiaLocation, ...], str | None]:
    if work_mode == WorkMode.REMOTE:
        evidence = _remote_scope(locations, description)
        return ((IndiaLocation.REMOTE_INDIA,), evidence) if evidence else ((), None)

    regions = {
        region for location in locations for region in _regions_for_location(location)
    }
    return tuple(region for region in IndiaLocation if region in regions), None


def primary_country(locations: tuple[Location, ...]) -> str | None:
    if not locations:
        return None
    first = locations[0]
    if country := normalize_country(first.country):
        return country
    return "IN" if _regions_for_location(first) else None
