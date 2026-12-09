"""Available background workflows and scheduling periods."""

GLOBAL = {"discover": 6 * 3600, "freshness": 4 * 3600}
PERSONAL = {
    "gmail": 900,
    "calendar": 900,
    "recommendations": 3600,
    "reminders": 3600,
    "briefing": 86400,
}
