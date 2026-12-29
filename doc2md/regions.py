from collections import Counter
from dataclasses import dataclass
from enum import Enum

import pymupdf
from pymupdf4llm.helpers.document_layout import LayoutBox, PageLayout, create_list_item_levels, parse_document

from . import typeset
from .furniture import EDGE_BAND
from .layout import HEADING_HEIGHT, render_table, typical
from .model import Line
from .tables import fill_table
from .words import TypedLine, Word, base, centre, on_one_line, read_lines

HEADING_MIN_SHARE = 0.04
DEEPEST_HEADING = 6
HIDDEN_MIN_WHITENESS = 0.95
HIDDEN_MAX_CONTRAST = 8
INVISIBLE = 3
CONTRAST_MAX_LONG_SIDE = 2600
BEFORE_ANY_BOX = -1
REDACTION_INSET = 0.3
SIDEWAYS_MIN_SHARE = 0.8
SIDEWAYS = {(0, -1): 90, (0, 1): 270}
PICTURE_MIN_SIDE = 18.0
BACKGROUND_MIN_COVER = 0.9


class Role(Enum):
    BODY = "body"
    HEADER = "header"
    FOOTER = "footer"
    PICTURE = "picture"
    TABLE = "table"


ROLES = {
    "page-header": Role.HEADER, "page-footer": Role.FOOTER,
    "picture": Role.PICTURE, "formula": Role.PICTURE, "table": Role.TABLE,
}


@dataclass(frozen=True)
class Region:
    role: Role
    area: pymupdf.Rect
    text: str
    lines: tuple[Line, ...] = ()
    image: int = 0
    is_crowded: bool = False


def set_upright(sheet: pymupdf.Page) -> None:
    crop, top = sheet.cropbox, sheet.mediabox.y1
    sheet.set_mediabox(pymupdf.Rect(crop.x0, top - crop.y1, crop.x1, top - crop.y0))
    sheet.remove_rotation()
    turned = Counter()
    for span in sheet.get_texttrace():
        turned[tuple(map(round, span["dir"]))] += len(span["chars"])
    way, letters = turned.most_common(1)[0] if turned else ((1, 0), 0)
    if way in SIDEWAYS and letters >= SIDEWAYS_MIN_SHARE * turned.total():
        sheet.set_rotation(SIDEWAYS[way])
        sheet.remove_rotation()


def read(pdf: pymupdf.Document) -> list[list[Region]]:
    parsed = parse_document(pdf, use_ocr=False, invisible_text="IGNORE")
    levels = heading_levels([box.max_fontsize for page in parsed.pages for box in page.boxes if box.max_fontsize])
    return [read_page(sheet, layout, levels) for sheet, layout in zip(pdf, parsed.pages)]


def heading_levels(sizes: list[int]) -> dict[int, int]:
    counts = Counter(sizes)
    ranks = [size for size in sorted(counts, reverse=True) if size == max(sizes) or counts[size] >= HEADING_MIN_SHARE * len(sizes)][:DEEPEST_HEADING]
    return {size: 1 + min(range(len(ranks)), key=lambda rank: abs(ranks[rank] - size)) for size in counts}


def read_page(sheet: pymupdf.Page, layout: PageLayout, heading_levels: dict[int, int]) -> list[Region]:
    lines = read_lines(sheet)
    body_size = typical([base(line).size for line in lines], [line.text for line in lines]) if lines else 0.0
    levels = create_list_item_levels(layout.boxes) | {
        index: heading_levels[box.max_fontsize] for index, box in enumerate(layout.boxes) if box.max_fontsize
    }
    owned, strays, sideways = share_out(lines, layout.boxes)
    regions = []
    for index, box in enumerate(layout.boxes):
        area = pymupdf.Rect(box.x0, box.y0, box.x1, box.y1) & sheet.rect
        if area.is_empty:
            continue
        found = on_one_line(owned[index])
        role = role_of(box, area, sheet.rect, max((base(line).size for line in found), default=0.0) >= body_size * HEADING_HEIGHT)
        table = fill_table(box.table["cells"], found) if found and box.boxclass == "table" and box.table["cells"] else None
        regions.append(Region(
            role, area, render_table(table) if table else write(box, found, levels.get(index, 1)),
            tuple(on_page(line, sheet.rect) for line in owned[index]), is_crowded=bool(table and table.is_crowded),
        ))
        regions += [Region(Role.BODY, line.area, line.text) for line in strays.pop(index, [])]
    opening = [Region(Role.BODY, line.area, line.text) for lines in strays.values() for line in lines]
    return [*opening, *regions, *(Region(Role.BODY, line.area, line.text) for line in sideways)]


def loose_pictures(sheet: pymupdf.Page, layout: list[Region]) -> list[Region]:
    taken = [region.area for region in layout if region.role is Role.PICTURE]
    placed = [(pymupdf.Rect(image["bbox"]) & sheet.rect, image["xref"]) for image in sheet.get_image_info(xrefs=True)]
    return [
        Region(Role.PICTURE, area, "", image=image) for area, image in placed
        if not area.is_empty and min(area.width, area.height) >= PICTURE_MIN_SIDE
        and not is_background(sheet, area) and not any(centre(area) in other for other in taken)
    ]


def is_background(sheet: pymupdf.Page, area: pymupdf.Rect) -> bool:
    return abs(area) >= BACKGROUND_MIN_COVER * abs(sheet.rect)


def share_out(
    lines: list[TypedLine], boxes: list[LayoutBox],
) -> tuple[list[list[TypedLine]], dict[int, list[TypedLine]], list[TypedLine]]:
    owned: list[list[TypedLine]] = [[] for _ in boxes]
    strays: dict[int, list[TypedLine]] = {}
    sideways: list[TypedLine] = []
    latest = BEFORE_ANY_BOX
    for line in lines:
        owners = [owner_of(word, boxes) for word in line.words]
        known = [owner for owner in owners if owner is not None]
        if not known:
            (strays.setdefault(latest, []) if line.is_level else sideways).append(line)
            continue
        shares: dict[int, list[Word]] = {}
        latest = known[0]
        for word, owner in zip(line.words, owners):
            latest = latest if owner is None else owner
            shares.setdefault(latest, []).append(word)
        for owner, words in shares.items():
            owned[owner].append(TypedLine(tuple(words), line.is_level))
    return owned, strays, sideways


def owner_of(word: Word, boxes: list[LayoutBox]) -> int | None:
    point = centre(word.area)
    holding = [
        index for index, box in enumerate(boxes)
        if box.x0 - 1 <= point.x <= box.x1 + 1 and box.y0 - 1 <= point.y <= box.y1 + 1
    ]
    return min(holding, key=lambda index: (boxes[index].x1 - boxes[index].x0) * (boxes[index].y1 - boxes[index].y0), default=None)


def write(box: LayoutBox, lines: list[TypedLine], level: int) -> str:
    if not lines:
        return ""
    match box.boxclass:
        case "title" | "section-header":
            return typeset.heading(lines, level)
        case "list-item":
            return typeset.items(lines, level)
        case "picture" | "formula":
            return "\n".join(line.text for line in lines)
        case _:
            return typeset.paragraph(lines)


def role_of(box: LayoutBox, area: pymupdf.Rect, sheet: pymupdf.Rect, is_large: bool) -> Role:
    role = ROLES.get(box.boxclass, Role.BODY)
    if role in (Role.PICTURE, Role.TABLE):
        return role
    if is_large:
        return Role.BODY
    if role is Role.BODY and area.y1 < sheet.height * EDGE_BAND:
        return Role.HEADER
    if role is Role.BODY and area.y0 > sheet.height * (1 - EDGE_BAND):
        return Role.FOOTER
    return role


def on_page(line: TypedLine, sheet: pymupdf.Rect) -> Line:
    area = line.area
    return Line(line.text, area.x0 / sheet.width, 1 - area.y1 / sheet.height, area.width / sheet.width, area.height / sheet.height)


def erase_unseen_text(sheet: pymupdf.Page) -> str:
    spans = [(pymupdf.Rect(span["bbox"]) & sheet.rect, span, spelled(span)) for span in sheet.get_texttrace()]
    transparent = [text for _, span, text in spans if text and (span["type"] == INVISIBLE or not span["opacity"])]
    whitened = [(area, text) for area, span, text in spans if text and not area.is_empty and is_white(span)]
    if whitened:
        shrink = min(1, CONTRAST_MAX_LONG_SIDE / max(sheet.rect.width, sheet.rect.height))
        picture = sheet.get_pixmap(matrix=pymupdf.Matrix(shrink, shrink), colorspace=pymupdf.csGRAY)
        whitened = [(area, text) for area, text in whitened if contrast(picture, area * picture_scale(picture, sheet)) <= HIDDEN_MAX_CONTRAST]
    if whitened:
        for mark in list(sheet.annots(types=[pymupdf.PDF_ANNOT_REDACT])):
            sheet.delete_annot(mark)
        for area, _ in whitened:
            inset = REDACTION_INSET * min(area.width, area.height)
            sheet.add_redact_annot(area + (inset, inset, -inset, -inset), cross_out=False)
        sheet.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    return "\n".join([*transparent, *(text for _, text in whitened)])


def picture_scale(picture: pymupdf.Pixmap, sheet: pymupdf.Page) -> pymupdf.Matrix:
    return pymupdf.Matrix(picture.width / sheet.rect.width, picture.height / sheet.rect.height)


def spelled(span: dict) -> str:
    return "".join(chr(code) for code, *_ in span["chars"]).strip()


def is_white(span: dict) -> bool:
    return span["type"] != INVISIBLE and min(span["color"]) >= HIDDEN_MIN_WHITENESS


def contrast(picture: pymupdf.Pixmap, area: pymupdf.Rect) -> int:
    box = area.irect & picture.irect
    if box.is_empty:
        return 0
    tones = [
        tone for row in range(box.y0, box.y1)
        for tone in picture.samples_mv[row * picture.stride + box.x0:row * picture.stride + box.x1]
    ]
    return max(tones) - min(tones)
