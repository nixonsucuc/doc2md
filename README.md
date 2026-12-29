# doc2md

**Drag a document onto the doc2md icon. Find it as Markdown in Downloads.**

That is all there is to think about: no command to remember, no layout model to download, no settings to choose first. The result is ready to give to a language model.

<img src="docs/app.png" width="520" alt="The doc2md window listing a scanned report, a presentation and a book, each converted and ready to copy">

- **Scans work too.** Scanned pages come back as real paragraphs, headings, lists and tables.
- **You can cite it.** PDFs of two pages or more mark each page with `<!-- page 12, printed 48 -->`, including the printed number when there is one. Running headers are gone.
- **Pictures stay in place,** with any text in them quoted below. Gemini can describe diagrams in words; each description is kept for next time.
- **It tells you what it missed.** Unread pages, skipped diagrams and failed ZIP entries are named at the end of the file.
- **Documents are read on your machine.** Only images that look like diagrams can go to Gemini, and only if you add a key.

Reads PDF, DOCX, PPTX, EPUB, HTML, CSV, TXT, Markdown, JSON, XML, `.ipynb`, `.eml`, `.msg`, ZIP and images.

## Install

The Mac app needs macOS 26 or newer, Python 3.11 or newer and Apple's Command Line Tools:

```bash
git clone https://github.com/nixonsucuc/doc2md && cd doc2md
pip3 install -e .
mac/build.sh        # puts doc2md.app in ~/Applications
```

Keep the icon in your Dock or Finder sidebar and drop files on it. Each one gets a folder in `~/Downloads/doc2md`.

On other systems, skip the last line and use the command line. Add `tesseract` to read scanned text (not scanned tables).

## Use

**The app:** drop files on the icon or the window. Then copy the Markdown, drag the file into a chat, or show it in Finder. Settings (⌘,) save automatically.

**The command line** does the same:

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

[Docling](https://github.com/docling-project/docling) and [Marker](https://github.com/datalab-to/marker) are the better choice for formulas and large batches. You run them from a terminal or your own code, and they download layout models first. doc2md is for the other case: you have a file, you want the Markdown, and you do not want to think about the tool. [MarkItDown](https://github.com/microsoft/markitdown) reads more formats, but not scans.

## Built on

[pdf-inspector](https://github.com/firecrawl/pdf-inspector), [MarkItDown](https://github.com/microsoft/markitdown), [PDFium](https://pdfium.googlesource.com/pdfium/) through [pypdfium2](https://github.com/pypdfium2-team/pypdfium2), [Apple Vision](https://developer.apple.com/documentation/vision), [Tesseract](https://github.com/tesseract-ocr/tesseract), [Pillow](https://pillow.readthedocs.io/) and [google-genai](https://github.com/googleapis/python-genai). MIT licensed. `mac/build.sh --standalone` packages an app for Apple silicon that needs no Python.

## Contributing

Install with `pip3 install -e ".[test]"`; `python3 -m unittest discover -s tests -t .` then runs in seconds with no network calls. Thresholds and measurements live in [docs/calibration.md](docs/calibration.md).
