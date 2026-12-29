from html import escape
from pathlib import Path

YES, PARTLY, NOT_LISTED = "yes", "partly", "not listed"
TOOLS = ("doc2md", "Markedly", "File2Text", "MarkItDown", "Docling", "Marker")
GROUPS = {
    "Using it": {
        "Mac app, no Terminal": (YES, YES, YES, NOT_LISTED, NOT_LISTED, PARTLY),
        "Right-click in Finder": (YES, YES, PARTLY, NOT_LISTED, NOT_LISTED, NOT_LISTED),
        "No AI models to download": (YES, YES, YES, YES, NOT_LISTED, NOT_LISTED),
        "Free, without limits": (YES, YES, PARTLY, YES, YES, PARTLY),
    },
    "Reading": {
        "Scanned pages": (YES, PARTLY, YES, PARTLY, YES, YES),
        "Tables on scanned pages": (YES, NOT_LISTED, NOT_LISTED, PARTLY, YES, YES),
        "Formulas as LaTeX": (NOT_LISTED, NOT_LISTED, NOT_LISTED, PARTLY, PARTLY, YES),
        "Audio or video": (NOT_LISTED, NOT_LISTED, NOT_LISTED, PARTLY, PARTLY, NOT_LISTED),
    },
    "Giving it to an AI": {
        "Marks where each page starts": (YES, NOT_LISTED, NOT_LISTED, PARTLY, PARTLY, PARTLY),
        "Keeps the printed page number": (YES, NOT_LISTED, NOT_LISTED, NOT_LISTED, NOT_LISTED, NOT_LISTED),
        "Describes diagrams in words": (PARTLY, NOT_LISTED, NOT_LISTED, PARTLY, PARTLY, PARTLY),
        "Names what it missed, in the file": (YES, NOT_LISTED, NOT_LISTED, NOT_LISTED, PARTLY, NOT_LISTED),
    },
}

LABEL, COLUMN, ROW, GROUP, TOP = 270, 92, 34, 44, 44
WIDTH = LABEL + COLUMN * len(TOOLS)
STYLE = """
text{font:14px -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;fill:#191919}
.group{font-weight:600}.tool{text-anchor:middle;fill:#666}.ours{font-weight:600;fill:#191919}.note{font-size:12px;fill:#666}
.paper{fill:#fff}.band{fill:#257de0;opacity:.09}.rule{stroke:#8884;stroke-width:1}.mark{fill:#666;stroke:#666}.mine{fill:#257de0;stroke:#257de0}
.ring{fill:none;stroke-width:1.5}.none{stroke:#8888;stroke-width:1.5}
@media(prefers-color-scheme:dark){text,.ours{fill:#efefef}.tool,.note{fill:#9c9c9c}.mark{fill:#9c9c9c;stroke:#9c9c9c}
.mine{fill:#338ced;stroke:#338ced}.band{fill:#338ced;opacity:.16}.ring{fill:none}.paper{fill:#0d1117}}
"""


def mark(state: str, x: float, y: float, owner: str) -> str:
    if state == NOT_LISTED:
        return f'<path class="none" d="M{x - 5} {y}h10"/>'
    if state == YES:
        return f'<circle class="{owner}" cx="{x}" cy="{y}" r="7"/>'
    return (
        f'<circle class="{owner} ring" cx="{x}" cy="{y}" r="6.25"/>'
        f'<path class="{owner}" stroke="none" d="M{x} {y - 6.25}a6.25 6.25 0 0 0 0 12.5z"/>'
    )


def draw() -> str:
    parts, y = [], TOP
    for index, tool in enumerate(TOOLS):
        x = LABEL + COLUMN * (index + 0.5)
        parts.append(f'<text class="tool{" ours" if index == 0 else ""}" x="{x}" y="26">{tool}</text>')
    for group, rows in GROUPS.items():
        parts.append(f'<text class="group" x="8" y="{y + 28}">{escape(group)}</text>')
        y += GROUP
        for name, states in rows.items():
            parts.append(f'<path class="rule" d="M8 {y}H{WIDTH}"/><text x="8" y="{y + 22}">{escape(name)}</text>')
            for index, state in enumerate(states):
                parts.append(mark(state, LABEL + COLUMN * (index + 0.5), y + ROW / 2, "mine" if index == 0 else "mark"))
            y += ROW
    band = f'<rect class="band" x="{LABEL}" y="4" width="{COLUMN}" height="{y - 4}" rx="8"/>'
    legend = y + 26
    parts += [
        mark(YES, 16, legend, "mark"), f'<text class="note" x="30" y="{legend + 4}">Yes</text>',
        mark(PARTLY, 76, legend, "mark"), f'<text class="note" x="90" y="{legend + 4}">Partly, or needs a setting, key, add-on or payment</text>',
        mark(NOT_LISTED, 408, legend, "mark"), f'<text class="note" x="420" y="{legend + 4}">Not listed in its documentation</text>',
    ]
    height = legend + 20
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" width="{WIDTH}" height="{height}" role="img">'
        f"<title>What doc2md and five similar tools do</title><style>{STYLE}</style><rect class='paper' width='100%' height='100%' rx='8'/>{band}{''.join(parts)}</svg>\n"
    )


if __name__ == "__main__":
    Path(__file__).with_name("comparison.svg").write_text(draw(), "utf-8")
