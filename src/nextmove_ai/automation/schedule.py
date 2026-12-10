"""Available background workflows and scheduling periods."""

GLOBAL = {"discover": 900, "freshness": 4 * 3600}
SOURCE_MAINTENANCE = {
    "source_discovery": 24 * 3600,
    "source_validation": 6 * 3600,
    "source_coverage": 24 * 3600,
    "source_retention": 3600,
}
PERSONAL = {
    "gmail": 900,
    "calendar": 900,
    "recommendations": 3600,
    "reminders": 3600,
    "briefing": 86400,
}
