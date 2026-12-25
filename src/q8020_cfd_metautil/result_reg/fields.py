"""A data card's `## Fields` table (spec 0.6): read it, check it, write it.

Each row gives a field's name, meaning, unit, UCUM code, type and where its
value sits in a run. The where cell is one or more alternatives tried in
order and separated by `;`, each `[<file glob> ]<locator>[ (<reduce>)]`
with a JSONPath or `column <name>[ where <k>=<v>,...]` locator; or
`= <value>` for a fixed value, or `absent` on a part. A cell may be one
code span, which is read without its backticks, and `\\|` is a literal `|`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache

HEADER = ("field", "meaning", "unit", "UCUM", "type", "where")
SECTION = "Fields"
TYPES = ("integer", "number", "string", "boolean", "datetime")
COUNTED = ("integer", "number")
REDUCES = ("first", "count", "sum", "min", "max", "median")
ABSENT = "absent"
NONE_UNIT = "none"
NAME_RE = re.compile(r"[a-z0-9_]+")
TODO_RE = re.compile(r"\bTODO\b")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
ROW_RE = re.compile(r"^ {0,3}\|")
RULE_CELL_RE = re.compile(r":?-+:?")
PIPE_RE = re.compile(r"(?<!\\)\|")
REDUCE_RE = re.compile(r"\s+\((\w+)\)$")
STEP_RE = re.compile(
    r"\.(?P<name>[^.\[\]]+)"
    r"|\[(?:(?P<idx>-?\d+)|(?P<star>\*)"
    r"|'(?P<sq>(?:[^'\\]|\\.)*)'|\"(?P<dq>(?:[^\"\\]|\\.)*)\")\]"
)


@dataclass(frozen=True)
class Row:
    """One row of a Fields table, its cells as text."""

    name: str
    meaning: str
    unit: str
    ucum: str
    type: str
    where: str

    @property
    def absent(self) -> bool:
        """Whether the row drops an inherited field."""
        return self.where == ABSENT


@dataclass
class Table:
    """A card's Fields table: its rows, and what keeps it from being read."""

    found: bool = False  # the card has a `## Fields` section
    rows: list[Row] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Where:
    """A where cell, read: located `from` alternatives, a `value`, or absent."""

    kind: str  # "from", "value" or "absent"
    locators: tuple[dict, ...] = ()
    value: str = ""  # the fixed value's text, before its type is applied


# Reading the table


def _cells(line: str) -> list[str]:
    """A table line's cells: split on unescaped pipes, `\\|` made `|`."""
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    return [_plain(c.replace("\\|", "|")) for c in PIPE_RE.split(text)]


def _plain(cell: str) -> str:
    """A cell's text, whitespace folded, one wrapping code span removed."""
    text = " ".join(cell.split())
    m = re.fullmatch(r"(`+)(.*?)\1", text)
    if m and m.group(1) not in m.group(2):
        inner = m.group(2)
        return inner[1:-1] if len(m.group(1)) > 1 and inner[:1] == " " else inner
    return text


def _section(body: str) -> list[str] | None:
    """The lines of the body's `## Fields` section, fenced lines blanked."""
    out: list[str] | None = None
    fence: str | None = None
    for line in body.splitlines():
        m = FENCE_RE.match(line)
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            if out is not None:
                out.append("")
            continue
        if m:
            fence = m.group(1)
            if out is not None:
                out.append("")
            continue
        h = HEADING_RE.match(line)
        if h and len(h.group(1)) <= 2:
            if out is not None:
                return out
            text = (h.group(2) or "").rstrip("#").strip()
            if len(h.group(1)) == 2 and text == SECTION:
                out = []
            continue
        if out is not None:
            out.append(line)
    return out


def parse_table(body: str) -> Table:
    """Read the table in a card body's `## Fields` section."""
    lines = _section(body)
    if lines is None:
        return Table()
    table = Table(found=True)
    blocks: list[list[str]] = []
    inside = False
    for line in lines:
        if ROW_RE.match(line):
            if not inside:
                blocks.append([])
            blocks[-1].append(line)
            inside = True
        else:
            inside = False
    if not blocks:
        table.problems.append(f"## {SECTION}: no table")
        return table
    if len(blocks) > 1:
        table.problems.append(
            f"## {SECTION}: holds {len(blocks)} tables, not one table"
        )
    head, *rest = blocks[0]
    if tuple(_cells(head)) != HEADER:
        table.problems.append(
            f"## {SECTION}: the table's header is not `{header_line()}`"
        )
        return table
    if not rest or not all(RULE_CELL_RE.fullmatch(c) for c in _cells(rest[0])):
        table.problems.append(f"## {SECTION}: no |---| line under the header")
        return table
    for i, line in enumerate(rest[1:], start=1):
        cells = _cells(line)
        if len(cells) != len(HEADER):
            what = cells[0] if cells and cells[0] else f"row {i}"
            table.problems.append(
                f"## {SECTION}: {what}: {len(cells)} cells, not {len(HEADER)}"
            )
            continue
        table.rows.append(Row(*cells))
    return table


# Checking rows


def row_problems(row: Row, part: bool) -> list[str]:
    """What is wrong with one row on its own; `part` allows `absent`."""
    if not NAME_RE.fullmatch(row.name):
        return ["a field name is lowercase letters, digits and _"]
    todo = [
        name
        for name, text in zip(HEADER[1:], (row.meaning, row.unit, row.ucum, row.type))
        if TODO_RE.search(text)
    ]
    out: list[str] = []
    if row.absent:
        if not part:
            out.append("absent is for a part only")
        return out
    if todo:
        out.append(f"still to complete (TODO in {', '.join(todo)})")
    else:
        out += _meaning_problems(row)
    try:
        where = parse_where(row.where)
    except ValueError as exc:
        out.append(str(exc))
    else:
        if where.kind == "value" and row.type in TYPES:
            try:
                typed_value(where.value, row.type)
            except ValueError as exc:
                out.append(str(exc))
    return out


def _meaning_problems(row: Row) -> list[str]:
    """The meaning, unit, UCUM and type of a row that locates a field."""
    out = []
    if not row.meaning:
        out.append("meaning is empty")
    if not row.unit:
        out.append(f"unit is empty; write {NONE_UNIT} where it has none")
    if row.type not in TYPES:
        out.append(f"type {row.type or '(empty)'} is not one of {', '.join(TYPES)}")
    elif row.type in COUNTED and not row.ucum:
        out.append(f"type {row.type} needs a UCUM code")
    elif row.type not in COUNTED:
        if row.ucum:
            out.append(f"type {row.type} takes no UCUM code")
        if row.unit and row.unit != NONE_UNIT:
            out.append(f"type {row.type} needs unit {NONE_UNIT}")
    if row.ucum and not re.fullmatch(r"\S+", row.ucum):
        out.append(f"UCUM code {row.ucum!r} holds a space")
    return out


def merged(tables: Iterable[tuple[str, Table]]) -> dict[str, tuple[Row, str]]:
    """The rows in force after each table, top card first: name to (row, key).

    A row replaces the one of its name above it, and an absent row drops it.
    """
    out: dict[str, tuple[Row, str]] = {}
    for key, table in tables:
        for row in table.rows:
            if row.absent:
                out.pop(row.name, None)
            else:
                out[row.name] = (row, key)
    return out


# The where grammar


def _split(text: str) -> list[str]:
    """A where cell's alternatives: split on `;` outside quotes."""
    out, cur, quote = [], [], ""
    for c in text:
        if quote:
            if c == quote:
                quote = ""
        elif c in "'\"":
            quote = c
        elif c == ";":
            out.append("".join(cur))
            cur = []
            continue
        cur.append(c)
    out.append("".join(cur))
    return [_plain(s) for s in out]


def parse_where(text: str) -> Where:
    """Read a where cell; a ValueError says what is wrong with it."""
    text = _plain(text)
    if not text:
        raise ValueError("where is empty")
    if text == ABSENT:
        return Where("absent")
    if text.startswith("="):
        return Where("value", value=text[1:].strip())
    alternatives = _split(text)
    if any(not a for a in alternatives):
        raise ValueError(f"where {text!r}: an empty alternative")
    return Where("from", tuple(_locator(a) for a in alternatives))


def _locator(text: str) -> dict:
    """One alternative: `[<file glob> ]<locator>[ (<reduce>)]`."""
    loc: dict = {}
    m = REDUCE_RE.search(text)
    if m:
        if m.group(1) not in REDUCES:
            raise ValueError(
                f"where {text!r}: reduce {m.group(1)} is not one of "
                f"{', '.join(REDUCES)}"
            )
        text = text[: m.start()]
    if not (text.startswith("$") or text.startswith("column ")):
        glob, _, rest = text.partition(" ")
        loc["file"] = glob
        text = rest.strip()
    if text.startswith("$"):
        try:
            parse_path(text)
        except ValueError as exc:
            raise ValueError(f"where: {exc}") from exc
        loc["path"] = text
    elif text.startswith("column "):
        name, _, filters = text[len("column ") :].partition(" where ")
        if not name.strip():
            raise ValueError(f"where {text!r}: a column with no name")
        loc["column"] = name.strip()
        if filters:
            loc["where"] = _filters(filters)
    else:
        raise ValueError(
            f"where alternative {text or loc.get('file')!r}: no locator; give a "
            "JSONPath starting $ or column <name>"
        )
    if m:
        loc["reduce"] = m.group(1)
    return loc


def _filters(text: str) -> dict:
    """`<k>=<v>,...`, numbers read as numbers."""
    out: dict = {}
    for pair in text.split(","):
        key, sep, value = pair.partition("=")
        if not sep or not key.strip():
            raise ValueError(f"where filter {pair.strip()!r} is not <k>=<v>")
        out[key.strip()] = _number(value.strip())
    return out


def _number(text: str) -> object:
    """Text as an int or float where it reads as one, else the text."""
    for kind in (int, float):
        try:
            return kind(text)
        except ValueError:
            pass
    return text


def typed_value(text: str, kind: str) -> object:
    """A fixed value's text as its row's type; a ValueError if it is not one."""
    if kind == "integer":
        try:
            return int(text)
        except ValueError:
            raise ValueError(f"fixed value {text!r} is not an integer") from None
    if kind == "number":
        value = _number(text)
        if isinstance(value, str):
            raise ValueError(f"fixed value {text!r} is not a number")
        return value
    if kind == "boolean":
        if text not in ("true", "false"):
            raise ValueError(f"fixed value {text!r} is not true or false")
        return text == "true"
    return text


@lru_cache(maxsize=None)
def parse_path(path: str) -> tuple[tuple, ...]:
    """The steps of a JSONPath in the subset `$ .name ['name'] [n] [*]`."""
    text = path.strip()
    if not text.startswith("$"):
        raise ValueError(f"JSONPath {path!r} does not start with $")
    steps: list[tuple] = []
    i = 1
    while i < len(text):
        m = STEP_RE.match(text, i)
        if m is None:
            raise ValueError(f"cannot read JSONPath {path!r} at {text[i:]!r}")
        if m["name"] is not None:
            steps.append(("*",) if m["name"] == "*" else ("key", m["name"]))
        elif m["idx"] is not None:
            steps.append(("idx", int(m["idx"])))
        elif m["star"] is not None:
            steps.append(("*",))
        else:
            quoted = m["sq"] if m["sq"] is not None else m["dq"]
            steps.append(("key", re.sub(r"\\(.)", r"\1", quoted)))
        i = m.end()
    return tuple(steps)


# Writing the table


def render_value(value: object) -> str:
    """A fixed value as where text: strings as they are, others as JSON."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return value
    return json.dumps(value)


def render_where(kind: str, value: object, locators: Sequence[dict]) -> str:
    """The where text for a field: `absent`, `= <value>` or its alternatives."""
    if kind == "absent":
        return ABSENT
    if kind == "value":
        return f"= {render_value(value)}"
    out = []
    for loc in locators:
        bits = [str(loc["file"])] if "file" in loc else []
        if "column" in loc:
            col = f"column {str(loc['column']).strip()}"
            filters = loc.get("where")
            if isinstance(filters, dict) and filters:
                col += " where " + ",".join(f"{k}={v}" for k, v in filters.items())
            bits.append(col)
        else:
            bits.append(str(loc.get("path", "$")))
        reduce = loc.get("reduce")
        if reduce and reduce != "first":
            bits.append(f"({reduce})")
        out.append(" ".join(bits))
    return "; ".join(out)


def header_line() -> str:
    """The table's header line."""
    return "| " + " | ".join(HEADER) + " |"


def _cell(text: str, code: bool = False) -> str:
    """One cell: whitespace folded, pipes escaped, as a code span if asked."""
    text = " ".join(text.split())
    if code and text:
        ticks = "``" if "`" in text else "`"
        pad = " " if ticks == "``" else ""
        text = f"{ticks}{pad}{text}{pad}{ticks}"
    return text.replace("|", "\\|")


def render_table(rows: Iterable[Row]) -> str:
    """A Fields table, the where cells as code spans so globs stay literal."""
    lines = [header_line(), "|" + "---|" * len(HEADER)]
    for r in rows:
        cells = [
            _cell(r.name),
            _cell(r.meaning),
            _cell(r.unit),
            _cell(r.ucum),
            _cell(r.type),
            _cell(r.where, code=True),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
