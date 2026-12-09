"""Character-addressable chunks for public job descriptions."""

import re
from dataclasses import dataclass

_HEADING = re.compile(
    r"(?im)^\s{0,5}(?:#{1,4}\s*)?(?P<label>requirements?|qualifications?|"
    r"(?:minimum|required|preferred|basic) (?:skills|qualifications|experience)|"
    r"(?:nice|good) to have|eligibility|responsibilities|what you(?:'ll|’ll| will) do|"
    r"about the role|benefits|compensation)\s*(?=[:\n]|$)"
)


@dataclass(frozen=True)
class Chunk:
    ordinal: int
    heading: str
    start: int
    end: int
    text: str


def chunk_document(
    text: str, *, size: int = 850, overlap: int = 120
) -> tuple[Chunk, ...]:
    """Keep exact spans and prefer section and line boundaries."""
    if size < 80 or not 0 <= overlap <= size // 3:
        raise ValueError(
            "Use a chunk size of at least 80 and overlap of at most one third."
        )
    sections = [(0, "description")]
    for match in _HEADING.finditer(text):
        item = (match.start(), match["label"].casefold())
        if item[0] == sections[-1][0]:
            sections[-1] = item
        else:
            sections.append(item)
    chunks = []
    for (start, heading), (end, _) in zip(
        sections, [*sections[1:], (len(text), "")], strict=True
    ):
        while start < end:
            stop = min(start + size, end)
            if stop < end:
                earliest = start + size * 2 // 3
                for separator in ("\n\n", "\n", " "):
                    boundary = text.rfind(separator, earliest, stop)
                    if boundary >= earliest:
                        stop = boundary + len(separator)
                        break
            span = text[start:stop]
            first = start + len(span) - len(span.lstrip())
            last = start + len(span.rstrip())
            if first < last:
                chunks.append(
                    Chunk(len(chunks), heading, first, last, text[first:last])
                )
            if stop == end:
                break
            start = max(start + 1, stop - overlap)
    return tuple(chunks)
