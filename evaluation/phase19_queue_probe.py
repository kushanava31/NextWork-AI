"""Run a synthetic duplicate workflow through the isolated stage broker."""

import json
from datetime import UTC, datetime
from time import monotonic, sleep

from sqlalchemy.orm import Session

from nextmove_ai.automation.celery_app import perform
from nextmove_ai.automation.queue import set_enabled
from nextmove_ai.automation.schema import WorkflowRun
from nextmove_ai.profile.service import create_user
from nextmove_ai.storage.database import open_database

engine = open_database()
owner = create_user(engine)
set_enabled(engine, owner, "reminders", True)
slot = str(int(datetime.now(UTC).timestamp()))
key = ("reminders", str(owner), slot)
start = monotonic()
perform.delay(*key)
perform.delay(*key)
for _ in range(60):
    with Session(engine) as session:
        run = session.get(WorkflowRun, key)
        if run is not None and run.status == "succeeded":
            assert run.attempts == 1
            print(
                json.dumps(
                    {
                        "status": run.status,
                        "attempts": run.attempts,
                        "enqueue_to_observed_completion_ms": round(
                            (monotonic() - start) * 1000
                        ),
                    }
                )
            )
            break
    sleep(0.25)
else:
    raise SystemExit("Workflow did not finish within 15 seconds.")
set_enabled(engine, owner, "reminders", False)
