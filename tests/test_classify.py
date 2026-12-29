from pathlib import Path

from PIL import Image

from doc2md.classify import classify, measure, reads_as_diagram
from doc2md.model import Figure, Kind
from tests import fixtures
from tests.support import LABELS, PROSE, SCHEDULE, Isolated, column


class Classification(Isolated):
    def kind_of(self, image):
        return classify(measure(self.save("image.png", image)))

    def test_photographs(self):
        self.assertIs(self.kind_of(fixtures.gradient_photo()), Kind.PHOTO)

    def test_pages_of_text_on_any_paper(self):
        for paper in ((255, 255, 255), (150, 150, 148), (105, 100, 95)):
            self.assertIs(self.kind_of(fixtures.dense_scan(paper)), Kind.TEXT, paper)

    def test_screenshots_and_flowcharts_are_read_first(self):
        self.assertIs(self.kind_of(fixtures.text_image("INVOICE 4250 USD", "due on 3 March", "to Ana Morales")), Kind.TEXT)
        self.assertIs(self.kind_of(fixtures.flowchart()), Kind.TEXT)

    def test_decoration(self):
        for image in (Image.new("RGB", (16, 16), "blue"), fixtures.small_logo()):
            self.assertIs(self.kind_of(image), Kind.DECORATION, image.size)

    def test_flat_art_is_undecided_until_it_is_read(self):
        self.assertIs(self.kind_of(Image.new("RGB", (900, 250), "navy")), Kind.FLAT_ART)
        self.assertIs(self.kind_of(fixtures.text_image("box")), Kind.FLAT_ART)


class DiagramDetection(Isolated):
    def is_diagram(self, reading, kind=Kind.TEXT, edge_density=0.03):
        return reads_as_diagram(Figure(Path("x"), kind=kind, reading=reading, edge_density=edge_density))

    def test_scattered_labels_are_a_diagram(self):
        self.assertTrue(self.is_diagram(LABELS))

    def test_what_ocr_already_captured_is_not(self):
        for reading in (PROSE, SCHEDULE, column("EXIT", "SALE"), []):
            self.assertFalse(self.is_diagram(reading))

    def test_prose_with_a_few_short_lines_is_not(self):
        self.assertFalse(self.is_diagram([*PROSE, *LABELS]))

    def test_dense_type_photographs_and_scans_are_not(self):
        self.assertFalse(self.is_diagram(LABELS, edge_density=0.08))
        self.assertFalse(self.is_diagram(LABELS, kind=Kind.PHOTO))
        self.assertFalse(self.is_diagram(LABELS, kind=Kind.SCAN))
