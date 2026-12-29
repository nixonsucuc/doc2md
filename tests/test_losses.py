import zipfile
from email.message import EmailMessage

from openpyxl import Workbook
from openpyxl.comments import Comment
from pptx import Presentation

from tests import fixtures, support

WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
RELATIONSHIPS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def word_with(path, body, parts):
    fixtures.docx(path, fixtures.small_logo())
    with zipfile.ZipFile(path) as source:
        kept = {name: source.read(name) for name in source.namelist()}
    kept["word/document.xml"] = (
        f'<w:document xmlns:w="{WORD}" xmlns:r="{RELATIONSHIPS}"><w:body>{body}</w:body></w:document>'
    ).encode()
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in (kept | parts).items():
            archive.writestr(name, content)
    return path


def paragraph(text):
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


class Losses(support.Isolated):
    def test_word_comments_keep_author_and_commented_text(self):
        body = (
            '<w:p><w:commentRangeStart w:id="0"/><w:r><w:t>Rent rose.</w:t></w:r><w:commentRangeEnd w:id="0"/></w:p>'
        )
        comments = f'<w:comments xmlns:w="{WORD}"><w:comment w:id="0" w:author="Ana">{paragraph("Check this")}</w:comment></w:comments>'
        source = word_with(self.tmp / "a.docx", body, {"word/comments.xml": comments})
        _, markdown = self.convert(source)
        self.assertIn('- Ana, on "Rent rose.": Check this', markdown)

    def test_word_headers_and_footers_appear_once_with_a_label(self):
        body = paragraph("Body") + (
            '<w:sectPr><w:headerReference w:type="default" r:id="h"/><w:headerReference w:type="first" r:id="h"/>'
            '<w:footerReference w:type="default" r:id="f"/></w:sectPr>'
        )
        package = "http://schemas.openxmlformats.org/package/2006/relationships"
        links = "".join(
            f'<Relationship Id="{key}" Type="{RELATIONSHIPS}/{kind}" Target="{kind}1.xml"/>'
            for key, kind in (("h", "header"), ("f", "footer"))
        )
        parts = {
            "word/_rels/document.xml.rels": f'<Relationships xmlns="{package}">{links}</Relationships>',
            "word/header1.xml": f'<w:hdr xmlns:w="{WORD}">{paragraph("Confidential")}</w:hdr>',
            "word/footer1.xml": f'<w:ftr xmlns:w="{WORD}">{paragraph("Draft two")}</w:ftr>',
        }
        _, markdown = self.convert(word_with(self.tmp / "a.docx", body, parts))
        self.assertEqual(markdown.count("Confidential"), 1)
        self.assertIn("- Header: Confidential", markdown)
        self.assertIn("- Footer: Draft two", markdown)

    def test_excel_comments_keep_their_cell_and_thread(self):
        book = Workbook()
        book.active["A1"] = "Ducks"
        book.active["A1"].comment = Comment("Which ducks?", "Ana")
        book.active["B2"].comment = Comment("[Threaded comment]", "tc={root}")
        book.save(self.tmp / "a.xlsx")
        space = "http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments"
        with zipfile.ZipFile(self.tmp / "a.xlsx", "a") as archive:
            archive.writestr("xl/persons/person.xml", f'<personList xmlns="{space}"><person id="p" displayName="Beto"/></personList>')
            archive.writestr(
                "xl/threadedComments/threadedComment1.xml",
                f'<ThreadedComments xmlns="{space}"><threadedComment id="{{root}}" personId="p"><text>Too low</text></threadedComment>'
                '<threadedComment id="{reply}" parentId="{root}" personId="p"><text>Agreed</text></threadedComment></ThreadedComments>',
            )
        _, markdown = self.convert(self.tmp / "a.xlsx")
        self.assertIn("- A1 (Ana): Which ducks?", markdown)
        self.assertIn("- B2 (Beto): Too low\n- B2 (Beto): Agreed", markdown)
        self.assertNotIn("Threaded comment]", markdown)

    def mail(self, message):
        message["Subject"] = "Parts"
        (self.tmp / "a.eml").write_bytes(message.as_bytes())
        return self.convert(self.tmp / "a.eml")[1]

    def test_email_keeps_every_part_of_a_mixed_message(self):
        message = EmailMessage()
        message.make_mixed()
        for text, subtype in (("Plain words", "plain"), ("<p>Other markup</p>", "html")):
            part = EmailMessage()
            part.set_content(text, subtype=subtype)
            message.attach(part)
        markdown = self.mail(message)
        self.assertIn("Plain words\n\nOther markup", markdown)

    def test_email_with_an_unknown_encoding_is_still_read(self):
        (self.tmp / "b.eml").write_bytes(b'Content-Type: text/plain; charset="unknown-8bit"\n\nCaf\xe9 at noon')
        self.assertIn("Caf\u00e9 at noon", self.convert(self.tmp / "b.eml")[1])

    def test_email_alternative_appears_once_unless_the_versions_differ(self):
        same = EmailMessage()
        same.set_content("Revenue was 1200.")
        same.add_alternative("<p>Revenue was <b>1200</b>.</p>", subtype="html")
        self.assertEqual(self.mail(same).count("Revenue"), 1)
        stub = EmailMessage()
        stub.set_content("Open in a browser.")
        stub.add_alternative("<p>The meeting moved to Friday afternoon.</p>", subtype="html")
        markdown = self.mail(stub)
        self.assertIn("Open in a browser.", markdown)
        self.assertIn("moved to Friday", markdown)

    def test_slide_bullets_become_nested_lists_beside_notes(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        frame = slide.placeholders[1].text_frame
        frame.text = "Fruit"
        for text, level in (("Apple", 1), ("Bread", 0)):
            added = frame.add_paragraph()
            added.text, added.level = text, level
        slide.notes_slide.notes_text_frame.text = "Say hello"
        deck.save(self.tmp / "a.pptx")
        _, markdown = self.convert(self.tmp / "a.pptx")
        self.assertIn("- Fruit\n  - Apple\n- Bread", markdown)
        self.assertIn("Say hello", markdown)

    def test_rows_under_a_rowspan_keep_their_columns(self):
        source = fixtures.html(
            self.tmp / "a.html",
            "<table><tr><td>a</td><td>b</td></tr><tr><td rowspan='2'>c</td><td>d</td></tr>"
            "<tr><td>e</td></tr></table><table><tr><td rowspan='2'>f</td><td>g</td></tr><tr></tr></table>",
        )
        _, markdown = self.convert(source)
        wide = fixtures.html(self.tmp / "b.html", "<table><tr><th colspan='3'>t</th></tr><tr><td>u</td></tr></table>")
        self.assertIn("\n| u |\n", self.convert(wide)[1])
        self.assertIn("| c | d |\n|  | e |", markdown)
        self.assertIn("| f | g |\n| --- | --- |\n|  |  |", markdown)
