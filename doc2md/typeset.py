import re
import statistics
from dataclasses import replace
from itertools import groupby

import pymupdf

from .layout import split_marker
from .words import WORD_GAP, TypedLine, Word, joined

MEANINGFUL = re.compile(r"[^\W\d_]{3}")
SYMBOL_BULLET = re.compile(r"^(?:[\uE000-\uF8FF➢✓❖■□●○◆◇►⮚➤∙]|[o§](?= ))\s*")
STYLE_MARKS = {
    pymupdf.TEXT_FONT_BOLD: "**", pymupdf.TEXT_FONT_ITALIC: "*",
    pymupdf.TEXT_FONT_BOLD | pymupdf.TEXT_FONT_ITALIC: "***",
}


def heading(lines: list[TypedLine], level: int) -> str:
    return f"{'#' * level} {styled(plain(all_words(lines)))}"


def all_words(lines: list[TypedLine]) -> list[Word]:
    return [word for line in lines for word in line.words]


def plain(words: list[Word]) -> list[Word]:
    return [replace(word, style=0) for word in words]


def paragraph(lines: list[TypedLine]) -> str:
    words = all_words(lines)
    return code(lines) if all(word.style & pymupdf.TEXT_FONT_MONOSPACED for word in words) else styled(words)


def items(lines: list[TypedLine], level: int) -> str:
    found: list[tuple[str, list[Word]]] = []
    for line in lines:
        marker, _ = split_marker(SYMBOL_BULLET.sub("• ", line.text))
        if marker:
            found.append((marker, without_marker(line.words)))
        elif found:
            found[-1][1].extend(line.words)
        else:
            found.append(("-", list(line.words)))
    return "\n".join(f"{'  ' * (level - 1)}{marker} {styled(words)}" for marker, words in found)


def without_marker(words: tuple[Word, ...]) -> list[Word]:
    return list(words[1:]) if len(words) > 1 else []


def styled(words: list[Word]) -> str:
    text = ""
    before = None
    for (style, url), group in groupby(words, key=lambda word: (word.style & ~pymupdf.TEXT_FONT_MONOSPACED, word.url)):
        run = list(group)
        content = joined(run)
        mark = STYLE_MARKS.get(style, "") if MEANINGFUL.search(content) else ""
        linked = f"[{content}]({url})" if url and url not in content else content
        text += (" " if before and run[0].gap(before) > WORD_GAP else "") + f"{mark}{linked}{mark}"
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
