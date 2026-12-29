import io
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.oxml.ns import qn

TITLES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}
BODIES = {
    PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE,
    PP_PLACEHOLDER.VERTICAL_BODY, PP_PLACEHOLDER.VERTICAL_OBJECT,
}
BULLETS = [qn(f"a:{name}") for name in ("buNone", "buChar", "buAutoNum", "buBlip")]


def with_list_marks(path: Path) -> bytes:
    presentation = Presentation(path)
    for slide in presentation.slides:
        for shape in every_shape(slide.shapes):
            if shape.has_text_frame:
                mark(shape.text_frame, inherited_styles(shape, slide))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            mark(slide.notes_slide.notes_text_frame, [])
    buffer = io.BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


def every_shape(shapes):
    for shape in shapes:
        yield shape
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from every_shape(shape.shapes)


def inherited_styles(shape, slide) -> list:
    styles = [shape.text_frame._txBody.find(qn("a:lstStyle"))]
    if not shape.is_placeholder:
        return styles
    kind = shape.placeholder_format.type
    master = slide.slide_layout.slide_master
    layout_holder = slide.slide_layout.placeholders.get(idx=shape.placeholder_format.idx)
    master_kind = PP_PLACEHOLDER.TITLE if kind in TITLES else PP_PLACEHOLDER.BODY if kind in BODIES else kind
    for holder in (layout_holder, master.placeholders.get(master_kind)):
        if holder is not None and holder.has_text_frame:
            styles.append(holder.text_frame._txBody.find(qn("a:lstStyle")))
    defaults = master.element.find(qn("p:txStyles"))
    if defaults is not None:
        name = "titleStyle" if kind in TITLES else "bodyStyle" if kind in BODIES else "otherStyle"
        styles.append(defaults.find(qn(f"p:{name}")))
    return styles


def bullet_of(paragraph, styles: list):
    level = qn(f"a:lvl{paragraph.level + 1}pPr")
    settings = [paragraph._p.pPr, *(style.find(level) for style in styles if style is not None)]
    for properties in settings:
        if properties is None:
            continue
        for child in properties:
            if child.tag in BULLETS:
                return None if child.tag == qn("a:buNone") else child
    return None


def mark(frame, styles: list) -> None:
    open_items: list[tuple[int, int, int]] = []
    last = None
    for paragraph in frame.paragraphs:
        if not paragraph.text.strip():
            continue
        bullet = bullet_of(paragraph, styles)
        if bullet is None:
            close_list(last)
            open_items, last = [], None
            continue
        sibling = 0
        while open_items and open_items[-1][0] >= paragraph.level:
            level, _, count = open_items.pop()
            sibling = count if level == paragraph.level else 0
        number = sibling + 1 if sibling else int(bullet.get("startAt", 1))
        marker = f"{number}. " if bullet.tag == qn("a:buAutoNum") else "- "
        indent = " " * sum(width for _, width, _ in open_items)
        open_items.append((paragraph.level, len(marker), number))
        add_text(paragraph, indent + marker, at_start=True)
        last = paragraph
    close_list(last)


def close_list(last) -> None:
    if last is not None:
        add_text(last, "\n")


def add_text(paragraph, text: str, at_start: bool = False) -> None:
    run = paragraph._p.add_r()
    run.text = text
    if not at_start:
        return
    if paragraph._p.pPr is None:
        paragraph._p.insert(0, run)
    else:
        paragraph._p.pPr.addnext(run)
