"""Networkless PDF worker. A bounded child process parses each document."""

import json
import os
import resource
import signal
import socket
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from .pdf import MAX_PDF_BYTES, DocumentError, parse_pdf
from .pdf_transport import MAX_RESPONSE, receive, send


def parse_once() -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (3, 4))
    resource.setrlimit(resource.RLIMIT_AS, (192 * 1024**2,) * 2)
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_RESPONSE, MAX_RESPONSE))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        response = {"pages": parse_pdf(sys.stdin.buffer.read(MAX_PDF_BYTES + 1))}
    except (DocumentError, MemoryError):
        response = {"error": "invalid_document"}
    sys.stdout.write(json.dumps(response, ensure_ascii=True, separators=(",", ":")))


def handle(connection: socket.socket) -> None:
    connection.settimeout(2)
    request = receive(connection, MAX_PDF_BYTES)
    if not request:
        send(connection, b'{"ready":true}')
        return
    try:
        with tempfile.TemporaryFile(dir="/tmp") as output:
            process = subprocess.run(
                [sys.executable, "-m", "nextmove_ai.profile.pdf_worker", "--child"],
                input=request,
                stdout=output,
                stderr=subprocess.DEVNULL,
                timeout=6,
                cwd="/app" if Path("/app").is_dir() else Path.cwd(),
                env={
                    "PYTHONDONTWRITEBYTECODE": "1",
                    "PYTHONIOENCODING": "utf-8",
                    "PYTHONPATH": "/opt/pdf:/app",
                },
                check=False,
            )
            output.seek(0)
            response = output.read(MAX_RESPONSE + 1)
            if process.returncode == 0 and 0 < len(response) <= MAX_RESPONSE:
                send(connection, response)
                return
    except subprocess.TimeoutExpired:
        pass
    send(connection, b'{"error":"invalid_document"}')


def serve(path: Path) -> None:
    try:
        if stat.S_ISSOCK(path.lstat().st_mode):
            path.unlink()
    except FileNotFoundError:
        pass
    os.umask(0o117)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(path))
        path.chmod(0o660)
        listener.listen(4)
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        try:
            while True:
                connection, _ = listener.accept()
                with connection:
                    try:
                        handle(connection)
                    except (OSError, ValueError, EOFError):
                        continue
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        parse_once()
    else:
        serve(Path(os.environ["NEXTMOVE_PDF_SOCKET"]))
