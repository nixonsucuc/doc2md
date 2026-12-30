# doc2md

**Turn documents and scans into clean Markdown for ChatGPT, Claude or your notes.**

doc2md is a free, open-source Mac app and command-line tool that keeps structure, tables and page numbers intact. It runs on your Mac with no Python and no AI models to download. When it knows it could not read something, it says so inside the file.

<img src="docs/app.png" width="520" alt="The doc2md window listing a scanned report, a spreadsheet and an email, each converted and ready to copy">

## What you get

**Scanned tables come back as tables.** In a test on a 3-page scan, all 108 table cells landed in the right place. MarkItDown returned an empty file without a warning. macOS's basic text reader found the words, but lost which figure belonged to which row.

**Structure survives.** On a 15-page research paper, doc2md kept 25 of 26 headings and all 17 web links, along with its figures. MarkItDown kept no headings, pictures or links on the same paper. Highlights and notes from PDFs stay too.

**You can cite every page.** PDFs of two pages or more mark where each page starts, including the page number printed on the paper when there is one. Presentations mark each slide. Repeated running headers and footers are removed.

**Gaps are named.** Unread pages, skipped diagrams, invisible text, Excel charts, uncalculated formulas, and unreadable files inside folders, emails or ZIP archives are named at the end of the file. A second reader checks the numbers on every PDF page, and pages where the two disagree are named too.

Here is how the output looks, with a page mark, a table, a PDF highlight and a named gap:

```markdown
<!-- page 2, printed 14 -->

## Operating summary

| Division | 2024 | 2025 |
| --- | --- | --- |
| North | 418,200 | 462,900 |
| South | 305,100 | 331,400 |

**Reader's notes:**

- Highlighted: “462,900” Note: Check against final audit

<!-- doc2md: 1 diagram not described: no Google API key is set; add one in Settings or set GEMINI_API_KEY -->
```

**Private by design.** Documents are read on your Mac, scans included. Nothing is sent anywhere unless you choose an AI service to describe diagrams. Then only images that look like diagrams go to it, and it can be Google, OpenRouter or a model on your own Mac. Pictures pasted into a PDF stay on your Mac unless you allow them in Settings, because one could be a receipt or a form. Pictures stay in place, with any text inside them quoted below.

**Reads what people actually have.** PDF (including highlights and notes), scans, photos including HEIC, Word old and new (`.docx`, `.doc`, `.rtf`, `.odt`), PowerPoint (`.pptx`), Excel (`.xlsx`, `.xlsm`), CSV and TSV, email with its attachments (`.eml`, `.msg`), EPUB, web pages (`.html`, `.htm`, `.webarchive`), plain text, Markdown, JSON, XML, `.ipynb`, ZIP archives and whole folders.

## What to expect

doc2md is for everyday reading: articles, reports, invoices, notes and mail you want an AI or your notes app to understand. For a document where every figure matters, check the numbers against the original, or give the original file to a full AI model.

These are the known weak spots:

- **Crowded tables.** In dense statistical tables, neighbouring rows or columns can merge. doc2md warns when a cell holds several numbers, but it cannot catch every case.
- **Old or dense scans.** Small print and poor scans can come out garbled.
- **Formulas** are kept as pictures or plain text.
- **Arabic and Hebrew** sentences can come out in the wrong order.
- **Forms and multi-column CVs** can mix their columns.

## Install

### Mac app

It needs macOS 26 on Apple silicon. There is no Python to install and no AI model to download. Paste this into Terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/nixonsucuc/doc2md/main/install.sh | bash
```

[The script](install.sh) downloads the latest release, checks it and puts `doc2md.app` in Applications. It opens without a warning. Run it again to update.

**Without Terminal:** download the 70 MB disk image from the [Releases](https://github.com/nixonsucuc/doc2md/releases) page and drag `doc2md.app` to Applications. Apple has not notarised the app, so macOS will say it was not opened. Click **Done**, then go to **System Settings > Privacy & Security > Open Anyway**. You only do this once.

**With Homebrew:** `brew install --cask nixonsucuc/tap/doc2md`. The same warning applies.

### Command line and building from source

You need Python 3.11 or newer. For the command line alone, on any system:

```bash
pipx install git+https://github.com/nixonsucuc/doc2md
```

On macOS 26 with Apple's Command Line Tools, `mac/build.sh` builds `doc2md.app` into `~/Applications` and installs the Apple Vision helper:

```bash
git clone https://github.com/nixonsucuc/doc2md && cd doc2md
pip3 install -e .
mac/build.sh        # puts doc2md.app in ~/Applications
```

On Linux, Windows or older macOS, skip the last line and use the command line. Add `tesseract` to read scanned text (not scanned tables). Formats that rely on macOS tools (`.doc`, `.rtf`, `.odt`, `.webarchive`, `.heic` and `.heif`) require macOS.

## Use

### The Mac app

There are three ways to convert files:

- Right-click any file or folder in Finder and choose **Convert to Markdown**, or select text in another app and choose **Copy as Markdown** from Services.
- Open doc2md and choose files (`⌘O`) or convert from the clipboard (`⌘N` or `⌘V`).
- Drop files or folders onto the app icon or window.

Each document gets its own folder in `~/Downloads/doc2md`. From the app window you can copy the Markdown, copy all converted files together, press Space to preview, drag a row into a chat or show the file in Finder. If a PDF's embedded text comes out scrambled, right-click the row and choose **Text Looks Wrong? Read as Scan**. Settings (`⌘,`) save automatically.

### The command line

```bash
doc2md report.pdf notes.docx         # one folder each in ~/Downloads/doc2md
doc2md scan.pdf --no-vision          # keep everything on your machine
doc2md report.pdf -o notes.md        # choose a file or folder
doc2md report.pdf --json             # one JSON summary per file
cat "$(doc2md report.pdf)"           # stdout prints only the Markdown file path
```

| Option | What it does |
|---|---|
| `--no-vision` | Skip diagram descriptions so nothing leaves this machine. |
| `--vision-ok` | Describe over 20 diagrams without pausing. |
| `--max-vision N` | Describe at most N diagrams per document. |
| `--service` | Choose who describes diagrams: `google`, `openrouter` or an address. |
| `-m`, `--model` | Pick another model. |
| `--as-scan` | Read every PDF page as an image, for files whose text comes out scrambled. |
| `--keep-page-scans` | Save and link scanned page images. |
| `--progress` | For scripts: also print a JSON line when macOS starts and stops preparing its text reader. |
| `-v`, `--verbose` | Show progress. |

Exit status is 1 if any file fails; the rest still convert.

### In Claude Code, Codex and other agents

```bash
npx skills add nixonsucuc/doc2md
```

This teaches your coding agent to read PDFs, scans and Office files through doc2md, which it needs installed first.

The first scan can take a few minutes while macOS prepares its text reader. doc2md says so while you wait. Later scans start in about a second. If the reader does not start, doc2md uses Tesseract when it is installed, says so in the file, and leaves Apple's reader alone for 10 minutes. PDFs take about a fifth of a second per page.

## Diagram descriptions

Add a key from [Google](https://aistudio.google.com/apikey) or [OpenRouter](https://openrouter.ai/settings/keys) and doc2md describes diagrams in words. Each description is saved for next time. You can also give it the address of any service that accepts OpenAI-style requests, including a model running on your own Mac, so nothing leaves it.

| Service | On the command line | Key |
|---|---|---|
| Google (default) | nothing to add | `GEMINI_API_KEY` |
| OpenRouter | `--service openrouter` | `OPENROUTER_API_KEY` |
| Ollama, LM Studio or another | `--service http://localhost:11434/v1 -m <model>` | `DOC2MD_API_KEY`, if it needs one |

The Mac app keeps keys in `~/.config/doc2md/env`. The command line reads only your environment. Without a key, nothing uploads and diagrams stay linked as images. Use `--no-vision` or Settings for private files, since telling a diagram from a photo is a judgment call. To describe pictures pasted into PDFs too, turn that on in Settings or set `send_pasted_pictures` to `true` in `~/.config/doc2md/config.json`. Google's free tier may use what you send to improve its products. OpenRouter is asked to use only providers that do not keep it.

The recommended models are names that move to each new release: `gemini-flash-lite-latest` on Google, `~google/gemini-helium-latest` on OpenRouter. On dense diagrams the Google default got about 1 arrow in 100 wrong. Other models work, but have not been measured.

Simple charts cost about 2,000 tokens and dense diagrams 5,000 or more; the estimate learns from real use. Limits live in Settings or `~/.config/doc2md/config.json`:

| Limit | Default | When reached |
|---|---|---|
| Ask first | above 20 diagrams | Markdown file saves; diagrams wait for `--vision-ok` or your click. |
| Document limit | 50 diagrams | Rest stay linked. Run again to continue. |
| Daily limit | 250,000 tokens | Rest stay linked until tomorrow. |

Descriptions are kept in `~/.config/doc2md/descriptions`. Delete the folder to clear them.

## How it compares

<img src="docs/comparison.svg" width="822" alt="Comparison table of doc2md, Markedly, File2Text, MarkItDown, Docling and Marker across Mac app setup, scanned pages and tables, formulas, audio or video, page markers, printed page numbers, diagram descriptions and named gaps">

[Docling](https://github.com/docling-project/docling) and [Marker](https://github.com/datalab-to/marker) are the better choice for formulas and very large batches. They run from a terminal or your own code and download layout models first. A simple typed document can be handled by smaller apps. [MarkItDown](https://github.com/microsoft/markitdown) covers more formats, including audio and video, and needs an external service or add-on for scanned pages.

doc2md is for everyday documents and scans on a Mac. You get tables, headings, page numbers and an honest note for any gap, with no pipeline to set up.

## Built on

[PyMuPDF](https://github.com/pymupdf/PyMuPDF), [MarkItDown](https://github.com/microsoft/markitdown), [PDFium](https://pdfium.googlesource.com/pdfium/) through [pypdfium2](https://github.com/pypdfium2-team/pypdfium2), [Apple Vision](https://developer.apple.com/documentation/vision), [Tesseract](https://github.com/tesseract-ocr/tesseract) and [Pillow](https://pillow.readthedocs.io/). `mac/build.sh --standalone` packages an Apple silicon app that needs no Python.

doc2md's own code is under the MIT licence. The Mac app also contains PyMuPDF and MuPDF, so the app as a whole is distributed under the [GNU AGPL 3.0](https://www.gnu.org/licenses/agpl-3.0.html). Links to the exact source are in `Contents/Resources/licenses/SOURCE.txt` inside the app.

## Contributing

doc2md is fully open source, and contributions are welcome: bug reports, a file that converts badly, better wording or a whole new platform.

**A Windows version would be great.** The command line is plain Python, but it has not been tested on Windows, and it needs an app and a built-in text reader there. If you want to take it on, start with [this issue](https://github.com/nixonsucuc/doc2md/issues/6).

Opened a pull request and want me to look? Mention [@NixonSucuc](https://x.com/NixonSucuc) on X.

To set up, run `pip3 install -e .`, then `python3 -m unittest discover -s tests -t .` for the tests, which take seconds and make no network calls. Two house rules: no code comments, and anything doc2md knows it could not read must be named in the file. Thresholds and measurements live in [docs/calibration.md](docs/calibration.md).
