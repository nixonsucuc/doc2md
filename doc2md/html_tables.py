from bs4 import BeautifulSoup, Tag


def square_tables(soup: Tag) -> None:
    for table in soup.find_all("table"):
        square(table)


def span(cell: Tag, attribute: str) -> int:
    value = str(cell.get(attribute, "1")).strip()
    return int(value) if value.isdigit() else 1


def square(table: Tag) -> None:
    rows = [row for row in table.find_all("tr") if row.find_parent("table") is table]
    covered: dict[int, int] = {}
    blanks = BeautifulSoup("", "html.parser")
    widths: list[tuple[Tag, int]] = []
    for number, row in enumerate(rows):
        cells = row.find_all(["td", "th"], recursive=False)
        if not cells and not covered:
            row.decompose()
            continue
        column = 0
        started: dict[int, int] = {}
        for cell in cells:
            while column in covered:
                cell.insert_before(blanks.new_tag("td"))
                column += 1
            height = span(cell, "rowspan") or len(rows) - number
            for _ in range(max(span(cell, "colspan"), 1)):
                if height > 1:
                    started[column] = height - 1
                column += 1
        while covered and column <= max(covered):
            row.append(blanks.new_tag("td"))
            column += 1
        covered = {key: left - 1 for key, left in covered.items() if left > 1} | started
        widths.append((row, column))
    has_rowspan = any(span(cell, "rowspan") != 1 for cell in table.find_all(["td", "th"]))
    widest = max((width for _, width in widths), default=0) if has_rowspan else 0
    for row, width in widths:
        for _ in range(widest - width):
            row.append(blanks.new_tag("td"))
