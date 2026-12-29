# AGENTS.md — doc2md

Converts documents to Markdown for language models. **The remote is PUBLIC**: never commit TDC data or a key.

```bash
pip3 install -e .                            # `doc2md` tracks the source
python3 -m unittest discover -s tests -t .
mac/build.sh                                 # after editing mac/* or defaults.json
open --env DOC2MD_HOME=<folder> ~/Applications/doc2md.app   # test without the real key
```

Start at `doc2md/pipeline.py`.

- **No comments.** Use a name, a type or a test. Measurements go in `docs/calibration.md`; a test holds it equal to the code.
- **Nothing is lost silently.** What was not read or described ends in `Result.warnings`.
- **Uploads are opt-in by key.** The command line never reads `~/.config/doc2md/env`. Photographs and scanned pages are never sent.
- **Front-ends read `--json`**, never the log.
- **Never sort OCR lines by position.** Apple Vision's order is already column-aware.
- **No SwiftUI `@State`:** its macro needs Xcode. View state lives in `@Observable` models.
- **Slide decks are out of scope.** Don't tune `pdf.py` for them.
