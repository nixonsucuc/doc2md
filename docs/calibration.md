# Calibration

Every threshold in the code, its value, and what it was measured against. `tests/test_calibration.py` fails when a value here and the code disagree, so change both together, with the new measurement.

The original corpus was 15 private samples (5 photographs, 5 diagrams, 3 scanned documents, 2 logos) plus scanned books. It is no longer on disk. Recalibrating means collecting a new one.

## Is this image worth reading? (`classify.py`)

Colours are counted on a nearest-neighbour downsample. Smooth resampling invents colours: a two-tone logo measured 225 that way and 2 this way.

| Constant | Value | Evidence |
|---|---|---|
| `MIN_SIDE` | 50 | Smaller images are icons and bullets. |
| `LINE_ART_MAX_COLORS` | 64 | Real diagrams are screenshots with 433–2,599 colours. Below 64 is a logo, a rule or an image of text. |
| `LINE_ART_MIN_EDGES` | 0.02 | Flatter line art may be decoration. It is read, and dropped only if OCR finds nothing. |
| `LOGO_MAX_SHORT_SIDE` | 200 | Small, compact line art is a logo. |
| `LOGO_MAX_ASPECT` | 3.0 | Longer shapes are strips of text. |
| `PHOTO_MIN_COLORS` | 280 | Every photograph exceeded it. |
| `PHOTO_MIN_SPREAD` | 60 | Grey spread of busy photographs. Diagrams and scans measured 25–67, so edges must agree. |
| `PHOTO_MIN_EDGES` | 0.05 | See above. |
| `PHOTO_MAX_EDGES` | 0.06 | Keeps dark, dense newspaper scans out of the smooth-photo rule. |
| `PHOTO_MAX_PAPER` | 0.05 | Near-white share: photographs 0.0–6.2%, documents 9.8–84.5%. |
| `PHOTO_MAX_DOMINANT_TONE` | 0.35 | Share on one tone: photographs 3–34%, documents 77–81%. Catches grey paper, which has no white. |
| `PAPER_LUMINANCE` | 235 | Counts as white paper. |
| `TONE_HALFWIDTH` | 12 | Counts as the same tone. |

Calling a photo "text" wastes one OCR call. Calling a page "photo" loses its text. Ties go to text.

## Did OCR capture it, or is it a diagram? (`classify.py`)

Pixels cannot separate a screenshotted diagram from a scanned page: colours, spread and edges all overlap. The shape of the OCR output can. Both signals must agree before anything is uploaded.

| Constant | Value | Evidence |
|---|---|---|
| `DIAGRAM_MAX_EDGES` | 0.06 | Diagrams 0.017–0.041, scanned pages 0.044–0.084. |
| `DIAGRAM_MIN_LABELS` | 4 | Fewer loose lines leave no structure to describe. |
| `DIAGRAM_MAX_WORDS_PER_LINE` | 8.0 | Mean words per line: prose 12.5, diagrams 1.8–5.1. Lines are weighted by their length, so a page of prose with short author lines still reads as prose. |

Lines inside a recognised table do not count as labels, so a table is never sent to the vision model just for being a table. Narrow columns of prose (about 5 words a line) still read as labels.

## Is this PDF page drawn as a diagram? (`pdf.py`)

| Constant | Value | Evidence |
|---|---|---|
| `DIAGRAM_MIN_DRAWINGS` | 20 | Vector roadmap 49 drawings; ordinary brochures 13 and 5. |
| `DIAGRAM_MIN_LINES` | 8 | Fewer lines cannot be scrambled. |
| `DIAGRAM_MAX_LINE_LENGTH` | 20.0 | Roadmap 12.8 characters a line; brochures 28.7 and 43.5. Lines inside a table do not count: ruled financial tables measured below 20 on 14 of 66 pages of one report. |
| `DIAGRAM_MAX_IMAGES` | 2 | Brochures hold 6 to 8. |

## Reading a PDF page (`pdf.py`, `regions.py`, `words.py`, `tables.py`)

PyMuPDF's layout model finds the regions, their order and the grid of each table. doc2md builds the text itself, from letters, and gives every word to exactly one region. PyMuPDF's own writer crops text by region: on RFC 9110 it repeated a sentence several times where regions overlap, dropped lines outside any region, and split words at column edges (`BL|EU`).

Measured on 23 public PDFs, 965 pages (29 December 2026, PyMuPDF 2.3, pypdfium2 5.16.1).

| Constant | Value | Evidence |
|---|---|---|
| `ORIGINAL_MIN_COVER` | 0.9 | A picture region that is this much one image keeps the image's own file. Enlarging a photograph to 200 dpi cut its edge density from 0.066 to 0.035, enough to stop it reading as a photograph. |
| `PICTURE_MIN_SIDE` | 18.0 | Points; 50 pixels at 200 dpi, the size of an icon. |
| `BACKGROUND_MIN_COVER` | 0.9 | An image this large behind typed text is the paper, not a figure. |
| `SIDEWAYS_MIN_SHARE` | 0.8 | Share of letters set sideways that turns the page. |
| `REDACTION_INSET` | 0.3 | Of the text's height. Without it, erasing an unseen line also erased a visible line 11 points below. |
| `CONTRAST_MAX_LONG_SIDE` | 2600 | Pixels. A 60,000-point page cannot be drawn at full size. |
| `GARBLED_MIN_SHARE` | 0.05 | Share of letters the font cannot name, leader dots aside. A Treasury statement with every table digit swapped measured 8.6%; an earlier paper 71%. |
| `STAMP_MAX_WORDS` | 30 | A page-wide image with no more typed words than this is a scan with a stamp on it. |
| `DRAWN_MAX_IMAGE_COVER` | 0.5 | A chart less covered by images than this keeps its typed labels; text recognition turned 7,160.0 into 7.160.0. |
| `HEADING_MIN_SHARE` | 0.04 | A heading size used by fewer than this share of a document's headings takes the level of the nearest common size. Without it, a 303-page report put its chart titles at level 6. |
| `DEEPEST_HEADING` | 6 | Markdown has no seventh level. |
| `HIDDEN_MIN_WHITENESS` | 0.95 | Print-shop notes in a government report are pure white. |
| `HIDDEN_MAX_CONTRAST` | 8 | Grey levels between the lightest and darkest point behind white text. White text on a coloured band is visible and stays. |
| `WORD_GAP` | 0.15 | Space between letters, in letter sizes, that ends a word. |
| `SAME_BASELINE` | 0.3 | Pieces on one line, in letter sizes. |
| `RAISED_MIN_LIFT` | 0.2 | Footnote marks sit about a third of a letter higher. |
| `RAISED_MAX_LIFT` | 0.55 | Lines of text are at least a full letter apart. |
| `RAISED_TOUCHING_LIFT` | 0.9 | The cents on a price tag, `$49⁹⁹`, sit higher than a footnote mark but touch the price. |
| `RAISED_MAX_SIZE` | 0.75 | Marks are about 0.6 to 0.7 of the text beside them. |
| `BOUNDARY_TOLERANCE` | 1.0 | Points a word may cross a column edge before the edge counts as cutting it. |
| `TIGHT_GAP` | 0.24 | In `2.3 · 10¹⁹` the gaps are about 0.2. A column edge there is a mistake. |
| `PHRASE_GAP` | 0.6 | Words closer than this are one phrase. |

**Second reading.** PDFium reads the same page independently, and any number found by only one of them puts the page in a warning. Numbers inside a chart may be glued together along an axis; those are matched against neighbouring labels. It cannot catch a number that both read the same way but the table model puts in the wrong cell.

## Rendering scans (`pdf.py`)

| Constant | Value | Evidence |
|---|---|---|
| `RENDER_DPI` | 200 | Tesseract fails below about 150 and only slows above 300. |
| `RENDER_MAX_LONG_SIDE` | 2600 | A 20×33 inch page box rendered to 27 megapixels. Capped, OCR found 1,411 characters against 1,415. |
| `RENDER_QUALITY` | 85 | 0.37 MB a page against 5.9 MB as PNG. |

## Rebuilding layout from OCR lines (`layout.py`)

| Constant | Value | Evidence |
|---|---|---|
| `PARAGRAPH_GAP` | 1.4 | Lines in a paragraph sit at 1.00–1.15× the pitch, paragraph breaks at 1.5×, sections at 3–4×. |
| `HEADING_HEIGHT` | 1.3 | Box height of plain body text already varies 0.89–1.22× by which letters are on the line. A title set apart above a full line of text may instead reach 1.3× in letter size, √(height × width per character): on a three-page synthetic scan titles measured 1.18–1.22× by height but 1.41–1.43× by letter size. |
| `HEADING_MAX_WORDS` | 8 | Longer lines are sentences. |
| `HEADING_MAX_WIDTH` | 0.8 | Full-width lines are prose whatever their size. The line under a title must be wider than this, which keeps out most chart labels. |
| `COLUMN_JUMP` | 0.05 | A jump back up the page is a new column. |
| `INDENT` | 0.015 | Body lines sit within 0.003 of each other; paragraph openings about 0.027 further right. |
| `SAME_ROW` | 0.5 | Two boxes within half a line height are one line the engine split. |
| `MAX_PITCH_IN_LINE_HEIGHTS` | 4.0 | Larger drops are section gaps and would skew the pitch. |
| `USUAL_PITCH_IN_LINE_HEIGHTS` | 1.5 | Body text: pitch 0.020, height 0.013. |
| `COMPOUND_PART_MIN_LENGTH` | 4 | Shorter parts ("in-", "con-") are usually syllables. |

Findings that cost time to learn:

- **Never sort lines by position.** Apple Vision already reads column by column. Sorting interleaves the columns.
- **Type size does not find headings on scans.** By box height, the largest heading on a page ranked 23rd of 72, because capitals have no descenders. Width per character worked on clean pages and promoted eleven lines of noise on a newspaper clipping. Isolation, width and wording do the work; size only supports them.
- **Weigh lines by their characters on short pages.** With five lines on a page, the plain median width was the title itself (0.25 against 0.55–0.62 for the body), so the title counted as full width and the running head (0.18) as body text.
- **Letter size needs the text below it.** On 38 public PDFs, 35 of them also read entirely as scans, letter size and space alone also promoted `MatMul`, `You` and `35b`. Requiring a full line underneath removed them. One word of a rotated figure (`my`) still passes.
- **Known miss:** a title-case heading at body size (`Attitudes of the Head`) stays plain text. A missing heading costs less than a wrong one.

## Running headers and page numbers (`furniture.py`)

| Constant | Value | Evidence |
|---|---|---|
| `EDGE_BAND` | 0.08 | Top and bottom share of the page where headers live. |
| `MAX_WIDTH` | 0.7 | Headers ran 0.20× the median line width; body text 1.00×. Weighed by characters, the running head on a scan of five lines a page is 0.32×. |
| `SENTENCE_MIN_WORDS` | 5 | A repeated full sentence, such as a legal notice, stays on the first page that has it. |
| `MIN_PAGES` | 3 | On a 28-page sample the title repeated on 24 pages but the chapter author on only 8. |

A number that stays the same on every page, such as the year in `ANNUAL REVIEW 2025`, is not a page number. Each repeated line is counted on its own.

Repetition is the only evidence. By position alone, a real heading (`MAKE YOU LAUGH`) looked like a page number.

## OCR engines (`ocr.py`)

| Constant | Value | Evidence |
|---|---|---|
| `TESSERACT_MIN_SHORT_SIDE` | 1000 | A 604×401 clipping gave 0 characters, and 1,120 when doubled. |
| `TESSERACT_MAX_UPSCALE` | 3 | Bounds the cost. |
| `APPLE_VISION_USUAL_WAIT` | 10 | Seconds to the first page of text. Usual: 0.5–0.8 for a 1700×2200 page, 2.1 for 8500×8800. The first run of a new helper, four times: 62 to 79, and about 210 on a busy 8 GB Mac (29 December 2026, macOS 27.3). |
| `APPLE_VISION_REST` | 600 | Seconds without trying a reader that did not start. A failed start took 51 to 56 seconds in six timed runs, and macOS logged the same error over more than five hours (29 December 2026, macOS 27.3). |

The first run of a new helper is slow because macOS prepares its text reader for that program. All of that wait falls before the first page comes back, even when that page is blank, so silence before any output is the signal. When that silence ends without a page, the reader did not start. Every image in the process fails with it, and so does a 12-line program that only calls Apple Vision. The 300-second limit on a batch starts only once the first page is back.

Twelve synthetic pages, each a ruled 12×4 table of short words and codes, 576 cells (28 December 2026, macOS 27.3):

| Engine | Cells exactly right |
|---|---|
| Apple Vision text recogniser alone | 558 |
| Apple Vision document recogniser alone | 551 |
| Text recogniser for characters, document recogniser for the grid, Cyrillic lookalikes folded | 575 |
| Tesseract | 233, with no table structure |

## Choosing a vision model (`vision.py`)

Four generated diagrams, 16 boxes and 18 to 23 arrows each, 81 arrows a round (28 December 2026, free tier, thinking level `high`):

| Model | Arrows found | Wrong | Tokens each | Seconds each |
|---|---|---|---|---|
| `gemini-flash-lite-latest`, 3 rounds | 240 of 243 | 3 | 5,400–8,700 | 9–49 |
| `gemini-helium`, 1 round with an earlier prompt | 81 of 81 | 0 | 3,000–4,200 | 8–97 |
| `gemini-helium`, 1 round | 43 of 43 | 0 | 3,300–3,500 | 12–44, and two of four gave no answer in four minutes |

With the earlier prompt and its own default thinking level, Flash-Lite found 77 of 81 and got 8 wrong, so doc2md always asks for `high`. Every current Gemini model accepts that level.

The default is a name Google moves to each new release, so it does not go out of date. Requests go through Google's OpenAI-style address, checked on 29 December 2026 with a drawn chart: 17 of 17 arrows, none wrong, 4,912 tokens. Its answer repeats the moving name rather than the release behind it; OpenRouter names the exact release: `~google/gemini-helium-latest` answered as `google/gemini-helium`, also 17 of 17, 2,459 tokens, about one US cent. `gemini-helium` is the more accurate choice when a wait is fine.

Simple charts cost about 2,000 tokens and dense diagrams 5,000 or more. The estimate shown before sending starts at 4,500 and then follows what your diagrams cost.

## Text

| Constant | Value | Evidence |
|---|---|---|
| `CHARACTERS_PER_TOKEN` | 3.6 | Gemini's own counter: an English novel 3.57, a Spanish novel 3.58, a paper with tables 3.66. A small spreadsheet, 2.61, runs longer than the estimate says. |
| `WESTERN_MAX_ACCENTED` | 0.3 | Share of bytes above 127 in text that is not UTF-8: Spanish 19%, French 23%; Russian 64%, Japanese and Chinese 71%, Greek 77%. |
