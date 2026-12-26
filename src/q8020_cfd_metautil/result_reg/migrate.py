"""Migrate a result registry from spec 0.5 to 0.6, in place (`q8020-reg migrate`).

Each part becomes a complete test-set card: its `## Fields` table gets a row
for every field its runs had at 0.5, its own and those it inherited, with the
meaning, unit, UCUM code and type its 0.5 vocabulary gave, and none that was
absent. `part` becomes `test_set`, first in the front matter, and `parent`
goes; a runs rule it took from a parent part is written on it. A repo card
with test-set cards loses its fields and its `## Terms` section; one without
gets a table of its located terms, its `## Terms` section becoming
`## Fields`. The registry card loses its terms and its `## Vocabulary`
section, `vocabulary.md` goes, and so does every sentence that links into it.
A data card loses `verified` and `stats`: its check record holds when it was
checked and its runs. Everything else in the files is kept as it was, line for
line.

Nothing is written unless the whole result, read back as 0.6, gives each
test-set card, and each repo card without test-set cards, the fields and the
runs rule it had at 0.5.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml

from .cards import (
    SPEC_05,
    SPEC_06,
    TEST_SET,
    Card,
    Tree,
    UniqueKeyLoader,
    load_tree,
)
from .check import BODY_06, KINDS_05, LINK_RE, SCHEME_RE, check_tree
from .fields import (
    FENCE_RE,
    HEADING_RE,
    SECTION,
    Row,
    Table,
    parse_table,
    render_table,
)
from .resolve import Field, ResolveError, card_fields, runs_rule
from .vocab import VOCABULARY, fold

TERMS = "Terms"
VOCAB_SECTION = "Vocabulary"
DROPPED = ("terms", "absent")  # the front matter keys 0.6 retired
# and those it retired on a data card, which its entry's check record covers
DROPPED_DATA = ("verified", "stats")
DROPPED_SET = ("part", "parent")  # a test-set card's, `part` made `test_set`
GONE_06 = "registry_path"  # with kind both: cards live only in a registry
KEY_RE = re.compile(r"^([A-Za-z_][\w-]*)\s*:")
VERSION_RE = re.compile(
    r"^(?P<key>registry):(?P<sp>\s*)(?P<val>\S+?)(?P<end>\s*(#.*)?)$"
)
ITEM_RE = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+)")
END_RE = re.compile(r"[.!?](?=\s|$)")
CODE_RE = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)", re.S)


class MigrateError(Exception):
    """What keeps a registry from being migrated; `where` is a file."""

    def __init__(self, where: str, message: str, lines: list[str] | None = None):
        """`lines` are the check findings behind it, printed before it."""
        super().__init__(f"{where}: {message}")
        self.where = where
        self.message = message
        self.lines = lines or []


@dataclass
class Plan:
    """The migration: each file's new text, and the files that go."""

    texts: dict[str, str]  # registry-relative path to new text
    deleted: list[str]

    def lines(self, before: dict[str, str]) -> list[str]:
        """What migrate prints: each file it rewrote or deleted."""
        out = [f"migrated: {rel}" for rel, t in self.texts.items() if t != before[rel]]
        return out + [f"deleted: {rel}" for rel in self.deleted]


def migrate(root: Path) -> list[str]:
    """Migrate the 0.5 registry at root to 0.6 in place; return what it did."""
    tree = load_tree(root)
    reg = tree.registry
    if reg.error is not None:
        raise MigrateError(reg.rel, reg.error)
    declared = str(reg.data.get("registry"))
    if declared == SPEC_06:
        return [f"unchanged: {reg.rel} is at spec {SPEC_06}"]
    if declared != SPEC_05:
        raise MigrateError(
            reg.rel, f"spec {declared}; migrate reads spec {SPEC_05} only"
        )
    for card in tree.entries:
        if card.data.get("kind") == "both" or GONE_06 in card.data:
            raise MigrateError(
                card.rel,
                f"kind both and {GONE_06} are gone in spec {SPEC_06}, where cards "
                "live only in a registry repo; make it kind data or registry, "
                f"without {GONE_06}, then migrate",
            )
    report = check_tree(tree)
    if report.errors:
        n = len(report.errors)
        raise MigrateError(
            reg.rel,
            f"the 0.5 registry has {n} error{'s' if n > 1 else ''}; "
            f"fix {'them' if n > 1 else 'it'} first, as q8020-reg check reports",
            report.errors,
        )
    plan = make_plan(tree)
    before = {rel: (root / rel).read_text(encoding="utf-8") for rel in plan.texts}
    verify(tree, plan)
    for rel, text in plan.texts.items():
        if text != before[rel]:
            (root / rel).write_text(text, encoding="utf-8")
    for rel in plan.deleted:
        (root / rel).unlink()
    return plan.lines(before)


# The plan


def make_plan(tree: Tree) -> Plan:
    """Every file's 0.6 text, worked out from the 0.5 tree; nothing written."""
    root = tree.root
    texts: dict[str, str] = {}
    for card in tree.cards():
        text = card.path.read_text(encoding="utf-8")
        head, body = _split(text, card.rel)
        head = _front_matter(head, card)
        body = _drop_links(body, root, card.rel)
        if card.kind == "registry":
            body = _drop_section(body, VOCAB_SECTION)
        elif _holds_sets(tree, card):
            body = _drop_section(body, TERMS)
        elif _is_data(card):
            body = _fields_section(body, card, _rows(tree, card))
        else:
            body = _terms_to_fields(body)
        texts[card.rel] = f"---\n{head}---\n{body}"
    for path in sorted(root.glob("*.md")):
        if path.name in (VOCABULARY, "registry.md"):
            continue
        texts[path.name] = _drop_links(
            path.read_text(encoding="utf-8"), root, path.name
        )
    deleted = [VOCABULARY] if (root / VOCABULARY).is_file() else []
    return Plan(texts, deleted)


def _is_data(card: Card) -> bool:
    """Whether a card states fields: a part, or an entry of a data kind."""
    return card.kind == TEST_SET or (
        card.kind == "entry" and card.data.get("kind") in KINDS_05
    )


def _holds_sets(tree: Tree, card: Card) -> bool:
    """Whether a card is a repo card with test-set cards."""
    return card.kind == "entry" and bool(tree.test_sets.get(card.key))


def _dropped(card: Card) -> tuple[str, ...]:
    """The front matter keys 0.6 retired on this card."""
    out = DROPPED + (DROPPED_DATA if _is_data(card) else ())
    return out + (DROPPED_SET if card.kind == TEST_SET else ())


def _rows(tree: Tree, card: Card) -> list[Row]:
    """A data card's 0.6 rows: every field its runs had at 0.5, its own and
    those it inherited, less those it declared absent."""
    try:
        fields = card_fields(tree, card.key)
    except ResolveError as exc:
        raise MigrateError(card.rel, str(exc)) from exc
    return _reread([_row(f) for f in fields], card.rel)


def _set_rule(card: Card) -> dict | None:
    """The runs rule a part took from a parent part, which 0.6 cannot give it:
    there a test-set card takes only its repo card's."""
    if card.kind != TEST_SET or isinstance(card.data.get("runs"), dict):
        return None
    rule = runs_rule(card)
    entry = next((c for c in card.ancestors() if c.kind == "entry"), None)
    mine = entry.data.get("runs") if entry is not None else None
    return rule if rule is not None and rule != mine else None


def _row(f: Field) -> Row:
    """A 0.5 field as the 0.6 row that states it."""
    return Row(
        name=f.name,
        meaning=fold(f.meaning),
        unit=fold(f.unit),
        ucum=fold(f.ucum) if f.ucum is not None else "",
        type=f.type,
        where=fold(f.where),
    )


def _table(rows: list[Row]) -> Table:
    return parse_table(f"## {SECTION}\n\n{render_table(rows)}")


def _reread(rows: list[Row], rel: str) -> list[Row]:
    """The rows as the table they render to reads them back."""
    table = _table(rows)
    if table.problems or len(table.rows) != len(rows):
        raise MigrateError(rel, f"cannot write its {SECTION} table: {table.problems}")
    return table.rows


# Verifying the plan


def verify(tree: Tree, plan: Plan) -> None:
    """Apply the plan to a copy and read it back: each test-set card, and each
    repo card without test-set cards, must have the fields it had at 0.5, by
    name, meaning, unit, UCUM, type and location, and the same runs rule; a
    repo card with test-set cards, none."""
    expected = {
        c.key: {} if _holds_sets(tree, c) else _fields(tree, c)
        for c in tree.cards()
        if _is_data(c)
    }
    rules = {c.key: runs_rule(c) for c in tree.cards() if c.kind == TEST_SET}
    with tempfile.TemporaryDirectory(prefix="q8020-reg-migrate-") as tmp:
        copy = Path(tmp) / "reg"
        for card in tree.cards():
            dest = copy / card.rel
            dest.parent.mkdir(parents=True, exist_ok=True)
        for rel, text in plan.texts.items():
            (copy / rel).write_text(text, encoding="utf-8")
        new = load_tree(copy)
        if new.registry.spec != SPEC_06:
            raise MigrateError(new.registry.rel, "not read back as spec 0.6")
        for card in new.cards():
            if card.error is not None:
                raise MigrateError(card.rel, f"not read back: {card.error}")
            if card.key not in expected:
                continue
            got, want = _fields(new, card), expected[card.key]
            changed = sorted(
                n for n in set(got) | set(want) if got.get(n) != want.get(n)
            )
            if changed:
                raise MigrateError(
                    card.rel,
                    f"would change its fields {', '.join(changed)}; not migrated",
                )
            if card.key in rules and runs_rule(card) != rules[card.key]:
                raise MigrateError(card.rel, "would change its runs rule; not migrated")


def _fields(tree: Tree, card: Card) -> dict[str, tuple]:
    """A card's fields, keyed by name: meaning, unit, UCUM, type and location."""
    try:
        fields = card_fields(tree, card.key)
    except ResolveError as exc:
        raise MigrateError(card.rel, str(exc)) from exc
    return {
        f.name: (
            fold(f.meaning),
            fold(f.unit),
            fold(f.ucum) if f.ucum else "",
            f.type,
            f.located,
            repr(f.value),
            tuple(_locator(loc) for loc in f.locators),
        )
        for f in fields
    }


def _locator(loc: dict) -> tuple:
    """A locator as the resolver uses it: defaults filled, names stripped."""
    filters = loc.get("where")
    pairs = (
        tuple(sorted((str(k).strip(), str(v)) for k, v in filters.items()))
        if isinstance(filters, dict)
        else ()
    )
    return (
        str(loc.get("file", "")),
        str(loc.get("path", "$")) if "column" not in loc else "",
        str(loc["column"]).strip() if "column" in loc else "",
        pairs,
        str(loc.get("reduce", "first")),
        tuple(sorted(set(loc) - {"file", "path", "column", "where", "reduce"})),
    )


# Front matter


def _split(text: str, rel: str) -> tuple[str, str]:
    """A card's front matter text, ending in a newline, and its body."""
    if not text.startswith("---\n"):
        raise MigrateError(rel, "no front matter")
    head, sep, body = text[4:].partition("\n---\n")
    if not sep:
        raise MigrateError(rel, "front matter not closed")
    return head + "\n", body


def _front_matter(head: str, card: Card) -> str:
    """The front matter less the keys 0.6 retired, its version made 0.6.

    Each dropped key goes with the comment lines just above it. A part's
    `part` goes, `test_set: "0.6"` leads it, and a runs rule it took from a
    parent part is added. The result is read back, and must hold every other
    key with the value it had.
    """
    lines = head.splitlines(keepends=True)
    keep = [True] * len(lines)
    starts = [i for i, ln in enumerate(lines) if KEY_RE.match(ln)]
    dropped = _dropped(card)
    for n, i in enumerate(starts):
        key = KEY_RE.match(lines[i]).group(1)  # type: ignore[union-attr]
        if key not in dropped:
            continue
        end = starts[n + 1] if n + 1 < len(starts) else len(lines)
        while end > i + 1 and _is_note(lines[end - 1]):
            end -= 1  # comments and blanks just above the next key stay
        first = i
        while first > 0 and lines[first - 1].startswith("#"):
            first -= 1
        for j in range(first, end):
            keep[j] = False
    out = [ln for ln, k in zip(lines, keep) if k]
    if card.kind == "registry":
        for j, ln in enumerate(out):
            m = VERSION_RE.match(ln.rstrip("\n"))
            if m and m.group("key") == "registry":
                space = m.group("sp") or " "
                out[j] = f'registry:{space}"{SPEC_06}"{m.group("end")}\n'
                break
        else:
            out.insert(0, f'registry: "{SPEC_06}"\n')
    rule = _set_rule(card)
    if card.kind == TEST_SET:
        out.insert(0, f'{TEST_SET}: "{SPEC_06}"\n')
        if rule is not None:
            out.append(_dump({"runs": rule}))
    new = "".join(out)
    want = {k: v for k, v in card.data.items() if k not in dropped}
    if card.kind == "registry":
        want["registry"] = SPEC_06
    if card.kind == TEST_SET:
        want = {TEST_SET: SPEC_06, **want}
        if rule is not None:
            want["runs"] = rule
    if _load(new) != want:
        raise MigrateError(card.rel, "its front matter cannot be rewritten in place")
    return new


def _dump(data: dict) -> str:
    """Front matter lines for data, block style."""
    return yaml.safe_dump(data, sort_keys=False, default_flow_style=None)


def _is_note(line: str) -> bool:
    """A column-0 comment or a blank line in front matter."""
    return line.startswith("#") or not line.strip()


def _load(head: str) -> dict:
    """Front matter text as split_card reads it."""
    data = yaml.load(head, Loader=UniqueKeyLoader) or {}
    return json.loads(json.dumps(data, default=str))


# The body


def _blocks(lines: list[str]) -> Iterable[tuple[int, int]]:
    """Paragraphs and list items outside fences, as (first, end) line spans."""
    fence: str | None = None
    start: int | None = None
    for i, line in enumerate(lines):
        m = FENCE_RE.match(line)
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            continue
        breaks = (
            m is not None
            or not line.strip()
            or HEADING_RE.match(line) is not None
            or line.lstrip().startswith("|")
        )
        if breaks or ITEM_RE.match(line):
            if start is not None:
                yield start, i
                start = None
        if m:
            fence = m.group(1)
            continue
        if not breaks:
            start = i if start is None else start
    if start is not None and fence is None:
        yield start, len(lines)


def _vocab_links(text: str, root: Path, rel: str) -> list[tuple[int, int]]:
    """Spans of the Markdown links in text whose target is vocabulary.md."""
    blanked = CODE_RE.sub(lambda m: " " * len(m.group(0)), text)
    folder = (root / rel).parent
    top = os.path.normpath(root.absolute())
    out = []
    for m in LINK_RE.finditer(blanked):
        target = m.group(2).strip("<>")
        if not target or SCHEME_RE.match(target):
            continue
        path = target.partition("#")[0].split("?")[0]
        if not path:
            continue
        dest = root / path.lstrip("/") if path.startswith("/") else folder / path
        full = os.path.normpath(dest.absolute())
        if os.path.relpath(full, top) == VOCABULARY:
            close = blanked.find(")", m.end())
            out.append((m.start(), close + 1 if close >= 0 else m.end()))
    return out


def _drop_links(text: str, root: Path, rel: str) -> str:
    """The text less each sentence that links into vocabulary.md.

    A paragraph or list item left empty goes whole, with one blank line.
    """
    lines = text.split("\n")
    drop: set[int] = set()
    edits: dict[int, list[str]] = {}
    for first, end in _blocks(lines):
        block = "\n".join(lines[first:end])
        spans = _vocab_links(block, root, rel)
        if not spans:
            continue
        lead = ITEM_RE.match(block)
        marker = lead.group(1) if lead else ""
        body = block[len(marker) :]
        shift = len(marker)
        for start, stop in sorted(spans, reverse=True):
            body = _cut_sentence(body, start - shift, stop - shift)
        body = body.strip()
        if body:
            edits[first] = (marker + body).split("\n")
            drop.update(range(first + 1, end))
        else:
            drop.update(range(first, end))
            if end < len(lines) and not lines[end].strip():
                if first == 0 or not lines[first - 1].strip():
                    drop.add(end)
    out: list[str] = []
    for i, line in enumerate(lines):
        if i in edits:
            out += edits[i]
        elif i not in drop:
            out.append(line)
    return "\n".join(out)


def _cut_sentence(text: str, start: int, stop: int) -> str:
    """The text less the sentence holding the span [start, stop)."""
    blanked = CODE_RE.sub(lambda m: " " * len(m.group(0)), text)
    begin = 0
    for m in END_RE.finditer(blanked, 0, start):
        begin = m.end()
    while begin < start and text[begin] in " \n":
        begin += 1  # the sentence starts after the space that ends the last
    end = END_RE.search(blanked, stop)
    finish = end.end() if end else len(text)
    while finish < len(text) and text[finish] in " \n":
        finish += 1
    return text[:begin] + text[finish:]


def _sections(lines: list[str]) -> list[tuple[str, int]]:
    """The level-2 headings outside fences, as (title, line); level 1 too,
    as ("", line), since it ends a section as well."""
    out = []
    fence: str | None = None
    for i, line in enumerate(lines):
        m = FENCE_RE.match(line)
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            continue
        if m:
            fence = m.group(1)
            continue
        h = HEADING_RE.match(line)
        if h and len(h.group(1)) <= 2:
            title = (h.group(2) or "").rstrip("#").strip()
            out.append((title if len(h.group(1)) == 2 else "", i))
    return out


def _span(lines: list[str], title: str) -> tuple[int, int] | None:
    """The lines of a level-2 section, heading included, as (first, end)."""
    found = _sections(lines)
    for n, (name, i) in enumerate(found):
        if name == title:
            end = found[n + 1][1] if n + 1 < len(found) else len(lines)
            return i, end
    return None


def _drop_section(body: str, title: str) -> str:
    """The body less one level-2 section."""
    lines = body.split("\n")
    span = _span(lines, title)
    if span is None:
        return body
    first, end = span
    return "\n".join(lines[:first] + lines[end:])


def _prose(lines: list[str]) -> list[str]:
    """A section's lines less the blank ones at either end."""
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines


def _fields_section(body: str, card: Card, rows: list[Row]) -> str:
    """The body with its Terms section made a Fields section led by the table.

    A card with no Terms section gets one where 0.6's section order puts it.
    """
    lines = body.split("\n")
    table = render_table(rows).rstrip("\n").split("\n")
    span = _span(lines, TERMS)
    if span is not None:
        first, end = span
        prose = _prose(lines[first + 1 : end])
        new = [f"## {SECTION}", "", *table, ""]
        if prose:
            new += [*prose, ""]
        return "\n".join(lines[:first] + new + lines[end:])
    order = BODY_06[card.kind][0]
    later = set(order[order.index(SECTION) + 1 :])
    at = next((i for name, i in _sections(lines) if name in later), None)
    new = [f"## {SECTION}", "", *table, ""]
    if at is None:
        out = lines
        while out and not out[-1].strip():
            out = out[:-1]
        return "\n".join([*out, "", *new])
    return "\n".join(lines[:at] + new + lines[at:])


def _terms_to_fields(body: str) -> str:
    """A card with no fields: its Terms section goes if nothing is left in
    it, else it is renamed Fields, which check then reports."""
    lines = body.split("\n")
    span = _span(lines, TERMS)
    if span is None:
        return body
    first, end = span
    if not _prose(lines[first + 1 : end]):
        out = lines[:first] + lines[end:]
        while len(out) > 1 and not out[-1].strip() and not out[-2].strip():
            out = out[:-1]
        return "\n".join(out)
    lines[first] = f"## {SECTION}"
    return "\n".join(lines)
