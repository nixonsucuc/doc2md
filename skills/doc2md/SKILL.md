---
name: doc2md
description: Read PDFs, scans and Office files as Markdown with the doc2md command, on this computer. Use before opening a PDF, scan, Word, PowerPoint, Excel, EPUB or saved email to read, quote, summarise or search it, or when asked for Markdown from a file. Not for a single photo or receipt, checking page layout, or editing the file.
---

# doc2md

Check that it is installed with `doc2md --help`. If it is not, ask the user before installing it: `pipx install git+https://github.com/nixonsucuc/doc2md` (Python 3.11 or newer). Reading scans outside the Mac app needs Tesseract, or `mac/build.sh` from the repository on macOS 26.

## Convert

```bash
doc2md report.pdf --no-vision --json -o <temporary folder>
```

- Always pass `--no-vision`, unless the user asks for diagrams to be described. Without it, and with an API key set, diagrams are sent to an outside service.
- `--json` prints one summary per file. `markdown` is the path of the result and `warnings` lists what could not be read.
- Leave `-o` out when the user wants to keep the file: it then goes to `~/Downloads/doc2md`.
- `--as-scan` rereads a PDF from its page images. Use it when the text comes out scrambled.
- The first scan on a Mac can take a few minutes while macOS prepares its text reader. A warning that Apple's text reader is not starting means pictures were read less well or not at all.

## Use the result

- Read the Markdown file, not the original. In a long document, search it and read only the pages you need.
- Cite pages from the marks in the text: `<!-- page 2, printed 14 -->` is the second page of the file, with 14 printed on it.
- Tell the user about every entry in `warnings` that touches your answer.
- Open the original page for any amount, name or date someone will act on, and for how a page looks. Crowded tables, old scans, formulas, forms, Arabic and Hebrew are known weak spots.
