"""Operational metadata only. Never pass bodies, headers or exception messages."""

import json
import logging

_LOG = logging.getLogger("uvicorn.error.nextmove")


def emit(level: int, event: str, **fields: str | int) -> None:
    _LOG.log(level, "%s", json.dumps({"event": event, **fields}, separators=(",", ":")))
