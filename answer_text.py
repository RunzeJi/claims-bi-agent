"""Render figures from verified query results for the user-facing answer."""

import math
from decimal import Decimal


def display_value(value):
    if value is None:
        return "Unavailable"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, (float, Decimal)) and math.isfinite(value):
        text = format(Decimal(str(value)), ",f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    return str(value)


def display_cell(value):
    return display_value(value).replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def render_answer(tables):
    blocks = []
    for table in tables:
        labels = [name.replace("_", " ").strip() for name in table["columns"]]
        headings = [label[:1].upper() + label[1:] for label in labels]
        rows = table["rows"]
        if not rows:
            blocks.append("No rows matched the report criteria.")
        elif len(rows) == 1 and len(headings) == 1:
            blocks.append(f"{headings[0]}: {display_value(rows[0][0])}.")
        else:
            def row(cells):
                return "| " + " | ".join(display_cell(cell) for cell in cells) + " |"

            blocks.append("\n".join([row(headings), row(["---"] * len(headings)), *(row(cells) for cells in rows)]))
    return "\n\n".join(blocks)
