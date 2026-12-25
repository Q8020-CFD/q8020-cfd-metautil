"""The vocabulary: terms as the cards define them, and the generated files.

`q8020-reg write` keeps two things in step with the cards: the glossary block
in registry.md, between its glossary markers, and, for spec 0.4, vocabulary.md
at the registry root, with one heading, and so one GitHub anchor, per term.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .cards import Card, Tree, definer

GLOSSARY_START = "<!-- glossary: written by q8020-reg write -->"
GLOSSARY_END = "<!-- /glossary -->"
GLOSSARY_RE = re.compile(r"<!-- glossary:[^\n]*?-->(.*?)<!-- /glossary -->", re.S)
VOCABULARY = "vocabulary.md"
SHARED_HEADING = "Shared terms"
LOCAL_HEADING = "Terms of one card"
LOCAL_LEAD = "Defined by an entry or part, for its own runs:"


@dataclass
class Term:
    """A defined term: its defining card and the cards that locate it."""

    name: str
    card: Card
    located_by: list[Card] = field(default_factory=list)

    @property
    def shared(self) -> bool:
        """Whether the registry card defines the term."""
        return self.card.kind == "registry"

    @property
    def fields(self) -> dict:
        """The term as its defining card gives it."""
        return self.card.terms[self.name]

    @property
    def heading(self) -> str:
        """Its heading in vocabulary.md: `t`, `e: t` or `e p: t`."""
        if self.shared:
            return self.name
        return f"{self.card.key.replace('/', ' ')}: {self.name}"

    @property
    def anchor(self) -> str:
        """The GitHub anchor of its heading."""
        return anchor(self.heading)


def anchor(heading: str) -> str:
    """GitHub's anchor for a heading: lowercased, punctuation dropped."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def collect_terms(tree: Tree) -> list[Term]:
    """Every defined term, in card order, with the cards that locate it."""
    found: dict[tuple[int, str], Term] = {}
    for card in tree.cards():
        for name in card.terms:
            if definer(card, name, above_only=True) is None:
                if "definition" in card.terms[name]:
                    found[(id(card), name)] = Term(name, card)
    for card in tree.cards():
        for name, fields in card.terms.items():
            top = definer(card, name)
            term = found.get((id(top), name)) if top is not None else None
            if term is not None and ("value" in fields or "from" in fields):
                term.located_by.append(card)
    return list(found.values())


def cell(value: object) -> str:
    """One Markdown table cell: whitespace folded, pipes escaped."""
    return " ".join(str(value).split()).replace("|", "\\|")


def fold(value: object) -> str:
    """Whitespace folded to single spaces."""
    return " ".join(str(value).split())


def glossary_03(tree: Tree) -> str:
    """The glossary of spec 0.3: the registry's terms, then terms below it."""
    reg = tree.registry.terms
    lines: list[str] = []
    if reg:
        lines += ["| term | definition | unit |", "|---|---|---|"]
        lines += [
            f"| `{k}` | {cell(t.get('definition', ''))} | {cell(t.get('unit', ''))} |"
            for k, t in reg.items()
        ]
    else:
        lines.append("This registry defines no terms of its own.")
    local = []
    by_path = {c.path: c for c in tree.cards()[1:]}
    for path in sorted(by_path):
        where = path.relative_to(tree.root / "entries").with_suffix("")
        for k, t in by_path[path].terms.items():
            if "definition" in t and k not in reg:
                local.append(
                    f"| `{k}` | {cell(t['definition'])} | "
                    f"{cell(t.get('unit', ''))} | `{where.as_posix()}` |"
                )
    if local:
        lines += ["", LOCAL_LEAD, ""]
        lines += ["| term | definition | unit | defined in |", "|---|---|---|---|"]
        lines += local
    return "\n\n" + "\n".join(lines) + "\n\n"


def glossary_04(terms: list[Term]) -> str:
    """The glossary of spec 0.4: shared terms, then terms of one card."""
    lines: list[str] = []
    shared = [t for t in terms if t.shared]
    local = [t for t in terms if not t.shared]
    if shared:
        lines += ["| term | definition | unit | datatype |", "|---|---|---|---|"]
        lines += [_row(t) + " |" for t in shared]
    else:
        lines.append("This registry's card defines no shared terms.")
    if local:
        lines += ["", LOCAL_LEAD, ""]
        lines += [
            "| term | definition | unit | datatype | defined in |",
            "|---|---|---|---|---|",
        ]
        lines += [f"{_row(t)} | `{t.card.key}` |" for t in local]
    return "\n\n" + "\n".join(lines) + "\n\n"


def _row(term: Term) -> str:
    """A glossary row's first four cells, without the closing pipe."""
    f = term.fields
    return (
        f"| [`{term.name}`]({VOCABULARY}#{term.anchor}) | "
        f"{cell(f.get('definition', ''))} | {cell(f.get('unit', ''))} | "
        f"{cell(f.get('datatype', ''))}"
    )


def vocabulary(terms: list[Term]) -> str:
    """The text of vocabulary.md: one heading per term."""
    lines = [
        "Written by `q8020-reg write` from this registry's cards. "
        "Do not edit it; edit the cards and run `q8020-reg write`.",
    ]
    for heading, group in (
        (SHARED_HEADING, [t for t in terms if t.shared]),
        (LOCAL_HEADING, [t for t in terms if not t.shared]),
    ):
        lines += ["", f"## {heading}", ""]
        if not group:
            lines.append("None.")
        for i, term in enumerate(group):
            if i:
                lines.append("")
            lines += _term_section(term)
    return "\n".join(lines) + "\n"


def _link(card: Card) -> str:
    """A Markdown link to a card, named by its key."""
    return f"[`{card.key}`]({card.rel})"


def _term_section(term: Term) -> list[str]:
    """One term's heading, definition, facts and locating cards."""
    f = term.fields
    lines = [f"### {term.heading}", "", fold(f.get("definition", "")), ""]
    if "unit" in f:
        lines.append(f"- unit: {fold(f['unit'])}")
    if "ucum" in f:
        lines.append(f"- UCUM: `{fold(f['ucum'])}`")
    if "datatype" in f:
        lines.append(f"- datatype: {fold(f['datatype'])}")
    if "qudt" in f:
        lines.append(f"- QUDT: <{fold(f['qudt'])}>")
    if "uri" in f:
        lines.append(f"- URI: <{fold(f['uri'])}>")
    matches = f.get("exact_match")
    if isinstance(matches, list) and matches:
        lines.append("- exact match: " + ", ".join(f"<{fold(m)}>" for m in matches))
    lines += [f"- defined in: {_link(term.card)}", ""]
    if term.located_by:
        lines += ["Located by:", ""] + [f"- {_link(c)}" for c in term.located_by]
    else:
        lines.append("Located by: none.")
    return lines


def glossary_inner(tree: Tree, terms: list[Term]) -> str:
    """The glossary block's content for the registry's spec version."""
    if tree.registry.spec == "0.4":
        return glossary_04(terms)
    return glossary_03(tree)


def vocabulary_section(text: str) -> tuple[int, int] | None:
    """Character span of the `## Vocabulary` section in registry.md."""
    m = re.search(r"^## Vocabulary[ \t]*$", text, re.M)
    if m is None:
        return None
    nxt = re.compile(r"^## ", re.M).search(text, m.end())
    return m.start(), nxt.start() if nxt else len(text)


def write(tree: Tree) -> list[str]:
    """Rewrite the glossary block and, for 0.4, vocabulary.md; say what changed."""
    terms = collect_terms(tree)
    done: list[str] = []
    path = tree.registry.path
    text = path.read_text(encoding="utf-8")
    block = GLOSSARY_START + glossary_inner(tree, terms) + GLOSSARY_END
    m = GLOSSARY_RE.search(text)
    if m is not None:
        new = text[: m.start()] + block + text[m.end() :]
    else:
        span = vocabulary_section(text)
        if span is None:
            raise ValueError(
                "registry.md has no glossary markers and no ## Vocabulary "
                "section to write the glossary into"
            )
        head = text[: span[1]].rstrip("\n")
        tail = text[span[1] :]
        new = head + "\n\n" + block + "\n" + ("\n" + tail if tail else "")
    done.append(_put(path, text, new, "registry.md glossary"))
    if tree.registry.spec == "0.4":
        vpath = tree.root / VOCABULARY
        old = vpath.read_text(encoding="utf-8") if vpath.is_file() else ""
        done.append(_put(vpath, old, vocabulary(terms), VOCABULARY))
    return done


def _put(path: Path, old: str, new: str, what: str) -> str:
    """Write a file only if it changes, and say which happened."""
    if old == new:
        return f"unchanged: {what}"
    path.write_text(new, encoding="utf-8")
    return f"wrote: {what}"
