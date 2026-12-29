import re
import zipfile
from collections import defaultdict
from xml.etree import ElementTree

WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
RELATIONSHIP_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
FIELDS = (f"{WORD}instrText", f"{WORD}fldSimple")
FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
PICTURES = ("{http://schemas.openxmlformats.org/drawingml/2006/main}blip", "{urn:schemas-microsoft-com:vml}imagedata")
PAGES = {"default": "", "first": " (first page)", "even": " (even pages)"}


def read_part(package: zipfile.ZipFile, name: str) -> ElementTree.Element:
    if name not in package.namelist():
        return ElementTree.Element("missing")
    root = ElementTree.fromstring(package.read(name))
    for parent in list(root.iter()):
        for child in parent.findall(FALLBACK):
            parent.remove(child)
    return root


def words_of(element: ElementTree.Element) -> str:
    pieces = []
    for node in element.iter():
        if node.tag == f"{WORD}t":
            pieces.append(node.text or "")
        elif node.tag in (f"{WORD}p", f"{WORD}tab", f"{WORD}br"):
            pieces.append(" ")
    return " ".join("".join(pieces).split())


def commented_text(body: ElementTree.Element) -> dict[str, str]:
    pieces: defaultdict[str, list[str]] = defaultdict(list)
    open_ranges: set[str] = set()
    for node in body.iter():
        if node.tag == f"{WORD}commentRangeStart":
            open_ranges.add(node.get(f"{WORD}id", ""))
        elif node.tag == f"{WORD}commentRangeEnd":
            open_ranges.discard(node.get(f"{WORD}id", ""))
        elif node.tag in (f"{WORD}t", f"{WORD}p"):
            for number in open_ranges:
                pieces[number].append(" " if node.tag == f"{WORD}p" else node.text or "")
    return {number: " ".join("".join(texts).split()) for number, texts in pieces.items()}


def comments(package: zipfile.ZipFile) -> str:
    quoted = commented_text(read_part(package, "word/document.xml"))
    entries = []
    for comment in read_part(package, "word/comments.xml").iter(f"{WORD}comment"):
        author = comment.get(f"{WORD}author") or "Unknown author"
        anchor = quoted.get(comment.get(f"{WORD}id", ""))
        about = f', on "{anchor}"' if anchor else ""
        entries.append(f"- {author}{about}: {words_of(comment)}")
    return "\n".join(["**Comments:**", "", *entries]) if entries else ""


def margins(package: zipfile.ZipFile) -> tuple[str, list[str]]:
    targets = {
        link.get("Id"): re.sub(r"^/?(word/)?", "word/", link.get("Target", ""))
        for link in read_part(package, "word/_rels/document.xml.rels")
    }
    found: dict[tuple[str, str], str] = {}
    has_pictures = False
    body = read_part(package, "word/document.xml")
    for area in ("header", "footer"):
        for reference in body.iter(f"{WORD}{area}Reference"):
            part = read_part(package, targets.get(reference.get(RELATIONSHIP_ID), ""))
            has_pictures |= any(node.tag in PICTURES for node in part.iter())
            text = words_of(part)
            is_page_number = text.isdigit() and any(node.tag in FIELDS for node in part.iter())
            if text and not is_page_number:
                label = area.title() + PAGES.get(reference.get(f"{WORD}type", ""), "")
                found.setdefault((area, text), label)
    entries = [f"- {label}: {text}" for (_, text), label in found.items()]
    block = "\n".join(["**Headers and footers:**", "", *entries]) if entries else ""
    return block, ["Pictures in headers and footers are not read."] if has_pictures else []
