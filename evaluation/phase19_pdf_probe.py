"""Verify staging upload limits and fail-closed behavior with synthetic PDFs."""

import os
import sys
from io import BytesIO
from pathlib import Path

import httpx
from pypdf import PdfWriter

origin = os.environ["NEXTMOVE_SITE_URL"]
if origin != "http://127.0.0.1:3130":
    raise SystemExit("Run against the isolated loopback stage.")
pdf = Path(sys.argv[1]).read_bytes()
with httpx.Client(base_url=origin, headers={"Origin": origin}, timeout=12) as client:
    client.post(
        "/api/session", json={"token": os.environ["NEXTMOVE_PHASE19_LOAD_TOKEN"]}
    ).raise_for_status()

    def upload(data: bytes) -> int:
        return client.post(
            "/api/backend/documents",
            files={"file": ("synthetic.pdf", data, "application/pdf")},
        ).status_code

    if "unavailable" in sys.argv:
        assert upload(pdf) == 503
        print("Offline worker results in HTTP 503.")
    elif "restart" in sys.argv:
        assert upload(pdf) == 201
        print("After restart an isolated upload returns HTTP 201.")
    else:
        assert upload(pdf) == 201
        for label, data, status in (
            ("malformed", b"%PDF-1.7\ninvalid", 422),
            ("wrong type", b"not a PDF", 422),
            ("oversized", b"%PDF-1.7\n" + bytes(8 * 1024**2 + 65536), 413),
        ):
            assert upload(data) == status, label
            print(f"{label}: {status}")

        for pages, encrypted in ((1, False), (1, True), (41, False)):
            writer = PdfWriter()
            for _ in range(pages):
                writer.add_blank_page(400, 400)
            if encrypted:
                writer.encrypt("fixture password")
            output = BytesIO()
            writer.write(output)
            assert upload(output.getvalue()) == 422
            print(f"no text / {pages} pages / encrypted={encrypted}: 422")
