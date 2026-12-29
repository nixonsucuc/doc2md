# doc2md

Turns documents into Markdown a language model can read, cite and trust. Everything is read on your machine. Only diagrams that text cannot capture go to a vision model, within a budget you set, and you are told about anything left out.

```bash
pip3 install -e .
mac/build.sh        # macOS 26+: Apple Vision OCR, the drag-and-drop app
doc2md report.pdf   # prints the path of the Markdown
```

On other systems, install `tesseract` in place of `mac/build.sh`. It reads scanned text but not scanned tables.

## What you get

- **Scanned pages as real Markdown:** paragraphs, headings, lists and tables, rebuilt from where each line sits on the page.
- **Pages you can cite.** Every page of a longer PDF opens with `<!-- page 12, printed 48 -->`. The printed number appears when the scan shows one. Running headers are gone.
- **Images where they belong.** Pictures stay beside their paragraph with their text quoted under them. Logos are dropped. Photographs are linked, not uploaded.
- **Diagrams described once.** Descriptions are marked as generated and kept, so converting again costs nothing.
- **No silent gaps.** A page OCR could not read, a diagram nobody described, or a file in a ZIP that would not open is named in a comment at the end of the Markdown and in `report.json`.

Reads PDF, DOCX, PPTX, EPUB, HTML, CSV, TXT, Markdown, JSON, XML, `.ipynb`, `.eml`, `.msg`, ZIP and images.

## Use

```bash
doc2md report.pdf notes.docx         # one folder each, in ~/Downloads/doc2md
doc2md scan.pdf --no-vision          # nothing leaves this machine
doc2md report.pdf -o notes.md        # choose the file, or a folder
doc2md report.pdf --json             # one JSON result per file, for scripts
cat "$(doc2md report.pdf)"           # stdout is only the path
```

| Option | |
|---|---|
| `--no-vision` | Never send a diagram to Gemini. |
| `--vision-ok` | Approve a document with more than 20 diagrams. |
| `--max-vision N` | Describe at most N diagrams. |
| `-m`, `--model` | Use another Gemini model. |
| `--keep-page-scans` | Keep and link the image of each scanned page. |
| `-v`, `--verbose` | Show progress. |

The exit status is 1 if any file failed. The others are still converted.

**On the Mac**, drop files on `~/Applications/doc2md.app`, in the Dock or its window. Each result can be copied, dragged into a chat or opened in Finder. Settings (⌘,) save as you change them.

## Diagrams

Set `GEMINI_API_KEY` to have diagrams described. The Mac app keeps its own key in `~/.config/doc2md/env`; the command line only uses the one in your environment. Without a key, nothing is uploaded and the image stays linked. Telling a diagram from a photograph is a judgement, so use `--no-vision`, or the switch in Settings, for anything private.

A diagram costs about 2,680 tokens. Three limits apply, in the app's Settings or `~/.config/doc2md/config.json`:

| Limit | Default | When reached |
|---|---|---|
| Ask first | above 20 diagrams | The document converts and the diagrams wait for `--vision-ok`. |
| Per document | 50 diagrams | The rest stay linked. Run again to continue. |
| Per day | 250,000 tokens | The same, tomorrow. |

Descriptions are stored in `~/.config/doc2md/descriptions`. Delete the folder to forget them.

## How it compares

[MarkItDown](https://github.com/microsoft/markitdown) is lighter and reads more formats, but not scans. [Docling](https://github.com/docling-project/docling) and [Marker](https://github.com/datalab-to/marker) run their own layout models and suit formulas and large batches. doc2md needs no model download, uses the OCR already in macOS, and is strict about cost, privacy and saying what is missing.

## Built on

[pdf-inspector](https://github.com/firecrawl/pdf-inspector) (PDF text and tables), [MarkItDown](https://github.com/microsoft/markitdown) (Office, EPUB, HTML), [PyMuPDF](https://pymupdf.readthedocs.io/) (rendering, images, links), [Apple Vision](https://developer.apple.com/documentation/vision) and [Tesseract](https://github.com/tesseract-ocr/tesseract) (OCR), [Pillow](https://pillow.readthedocs.io/) and [google-genai](https://github.com/googleapis/python-genai).

doc2md is MIT. **PyMuPDF is AGPL-3.0 or commercial**, which matters if you distribute a product that includes it.

## Contributing

`python3 -m unittest discover -s tests -t .` runs in seconds and never calls the network. Thresholds and the measurements behind them are in [docs/calibration.md](docs/calibration.md).
