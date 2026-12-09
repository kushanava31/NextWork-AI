"""Small text helpers for public job descriptions."""

import re
from html import unescape
from html.parser import HTMLParser


class _DescriptionParser(HTMLParser):
    _blocks = {"br", "div", "h1", "h2", "h3", "h4", "li", "ol", "p", "section", "ul"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._blocks:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._blocks:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def plain_text(html: str | None) -> str | None:
    if not html:
        return None
    # Greenhouse may encode the HTML markup as entities.
    if not re.search(r"</?[a-z]", html, re.IGNORECASE):
        html = unescape(html)
    parser = _DescriptionParser()
    parser.feed(html)
    parser.close()
    lines = (" ".join(line.split()) for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line) or None
