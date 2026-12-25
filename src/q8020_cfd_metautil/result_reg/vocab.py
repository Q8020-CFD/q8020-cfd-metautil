"""The vocabulary: terms as the cards define them, and the generated files.

`q8020-reg write` keeps the one generated file in step with the cards, up to
spec 0.5; a 0.6 registry has none, as each data card states its own fields.
For spec 0.4 and 0.5 that is vocabulary.md at the registry root, with one
heading, and so one GitHub anchor, per term; from 0.5 it also lists each
entry and part card's field set. registry.md is written by hand only. For
spec 0.3 it is the glossary block in registry.md, between its glossary
markers.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .cards import SPEC_03, SPEC_05, SPEC_06, Card, Tree, definer

GLOSSARY_START = "<!-- glossary: written by q8020-reg write -->"
GLOSSARY_END = "<!-- /glossary -->"
GLOSSARY_RE = re.compile(r"<!-- glossary:[^\n]*?-->(.*?)<!-- /glossary -->", re.S)
VOCABULARY = "vocabulary.md"
SHARED_HEADING = "Shared terms"
LOCAL_HEADING = "Terms of one card"
LOCAL_LEAD = "Defined by an entry or part, for its own runs:"
FIELDS_HEADING = "Fields by card"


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


def fields_heading(card: Card) -> str:
    """The heading of a card's field set: `Fields of e` or `Fields of e p`."""
    return f"Fields of {card.key.replace('/', ' ')}"


def field_cards(tree: Tree) -> list[Card]:
    """The cards vocabulary.md gives a field set: entries and parts that load."""
    return [c for c in tree.cards()[1:] if c.error is None]


def vocabulary(tree: Tree, terms: list[Term] | None = None) -> str:
    """The text of vocabulary.md: one heading per term, and from spec 0.5 one
    field set per entry and part card.

    The field sets come from the resolver, so a card's locators that cannot
    be used raise its ResolveError.
    """
    if terms is None:
        terms = collect_terms(tree)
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
    if tree.registry.spec == SPEC_05:
        lines += _field_sets(tree, terms)
    return "\n".join(lines) + "\n"


def _field_sets(tree: Tree, terms: list[Term]) -> list[str]:
    """The `## Fields by card` section: each card's terms, as R1 lists them."""
    # resolve imports this module, so it is imported here, not at the top.
    from .resolve import card_terms

    anchors = {(t.card.key, t.name): t.anchor for t in terms}
    lines = ["", f"## {FIELDS_HEADING}"]
    for card in field_cards(tree):
        lines += ["", f"### {fields_heading(card)}", ""]
        lines += [f"Card: [{card.key}]({card.rel})", ""]
        resolved = card_terms(tree, card.key)
        if not resolved:
            lines.append("None.")
        for term in resolved:
            link = f"[`{term.name}`](#{anchors[(term.defined_in, term.name)]})"
            if term.located == "value":
                value = term.value
                text = value if isinstance(value, str) else json.dumps(value)
                how = f"fixed value `{fold(text)}`"
            elif term.located == "absent":
                how = "absent"
            else:
                how = "located"
            lines.append(f"- {link}: {how}")
    return lines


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


def vocabulary_section(text: str) -> tuple[int, int] | None:
    """Character span of the `## Vocabulary` section in registry.md."""
    m = re.search(r"^## Vocabulary[ \t]*$", text, re.M)
    if m is None:
        return None
    nxt = re.compile(r"^## ", re.M).search(text, m.end())
    return m.start(), nxt.start() if nxt else len(text)


def write(tree: Tree) -> list[str]:
    """Rewrite the generated file for the registry's spec; say what changed.

    Spec 0.4 and 0.5: vocabulary.md, and a 0.3 glossary block left in
    registry.md is removed. Spec 0.3: the glossary block in registry.md.
    Spec 0.6: nothing. A ValueError says why nothing could be written.
    """
    if tree.registry.spec == SPEC_06:
        return ["unchanged: spec 0.6 generates no file"]
    path = tree.registry.path
    text = path.read_text(encoding="utf-8")
    m = GLOSSARY_RE.search(text)
    if tree.registry.spec != SPEC_03:
        # resolve imports this module, so it is imported here, not at the top.
        from .resolve import ResolveError

        try:
            new_vocab = vocabulary(tree)
        except ResolveError as exc:
            raise ValueError(f"cannot list the field sets: {exc}") from exc
        done: list[str] = []
        if m is not None:
            new = text[: m.start()].rstrip("\n") + "\n\n" + text[m.end() :].lstrip("\n")
            done.append(_put(path, text, new, "registry.md, glossary block removed"))
        vpath = tree.root / VOCABULARY
        old = vpath.read_text(encoding="utf-8") if vpath.is_file() else ""
        done.append(_put(vpath, old, new_vocab, VOCABULARY))
        return done
    block = GLOSSARY_START + glossary_03(tree) + GLOSSARY_END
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
    return [_put(path, text, new, "registry.md glossary")]


def _put(path: Path, old: str, new: str, what: str) -> str:
    """Write a file only if it changes, and say which happened."""
    if old == new:
        return f"unchanged: {what}"
    path.write_text(new, encoding="utf-8")
    return f"wrote: {what}"
