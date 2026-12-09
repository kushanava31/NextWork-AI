"""Read only the known mounted secrets and replace this process with the service."""

import os
import sys
from pathlib import Path

from sqlalchemy import URL

for name in ("NEXTMOVE_LLM_API_KEY", "NEXTMOVE_AUTOMATION_KEY", "NEXTMOVE_REDIS_URL"):
    if path := os.getenv(f"{name}_FILE"):
        os.environ[name] = Path(path).read_text().strip()

if path := os.getenv("NEXTMOVE_POSTGRES_PASSWORD_FILE"):
    os.environ["NEXTMOVE_DATABASE_URL"] = URL.create(
        "postgresql+psycopg",
        username=os.environ["NEXTMOVE_DATABASE_USER"],
        password=Path(path).read_text().strip(),
        host=os.environ["NEXTMOVE_DATABASE_HOST"],
        database=os.environ["NEXTMOVE_DATABASE_NAME"],
    ).render_as_string(hide_password=False)

os.execvp(sys.argv[1], sys.argv[1:])
