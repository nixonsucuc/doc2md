# AGENTS.md — doc2md

Converts documents to LLM-ready Markdown. One file, `doc2md.py`: a 6-step pipeline driven by `convert_document()` — route & extract, images, classify, OCR, vision, assemble — with `# ── Name ──` banner comments to navigate. **The remote is PUBLIC**: only this repo's own work gets committed, never TDC data or a key.

## Commands

```bash
pip3 install -e .                                  # editable install; `doc2md` on PATH tracks the source
python3 -m unittest discover -s tests -t .         # stdlib unittest, not pytest — no new dep
doc2md report.pdf --no-vision --verbose            # local only, per-image decisions
./droplet/build.sh                                 # rebuild the .app after editing droplet/*
```

Tests always mock Gemini. Tests needing `tesseract` skip when it's absent.

## Traps

- **`ocr_text` stays flat, one line per OCR line.** `apply_layout` writes reflowed output to `ocr_markdown` instead. The vision-escalation heuristics are tuned on the flat shape, so reflowing first makes every page look like prose and silently disables escalation. Never re-sort Apple Vision's reading order; it's already column-aware.
- **Diagram pages replace their text; they don't add to it.** `find_diagram_pages` marks vector-diagram pages `semantic` with `replaces_page_text=True`, because their coordinate-order text is scrambled.
- **doc2md exits 0 even on files it couldn't read.** The GUI front-ends infer success from the `Saved:` line. Keep that line stable.
- **GUI front-ends have no shell PATH or `.zshrc`.** They locate the binary via pip/pipx paths, re-add `/opt/homebrew/bin` for tesseract, and read the API key from `~/.config/doc2md/env`.
- **Vision spend is budgeted** in `~/.config/doc2md/usage.json` (warn threshold, per-document hard cap, daily budget). Estimate and print before spending. With `--no-vision`, semantic images become warnings, never silent drops.
- **Same-stem outputs:** each document gets `~/Downloads/doc2md/<stem>/`. A different type with the same stem gets `-ext`, tracked by a `.doc2md-source` marker so re-converting the same file overwrites in place.
- **Before changing any threshold constant**, read the measurements in [MIGRATION.md](MIGRATION.md).
