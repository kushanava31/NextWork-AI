"""Strict byte framing over a private Unix-domain socket."""

import json
import os
import socket
from struct import Struct

from .pdf import (
    MAX_PDF_BYTES,
    MAX_PDF_PAGES,
    MAX_TEXT_CHARACTERS,
    DocumentError,
    parse_pdf,
)

LENGTH = Struct("!I")
MAX_RESPONSE = 2 * 1024 * 1024


class PdfWorkerUnavailable(RuntimeError):
    """The required isolation service could not provide a validated result."""


def read_exact(stream: socket.socket, size: int) -> bytes:
    output = bytearray()
    while len(output) < size:
        block = stream.recv(min(size - len(output), 65536))
        if not block:
            raise EOFError("Incomplete PDF worker frame.")
        output.extend(block)
    return bytes(output)


def receive(stream: socket.socket, maximum: int) -> bytes:
    size = LENGTH.unpack(read_exact(stream, LENGTH.size))[0]
    if size > maximum:
        raise ValueError("PDF worker frame is too large.")
    return read_exact(stream, size)


def send(stream: socket.socket, data: bytes) -> None:
    stream.sendall(LENGTH.pack(len(data)))
    stream.sendall(data)


def _request(path: str, data: bytes, timeout: float) -> dict:
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(timeout)
            client.connect(path)
            send(client, data)
            result = json.loads(receive(client, MAX_RESPONSE))
            if not isinstance(result, dict):
                raise ValueError("Invalid PDF worker envelope.")
            return result
    except (OSError, ValueError, EOFError) as exc:
        raise PdfWorkerUnavailable("The isolated PDF worker is unavailable.") from exc


def worker_required() -> bool:
    return os.getenv("NEXTMOVE_PDF_REQUIRE_ISOLATION", "").lower() == "true"


def probe_worker() -> None:
    path = os.getenv("NEXTMOVE_PDF_SOCKET")
    if worker_required() or path:
        if not path or _request(path, b"", 1.5) != {"ready": True}:
            raise PdfWorkerUnavailable("The isolated PDF worker is unavailable.")


def extract_pdf(data: bytes) -> tuple[str, ...]:
    if not data.startswith(b"%PDF-") or len(data) > MAX_PDF_BYTES:
        raise DocumentError(
            "Provide a PDF with a valid signature and a size of at most 8 MiB."
        )
    path = os.getenv("NEXTMOVE_PDF_SOCKET")
    if not path:
        if worker_required():
            raise PdfWorkerUnavailable("The isolated PDF worker is required.")
        return parse_pdf(data)
    result = _request(path, data, 10)
    if result == {"error": "invalid_document"}:
        raise DocumentError(
            "The PDF could not be processed within the supported format or resource limits."
        )
    pages = result.get("pages")
    if (
        set(result) != {"pages"}
        or not isinstance(pages, list)
        or not 1 <= len(pages) <= MAX_PDF_PAGES
        or not all(isinstance(page, str) and "\x00" not in page for page in pages)
        or sum(map(len, pages)) > MAX_TEXT_CHARACTERS
        or not any(page.strip() for page in pages)
    ):
        raise PdfWorkerUnavailable(
            "The isolated PDF worker returned an invalid result."
        )
    return tuple(pages)
