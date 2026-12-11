"""Bounded PDF parser shared by development and the isolated worker."""

from io import BytesIO

import pypdf
from pypdf.errors import PyPdfError

MAX_PDF_BYTES = 8 * 1024 * 1024
MAX_PDF_PAGES = 40
_MAX_STREAM_BYTES = 4 * 1024 * 1024
MAX_TEXT_CHARACTERS = 250_000


class DocumentError(ValueError):
    """The supplied document cannot be used for text extraction."""


def parse_pdf(data: bytes) -> tuple[str, ...]:
    if not data.startswith(b"%PDF-") or len(data) > MAX_PDF_BYTES:
        raise DocumentError(
            "Provide a PDF with a valid signature and a size of at most 8 MiB."
        )
    try:
        with pypdf.apply_configuration(
            maximum_declared_stream_length=MAX_PDF_BYTES,
            zlib_maximum_output_length=_MAX_STREAM_BYTES,
            lzw_maximum_output_length=_MAX_STREAM_BYTES,
            run_length_maximum_output_length=_MAX_STREAM_BYTES,
            array_based_stream_maximum_output_length=_MAX_STREAM_BYTES,
            page_tree_maximum_entries=MAX_PDF_PAGES * 2,
            xform_maximum_invocations_per_extraction=500,
            jbig2dec_binary=None,
            disable_legacy_handling=True,
        ):
            reader = pypdf.PdfReader(
                BytesIO(data),
                strict=True,
                xref_stream_maximum_entries=50_000,
                xref_rebuild_maximum_entries=50_000,
            )
            if reader.is_encrypted:
                raise DocumentError("Encrypted PDFs require an unlocked copy.")
            if not 1 <= len(reader.pages) <= MAX_PDF_PAGES:
                raise DocumentError("PDFs must have between 1 and 40 pages.")
            pages = []
            total = 0
            for page in reader.pages:
                text = (page.extract_text() or "").replace("\x00", " ")
                text = text.encode("utf-8", errors="replace").decode("utf-8").strip()
                total += len(text)
                if total > MAX_TEXT_CHARACTERS:
                    raise DocumentError("The PDF exceeds the extracted text limit.")
                pages.append(text)
    except DocumentError:
        raise
    except (
        PyPdfError,
        ValueError,
        RecursionError,
        KeyError,
        TypeError,
        NotImplementedError,
        IndexError,
    ) as exc:
        raise DocumentError(
            "The PDF is malformed or uses unsupported PDF features."
        ) from exc

    if not any(page.strip() for page in pages):
        raise DocumentError(
            "The PDF has no extractable text. Provide a text-based copy or run OCR first."
        )
    return tuple(pages)
