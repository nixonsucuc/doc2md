import re

from .layout import reflow, rejoin_wrapped_words, vocabulary
from .model import Document, Figure, Kind, Link, Page

LEADING_HEADING = re.compile(r"\s*#{1,2}\s")


def assemble(document: Document, vision_model: str) -> str:
    bodies = [render_page(page, vision_model) for page in document.pages]
    known = vocabulary(bodies)
    bodies = [rejoin_wrapped_words(body, known) for body in bodies]
    has_heading = bool(LEADING_HEADING.match("\n".join(bodies)))
    if len(bodies) > 1:
        bodies = [
            join(anchor(number, page), body)
            for number, (page, body) in enumerate(zip(document.pages, bodies), 1)
        ]
    title = f"# {document.title}" if document.title and not has_heading else ""
    return join(title, *bodies) + "\n"


def join(*blocks: str) -> str:
    return "\n\n".join(block.strip("\n") for block in blocks if block.strip())


def anchor(number: int, page: Page) -> str:
    printed = f", printed {page.printed_number}" if page.printed_number else ""
    return f"<!-- page {number}{printed} -->"


def render_page(page: Page, vision_model: str) -> str:
    body = page.text
    if page.facsimile:
        content = described(page.facsimile, vision_model) or reflow(page.facsimile.reading)
        body = join(embed(page.facsimile), content or page.text)
    for figure in page.figures:
        body = place(body, figure, vision_model)
    return attach_links(body, page.links)


def embed(figure: Figure) -> str:
    return f"![{figure.alt}]({figure.href})" if figure.href else ""


def described(figure: Figure, vision_model: str) -> str:
    if not figure.description:
        return ""
    return f"<!-- diagram described by {vision_model} -->\n\n{figure.description}"


def place(body: str, figure: Figure, vision_model: str) -> str:
    reference = re.compile(rf"!\[[^\]]*\]\({re.escape(figure.href)}\)")
    if figure.kind is Kind.DECORATION:
        return reference.sub("", body)

    detail = described(figure, vision_model) or quoted(reflow(figure.reading))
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
        if link.url in body:
            continue
        if link.anchor and body.count(link.anchor) == 1:
            body = body.replace(link.anchor, markdown)
        else:
            unplaced.append(f"- {markdown}")
    return join(body, "\n".join(["**Links:**", "", *unplaced]) if unplaced else "")
