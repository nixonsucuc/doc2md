# doc2md

Turn documents and scans into Markdown files for language models. They are read on your machine. Only diagrams that text cannot capture go to Gemini, within limits you set, and anything left out is named.

```bash
pip3 install -e .   # requires Python 3.11 or newer
mac/build.sh        # macOS 26+: Apple Vision OCR and the Mac app
doc2md report.pdf   # prints the Markdown file path
```

On other systems, install `tesseract` instead of `mac/build.sh` (reads scanned text, not scanned tables).

## What you get

- **Scanned pages as Markdown:** paragraphs, headings, lists and tables rebuilt from line positions.
- **Citable pages:** each page of a longer PDF opens with `<!-- page 12, printed 48 -->`. The printed number is there when the page shows one. Running headers are gone.
- **Images in place:** pictures stay beside their paragraph, with any text in them quoted below. Logos are dropped.
- **Diagrams described once:** each description names the model that wrote it and is kept, so converting again costs nothing.
- **No silent gaps:** unread pages, skipped diagrams and failed ZIP entries appear at the end of the Markdown file and in `report.json`.

Reads PDF, DOCX, PPTX, EPUB, HTML, CSV, TXT, Markdown, JSON, XML, `.ipynb`, `.eml`, `.msg`, ZIP and images.

## Use

```bash
doc2md report.pdf notes.docx         # one folder each in ~/Downloads/doc2md
doc2md scan.pdf --no-vision          # keep everything on your machine
doc2md report.pdf -o notes.md        # choose a file or folder
doc2md report.pdf --json             # one JSON summary per file
cat "$(doc2md report.pdf)"           # stdout prints only the Markdown file path
```

| Option | What it does |
|---|---|
| `--no-vision` | Skip Gemini diagram descriptions. |
| `--vision-ok` | Describe over 20 diagrams without pausing. |
| `--max-vision N` | Describe at most N diagrams per document. |
| `-m`, `--model` | Pick another Gemini model. |
| `--keep-page-scans` | Save and link scanned page images. |
| `-v`, `--verbose` | Show progress. |

Exit status is 1 if any file fails; the rest still convert.

**On macOS**, drop files on `~/Applications/doc2md.app` in the Dock or window. Copy Markdown, drag the Markdown file into a chat, or show it in Finder. Settings (⌘,) save automatically.

## Diagram descriptions

Set `GEMINI_API_KEY` to describe diagrams with Gemini. The Mac app saves its key in `~/.config/doc2md/env`; the command line reads only your environment. Without a key, nothing uploads and diagrams stay linked. Use `--no-vision` or Settings for private files, since telling a diagram from a photo is a judgment call.

Default model: `gemini-flash-lite-latest`, a name Google moves to each new release. With a key set, the Mac app lists whatever models Google offers. On dense diagrams the default got about 1 arrow in 100 wrong; `gemini-helium` made no mistakes in the same test but was slower and sometimes did not answer. Requests ask Google not to store what is sent (`store=False`), though its free tier may still use submitted data to improve its products.

Simple charts cost about 2,000 tokens and dense diagrams 5,000 or more; the estimate learns from real use. Limits live in Settings or `~/.config/doc2md/config.json`:

| Limit | Default | When reached |
|---|---|---|
| Ask first | above 20 diagrams | Markdown file saves; diagrams wait for `--vision-ok` or your click. |
| Document limit | 50 diagrams | Rest stay linked. Run again to continue. |
| Daily limit | 250,000 tokens | Rest stay linked until tomorrow. |

Descriptions are kept in `~/.config/doc2md/descriptions`. Delete the folder to clear them.

## How it compares

[MarkItDown](https://github.com/microsoft/markitdown) is lighter and reads more formats, but not scans. [Docling](https://github.com/docling-project/docling) and [Marker](https://github.com/datalab-to/marker) download layout models suited to formulas and large batches. doc2md downloads no models, uses macOS OCR, and stays strict about cost, privacy and reporting gaps.

## Built on

[pdf-inspector](https://github.com/firecrawl/pdf-inspector), [MarkItDown](https://github.com/microsoft/markitdown), [PyMuPDF](https://pymupdf.readthedocs.io/), [Apple Vision](https://developer.apple.com/documentation/vision), [Tesseract](https://github.com/tesseract-ocr/tesseract), [Pillow](https://pillow.readthedocs.io/) and [google-genai](https://github.com/googleapis/python-genai). MIT licensed; **PyMuPDF is AGPL-3.0 or commercial**, which matters if you distribute it.

## Contributing

`python3 -m unittest discover -s tests -t .` runs in seconds with no network calls. Thresholds and measurements live in [docs/calibration.md](docs/calibration.md).
