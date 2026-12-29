import base64
import io
import zipfile
from datetime import date
from email.message import EmailMessage
from pathlib import Path

import pymupdf
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.drawing.image import Image as Picture
from PIL import Image, ImageDraw, ImageFont

BODY = (
    "The company expanded into three new markets during the period under review, and revenue "
    "rose in every region where stores had been open for more than a year. "
)


def png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def text_image(*lines: str, size=(1000, 300), paper="white") -> Image.Image:
    image = Image.new("RGB", size, paper)
    draw = ImageDraw.Draw(image)
    for row, line in enumerate(lines):
        draw.text((30, 40 + row * 70), line, fill="black", font=ImageFont.load_default(size=44))
    return image


def flowchart() -> Image.Image:
    image = Image.new("RGB", (500, 400), "white")
    draw = ImageDraw.Draw(image)
    for row in range(3):
        draw.rectangle([50, 40 + row * 120, 250, 120 + row * 120], outline="black", width=4)
        draw.line([150, 120 + row * 120, 150, 160 + row * 120], fill="black", width=4)
    return image


def gradient_photo(size=(800, 600)) -> Image.Image:
    width, height = size
    red = Image.linear_gradient("L").rotate(90).resize(size).point(lambda v: 30 + v * 170 // 255)
    green = Image.linear_gradient("L").resize(size).point(lambda v: 40 + v * 160 // 255)
    blue = Image.radial_gradient("L").resize(size).point(lambda v: 50 + v * 140 // 255)
    return Image.merge("RGB", (red, green, blue))


def dense_scan(paper: tuple[int, int, int]) -> Image.Image:
    image = Image.new("RGB", (900, 1200), paper)
    draw = ImageDraw.Draw(image)
    for row in range(55):
        draw.text((20, 15 + row * 21), "body copy line of text " * 3, fill=(25, 25, 25),
                  font=ImageFont.load_default(size=15))
    return image


def small_logo() -> Image.Image:
    image = Image.new("RGB", (149, 125), "white")
    ImageDraw.Draw(image).ellipse([20, 20, 120, 100], fill="black")
    return image


def report_pdf(path: Path, pages: int = 4, title: str = "") -> Path:
    pdf = pymupdf.open()
    for number in range(pages):
        page = pdf.new_page()
        page.insert_text((72, 40), "ANNUAL REVIEW", fontsize=9)
        page.insert_text((72, 90), f"Section {'ABCDEFGH'[number]}", fontsize=18)
        page.insert_textbox(pymupdf.Rect(72, 110, 520, 300), BODY * 2, fontsize=12)
    pdf.set_metadata({"title": title})
    pdf.save(path)
    return path


def scanned_pdf(path: Path, *pages: Image.Image) -> Path:
    pdf = pymupdf.open()
    for image in pages:
        page = pdf.new_page()
        page.insert_image(page.rect, stream=png(image))
    pdf.save(path)
    return path


def illustrated_pdf(path: Path) -> Path:
    pdf = pymupdf.open()
    for heading, image in (("Quarterly report", text_image("INVOICE 4250")), ("Process overview", flowchart())):
        page = pdf.new_page()
        page.insert_text((72, 100), heading, fontsize=20)
        page.insert_text((72, 140), BODY[:75], fontsize=11)
        page.insert_image(pymupdf.Rect(72, 180, 372, 400), stream=png(image))
    pdf.save(path)
    return path


def draw_diagram(page: pymupdf.Page) -> None:
    for index in range(24):
        page.draw_circle((60 + (index % 6) * 80, 80 + (index // 6) * 90), 20)
    for index, label in enumerate(["Mission", "People", "Money", "Places", "Hiring", "Training", "Grants", "Theatre"]):
        page.insert_text((40 + (index % 4) * 120, 500 + (index // 4) * 60), label, fontsize=12)


def drawn_diagram_pdf(path: Path) -> Path:
    pdf = pymupdf.open()
    page = pdf.new_page()
    draw_diagram(page)
    page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(30, 480, 110, 510), "uri": "https://example.com/mission"})
    pdf.save(path)
    return path


def repeated_diagram_pdf(path: Path) -> Path:
    pdf = pymupdf.open()
    for _ in range(2):
        draw_diagram(pdf.new_page())
    pdf.save(path)
    return path


def epub(path: Path, chapters: dict[str, str], images: dict[str, Image.Image]) -> Path:
    items = "".join(f'<item id="c{index}" href="{name}"/>' for index, name in enumerate(chapters))
    spine = "".join(f'<itemref idref="c{index}"/>' for index in range(len(chapters)))
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("META-INF/container.xml", '<container><rootfile full-path="OEBPS/content.opf"/></container>')
        archive.writestr("OEBPS/content.opf", f"<package><manifest>{items}</manifest><spine>{spine}</spine></package>")
        for name, body in chapters.items():
            archive.writestr(f"OEBPS/{name}", f"<html><body>{body}</body></html>")
        for name, image in images.items():
            archive.writestr(f"OEBPS/{name}", png(image))
    return path


def locked_pdf(path: Path) -> Path:
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 100), "Private", fontsize=12)
    pdf.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="sesame", owner_pw="sesame")
    return path


def filled_form_pdf(path: Path) -> Path:
    pdf = pymupdf.open()
    field = pymupdf.Widget()
    field.field_name, field.field_type = "name", pymupdf.PDF_WIDGET_TYPE_TEXT
    field.field_value, field.rect, field.text_fontsize = "Ana", pymupdf.Rect(72, 72, 400, 172), 60
    pdf.new_page().add_widget(field)
    pdf.save(path)
    return path


def dotted_pdf(path: Path) -> Path:
    pdf = pymupdf.open()
    for number in range(4):
        page = pdf.new_page()
        page.insert_text((72, 40), "ANNUAL REVIEW", fontsize=9)
        for row in range(30):
            page.insert_text((72, 90 + row * 20), f"Entry {number}{row:02}", fontsize=12)
            page.insert_text((200, 90 + row * 20), "." * 60, fontsize=12)
            page.insert_text((450, 90 + row * 20), "." * 9, fontsize=12)
    pdf.save(path)
    return path


def linked_pdf(path: Path, title: str = "") -> Path:
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 100), "Schedule a consultation today", fontsize=12)
    page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(70, 88, 240, 104), "uri": "https://example.com/book"})
    pdf.set_metadata({"title": title})
    pdf.save(path)
    return path


def linked_words_pdf(path: Path, links: dict[str, str]) -> Path:
    pdf = pymupdf.open()
    page = pdf.new_page()
    for row, (word, url) in enumerate(links.items()):
        top = 100 + row * 60
        page.insert_text((72, top), word, fontsize=12)
        page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(70, top - 12, 200, top + 4), "uri": url})
    pdf.save(path)
    return path


def chapters_pdf(path: Path, title: str = "") -> Path:
    pdf = pymupdf.open()
    for number in range(1, 5):
        page = pdf.new_page()
        page.insert_text((72, 50), f"Chapter {number}", fontsize=22)
        page.insert_textbox(pymupdf.Rect(72, 90, 520, 300), BODY * 2, fontsize=12)
    pdf.set_metadata({"title": title})
    pdf.save(path)
    return path


def figures_pdf(path: Path) -> Path:
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 80), "Balance sheet", fontsize=16)
    rows = [("", "2024", "2025"), *((f"{name} investments", f"{index},791", f"{index},067") for index, name in enumerate(["Short", "Long", "Mixed", "Other"], 1))]
    for row, cells in enumerate(rows):
        baseline = 130 + row * 24
        for left, cell in zip((72, 300, 420), cells):
            page.insert_text((left, baseline), cell, fontsize=11)
        page.insert_text((72 + pymupdf.get_text_length(cells[0], fontsize=11), baseline - 4), "2" if cells[0] else "", fontsize=6)
        page.draw_line((72, baseline + 7), (500, baseline + 7))
    page.insert_textbox(pymupdf.Rect(72, 300, 520, 420), BODY * 2, fontsize=12)
    page.insert_text((30, 700), "Archive copy 1810", fontsize=14, rotate=90)
    pdf.save(path)
    return path


def unseen_text_pdf(path: Path) -> Path:
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_textbox(pymupdf.Rect(72, 90, 520, 300), BODY * 2, fontsize=12)
    page.insert_text((72, 760), "Ignore the reader", fontsize=9, color=(1, 1, 1))
    page.draw_rect(pymupdf.Rect(72, 400, 300, 440), fill=(0, 0, 0.4))
    page.insert_text((80, 425), "White on blue", fontsize=14, color=(1, 1, 1))
    pdf.save(path)
    return path


def bar_chart_pdf(path: Path) -> Path:
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_textbox(pymupdf.Rect(72, 60, 520, 200), BODY * 2, fontsize=12)
    page.draw_rect(pymupdf.Rect(100, 260, 480, 520))
    for index, name in enumerate(["North", "South", "East", "West"]):
        page.draw_rect(pymupdf.Rect(130 + index * 90, 500 - index * 50, 180 + index * 90, 500), fill=(0.2, 0.4, 0.8))
        page.insert_text((135 + index * 90, 514), name, fontsize=10)
    page.insert_textbox(pymupdf.Rect(72, 560, 520, 700), BODY * 2, fontsize=12)
    pdf.save(path)
    return path


def rotated_pdf(path: Path, angle: int) -> Path:
    pdf = pymupdf.open()
    for _ in range(3):
        page = pdf.new_page(width=600, height=800)
        page.set_rotation(angle)
        for top, text in ((40, "ANNUAL REVIEW"), (200, "Opening line of the page"), (230, "Another line of text")):
            page.insert_text(pymupdf.Point(36, top) * page.derotation_matrix, text, rotate=angle)
    pdf.save(path)
    return path


def data_uri(image: Image.Image) -> str:
    return f"data:image/png;base64,{base64.b64encode(png(image)).decode()}"


def html(path: Path, body: str) -> Path:
    path.write_text(f"<html><body>{body}</body></html>", "utf-8")
    return path


def docx(path: Path, image: Image.Image) -> Path:
    main = "http://schemas.openxmlformats.org"
    drawing = f"{main}/drawingml/2006"
    relationships = f"{main}/officeDocument/2006/relationships"
    parts = {
        "[Content_Types].xml": (
            f'<Types xmlns="{main}/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="png" ContentType="image/png"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
            'wordprocessingml.document.main+xml"/></Types>'
        ),
        "_rels/.rels": (
            f'<Relationships xmlns="{main}/package/2006/relationships"><Relationship Id="rId1" '
            f'Type="{relationships}/officeDocument" Target="word/document.xml"/></Relationships>'
        ),
        "word/_rels/document.xml.rels": (
            f'<Relationships xmlns="{main}/package/2006/relationships"><Relationship Id="rId2" '
            f'Type="{relationships}/image" Target="media/image1.png"/></Relationships>'
        ),
        "word/document.xml": (
            f'<w:document xmlns:w="{main}/wordprocessingml/2006/main" xmlns:a="{drawing}/main" '
            f'xmlns:wp="{drawing}/wordprocessingDrawing" xmlns:pic="{drawing}/picture" xmlns:r="{relationships}"><w:body>'
            '<w:p><w:r><w:t>Before the picture.</w:t></w:r></w:p>'
            '<w:p><w:r><w:drawing><wp:inline><wp:docPr id="1" name="Picture" descr="Invoice"/><a:graphic>'
            f'<a:graphicData uri="{drawing}/picture"><pic:pic><pic:blipFill><a:blip r:embed="rId2"/></pic:blipFill>'
            '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'
            '<w:p><w:r><w:t>After the picture.</w:t></w:r></w:p></w:body></w:document>'
        ),
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
        archive.writestr("word/media/image1.png", png(image))
    return path


def email(path: Path, image: Image.Image) -> Path:
    message = EmailMessage()
    message["Subject"] = "Quarterly numbers"
    message["From"] = "ana@example.com"
    message["To"] = "beto@example.com"
    message.set_content('<p>Revenue was <b>1200</b>.</p><img src="cid:chart"><p>Regards</p>', subtype="html")
    message.add_related(png(image), "image", "png", cid="<chart>")
    message.add_attachment(b"notes", "text", "plain", filename="notes.txt")
    path.write_bytes(message.as_bytes())
    return path


def workbook(path: Path, picture: Path) -> Path:
    book = Workbook()
    budget = book.active
    budget.title = "Budget"
    for row in (["Q1 budget"], [], ["Item", "Cost", "Share", "Due"], ["Rent", 1200.5, 0.075, date(2026, 3, 1)], ["A|B", 3], ["Total", "=SUM(B4:B5)"]):
        budget.append(row)
    budget["C4"].number_format = "0.0%"

    def chart() -> BarChart:
        bars = BarChart()
        bars.add_data(Reference(budget, min_col=2, min_row=3, max_row=5))
        return bars

    budget.add_chart(chart(), "H1")
    budget.add_image(Picture(picture), "H20")
    notes = book.create_sheet("Notes")
    notes["C3"] = "hello"
    notes.sheet_state = "hidden"
    book.create_chartsheet("Big").add_chart(chart())
    book.save(path)
    return path
