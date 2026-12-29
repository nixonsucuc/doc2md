# AGENTS.md — doc2md

Converts documents to Markdown for language models. **The remote is PUBLIC**: only this repo's own work gets committed, never TDC data or a key.

```bash
pip3 install -e .                                  # `doc2md` on PATH tracks the source
python3 -m unittest discover -s tests -t .         # stdlib unittest, no new dependency
mac/build.sh                                       # after editing mac/* or defaults.json
doc2md report.pdf --no-vision -v                   # local only
```

`doc2md/pipeline.py` is the whole story: `sources` reads a document into `model.Document`, `classify` and `ocr` read its images, `vision` describes diagrams, `furniture` and `assemble` write the Markdown.

## Rules

- **No comments.** Say it with a name, a type or a test. Measurements go in `docs/calibration.md`, which a test holds equal to the code.
- **Nothing is lost silently.** Whatever could not be read or described ends in `Result.warnings`.
- **Uploads are opt-in by key.** The command line never reads `~/.config/doc2md/env`; only the Mac app does. Photographs and scanned pages are never sent.
- **Front-ends read `--json`**, never the log.
- **Never sort OCR lines by position.** Apple Vision's order is already column-aware.
- **Slide decks are out of scope.** Don't tune the diagram thresholds in `pdf.py` for them.
