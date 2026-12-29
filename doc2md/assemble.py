import re
from dataclasses import dataclass

from .layout import reflow, rejoin_wrapped_words, vocabulary
from .model import Document, Figure, Kind, Link, Page, Unit

LEADING_HEADING = re.compile(r"\s*#{1,2}\s")


@dataclass(frozen=True)
class Transcriber:
    known: set[str]

    def typed(self, page: Page) -> str:
        return rejoin_wrapped_words(page.text, self.known) if page.unit is Unit.PAGE else page.text

    def read(self, figure: Figure) -> str:
        return rejoin_wrapped_words(reflow(figure.reading), self.known)


def assemble(document: Document) -> str:
    known = vocabulary([
        *(page.text for page in document.pages), *(reflow(figure.reading) for figure in document.figures)
    ])
    transcriber = Transcriber(known)
    sections = []
    for name, pages in document.files:
        bodies = [render_page(page, transcriber) for page in pages]
        if name:
            sections.append(f"# {name}")
        elif document.title and not LEADING_HEADING.match("\n".join(bodies)):
            sections.append(f"# {document.title}")
        for number, (page, body) in enumerate(zip(pages, bodies), 1):
            sections += [anchor(number, page) if len(pages) > 1 else "", body]
    return join(*sections, *map(gap, document.warnings)) + "\n"


def gap(warning: str) -> str:
    return f"<!-- doc2md: {warning.replace('-->', '-- >')} -->"


def join(*blocks: str) -> str:
    return "\n\n".join(block.strip("\n") for block in blocks if block.strip())


def anchor(number: int, page: Page) -> str:
    if page.unit is Unit.WHOLE:
        return ""
    printed = f", printed {page.printed_number}" if page.printed_number else ""
    return f"<!-- {page.unit.value} {number}{printed} -->"


def render_page(page: Page, transcriber: Transcriber) -> str:
    body = transcriber.typed(page)
    if page.facsimile:
        content = page.facsimile.description or transcriber.read(page.facsimile)
        body = join(embed(page.facsimile), content or body)
    for figure in page.figures:
        body = place(body, figure, transcriber)
    body = attach_links(body, page.links)
    return join(body, "\n".join(["**Reader's notes:**", "", *page.reader_notes]) if page.reader_notes else "")


def embed(figure: Figure) -> str:
    return f"![{figure.alt}]({figure.href})" if figure.href else ""


def place(body: str, figure: Figure, transcriber: Transcriber) -> str:
    reference = re.compile(rf"!\[[^\]]*\]\({re.escape(figure.href)}\)")
    if figure.kind is Kind.DECORATION:
        return reference.sub("", body)

    detail = figure.description or quoted(transcriber.read(figure))
    match = reference.search(body)
    if match is None:
        return join(body, embed(figure), detail)
    paragraph_end = body.find("\n\n", match.end())
    if paragraph_end == -1:
        return join(body, detail)
    return join(body[:paragraph_end], detail, body[paragraph_end:])


def quoted(text: str) -> str:
    if not text:
        return ""
    return "\n".join(f"> {line}".rstrip() for line in ["**Text in image:**", "", *text.splitlines()])


def attach_links(body: str, links: list[Link]) -> str:
    unplaced = []
    for link in links:
        markdown = f"[{link.anchor}]({link.url})" if link.anchor else f"<{link.url}>"
        if re.search(rf"{re.escape(link.url)}(?![.:]?[\w/?#&=%+~@-])", body):
            continue
        if link.anchor and body.count(link.anchor) == 1:
            body = body.replace(link.anchor, markdown)
        else:
            unplaced.append(f"- {markdown}")
    return join(body, "\n".join(["**Links:**", "", *unplaced]) if unplaced else "")
