import re
import statistics
from dataclasses import replace
from itertools import groupby

import pymupdf

from .layout import split_marker
from .words import TypedLine, Word, joined

MEANINGFUL = re.compile(r"[^\W\d_]{3}")
SYMBOL_BULLET = re.compile(r"^(?:[\uE000-\uF8FF➢✓❖■□●○◆◇►⮚➤∙]|[o§](?= ))\s*")
STYLE_MARKS = {
    pymupdf.TEXT_FONT_BOLD: "**", pymupdf.TEXT_FONT_ITALIC: "*",
    pymupdf.TEXT_FONT_BOLD | pymupdf.TEXT_FONT_ITALIC: "***",
}


def heading(lines: list[TypedLine], level: int) -> str:
    return f"{'#' * max(level, 1)} {' '.join(styled(plain(line.words)) for line in lines)}"


def plain(words: tuple[Word, ...]) -> tuple[Word, ...]:
    return tuple(replace(word, style=0) for word in words)


def paragraph(lines: list[TypedLine]) -> str:
    if all(word.style & pymupdf.TEXT_FONT_MONOSPACED for line in lines for word in line.words):
        return code(lines)
    return " ".join(filter(None, (styled(line.words) for line in lines))).replace("** **", " ").replace("* *", " ")


def items(lines: list[TypedLine], level: int) -> str:
    found: list[str] = []
    for line in lines:
        text = SYMBOL_BULLET.sub("• ", styled(line.words))
        marker, content = split_marker(text)
        if marker or not found:
            found.append(f"{'  ' * (level - 1)}{marker or '-'} {content}")
        else:
            found[-1] += f" {text}"
    return "\n".join(found)


def styled(words: tuple[Word, ...]) -> str:
    text = ""
    before = None
    for (style, url), group in groupby(words, key=lambda word: (word.style & ~pymupdf.TEXT_FONT_MONOSPACED, word.url)):
        run = list(group)
        content = joined(run)
        mark = STYLE_MARKS.get(style, "") if MEANINGFUL.search(content) else ""
        linked = f"[{content}]({url})" if url and url not in content else content
        text += (" " if before and joined([before, run[0]]) != before.text + run[0].text else "") + f"{mark}{linked}{mark}"
        before = run[-1]
    return text


def code(lines: list[TypedLine]) -> str:
    letter = statistics.median((word.end - word.start) / len(word.text) for line in lines for word in line.words)
    left = min(line.words[0].start for line in lines)
    drawn = []
    for line in lines:
        text = ""
        for word in line.words:
            text = text.ljust(max(round((word.start - left) / letter), len(text) + bool(text))) + word.text
        drawn.append(text)
    return "\n".join(["```", *drawn, "```"])
