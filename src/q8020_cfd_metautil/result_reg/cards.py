"""Read a result registry's cards and link them into a tree.

A registry is a directory holding registry.md, repo cards entries/<id>.md and
test-set cards entries/<repo id>/<test-set id>.md. At spec 0.6 a data card
states every field of its runs in its own `## Fields` table, and a test-set
card takes from its repo card only the front matter facts it does not state
(url, ref, license, its runs rule and the like). Up to 0.5 a test-set card was
a part, whose terms flowed down a `parent` chain from the registry card; the
tree links that chain still, for `q8020-reg migrate` to read.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

import yaml

from .fields import Table, parse_table

SPECS_03 = ("0.1", "0.2", "0.3")
SPEC_03 = "0.3"  # what 0.1 to 0.3 are all checked as
SPEC_04 = "0.4"
SPEC_05 = "0.5"
SPEC_06 = "0.6"
SPECS = (*SPECS_03, SPEC_04, SPEC_05, SPEC_06)
STRICT = (SPEC_04, SPEC_05, SPEC_06)  # the specs whose rules are errors
RETIRED = ("contents", "layout")  # front matter fields 0.5 retired
TEST_SET = "test_set"  # the kind of a test-set card, and its version key


@dataclass
class Card:
    """One card: its front matter, its body and its place in the tree.

    kind is "registry", "entry" (a repo card) or "test_set".
    """

    kind: str
    root: Path
    path: Path
    data: dict[str, Any] = field(default_factory=dict)
    body: str = ""
    error: str | None = None
    entry: str | None = None
    parent: Card | None = None
    spec: str = SPEC_06

    @property
    def rel(self) -> str:
        """The card's path relative to the registry root."""
        return self.path.relative_to(self.root).as_posix()

    @property
    def key(self) -> str:
        """Short name: the registry id, `<repo id>` for a repo card, and
        `<repo id>/<test-set id>` for a test-set card."""
        if self.kind == "registry":
            return str(self.data.get("id") or "registry")
        if self.kind == "entry":
            return self.path.stem
        return f"{self.entry}/{self.path.stem}"

    @property
    def strict(self) -> bool:
        """Whether the 0.4 and later rules are errors here, not warnings."""
        return self.spec in STRICT

    @property
    def terms(self) -> dict[str, dict[str, Any]]:
        """The card's terms, keeping only those that are mappings."""
        terms = self.data.get("terms")
        if not isinstance(terms, dict):
            return {}
        return {str(k): v for k, v in terms.items() if isinstance(v, dict)}

    @property
    def absent(self) -> list[str]:
        """Inherited terms the card says its runs do not carry."""
        names = self.data.get("absent")
        if not isinstance(names, list):
            return []
        return [str(n) for n in names]

    @cached_property
    def table(self) -> Table:
        """The card's `## Fields` table (spec 0.6)."""
        return parse_table(self.body)

    def ancestors(self) -> Iterator[Card]:
        """The cards above this one, nearest first."""
        yield from _walk(self.parent)

    def fact(self, key: str) -> Any:
        """A front matter fact: the card's own, else its repo card's."""
        for card in (self, *self.ancestors()):
            if card.kind == "registry":
                break
            if key in card.data:
                return card.data[key]
        return None


@dataclass
class Tree:
    """A registry's cards, in card order."""

    root: Path
    registry: Card
    entries: list[Card]
    test_sets: dict[str, list[Card]]

    def cards(self) -> list[Card]:
        """Every card: the registry, then each repo card followed by its
        test-set cards."""
        out = [self.registry]
        names = sorted({c.path.stem for c in self.entries} | set(self.test_sets))
        by_stem = {c.path.stem: c for c in self.entries}
        for name in names:
            if name in by_stem:
                out.append(by_stem[name])
            out += self.test_sets.get(name, [])
        return out

    def card(self, name: str) -> Card | None:
        """The card a name gives: `[<registry id>/]<repo id>[/<test-set id>]`.

        The registry id alone names the registry card.
        """
        steps = name.strip("/").split("/")
        if steps[0] == self.registry.key:
            if len(steps) == 1:
                return self.registry
            steps = steps[1:]
        key = "/".join(steps)
        for card in self.cards()[1:]:
            if card.key == key:
                return card
        return None


class UniqueKeyLoader(yaml.SafeLoader):
    """A safe YAML loader that rejects a key given twice in one mapping."""

    def construct_mapping(self, node: yaml.Node, deep: bool = False) -> dict:
        """Build a mapping, failing on a repeated key."""
        seen: set[object] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in seen:
                raise yaml.constructor.ConstructorError(
                    None, None, f"duplicate key {key!r}", key_node.start_mark
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def yaml_message(exc: yaml.YAMLError) -> str:
    """A one-line YAML error, with its line in the card."""
    if isinstance(exc, yaml.MarkedYAMLError) and exc.problem_mark is not None:
        return f"front matter line {exc.problem_mark.line + 2}: {exc.problem}"
    return f"front matter: {str(exc).splitlines()[0]}"


def split_card(text: str) -> tuple[dict[str, Any], str]:
    """Return a card's front matter, as JSON-compatible data, and its body."""
    if not text.startswith("---\n"):
        raise ValueError("no front matter")
    head, sep, body = text[4:].partition("\n---\n")
    if not sep:
        if text[4:].rstrip("\n").endswith("\n---"):
            head, body = text[4:].rstrip("\n")[:-4], ""
        else:
            raise ValueError("front matter not closed")
    try:
        data = yaml.load(head, Loader=UniqueKeyLoader)  # a SafeLoader
    except (TypeError, ValueError) as exc:  # a YAML date that is no date
        raise ValueError(f"front matter: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("front matter is not a mapping")
    # YAML reads dates as date objects; the schemas expect ISO strings.
    return json.loads(json.dumps(data, default=str)), body


def load_card(kind: str, root: Path, path: Path, entry: str | None = None) -> Card:
    """Read one card; a card that cannot be read carries its error."""
    card = Card(kind=kind, root=root, path=path, entry=entry)
    try:
        card.data, card.body = split_card(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        card.error = yaml_message(exc)
    except (OSError, ValueError) as exc:
        card.error = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
    return card


def link_test_sets(
    entry: Card | None, registry: Card, cards: list[Card], chain: bool
) -> None:
    """Point each test-set card at its repo card; up to 0.5 (`chain`) at its
    `parent` part instead where it names one, breaking cycles."""
    top = entry if entry is not None else registry
    by_id = {c.data.get("id"): c for c in cards if c.data.get("id") is not None}
    for card in cards:
        parent = card.data.get("parent") if chain else None
        found = by_id.get(parent) if isinstance(parent, str) else None
        card.parent = found if found is not None and found is not card else top
    for card in cards:
        if any(each is card for each in _walk(card.parent)):
            card.parent = top


def _walk(card: Card | None) -> Iterator[Card]:
    """Follow parent links from a card, stopping at the first repeat."""
    seen: set[int] = set()
    while card is not None and id(card) not in seen:
        yield card
        seen.add(id(card))
        card = card.parent


def load_tree(root: Path) -> Tree:
    """Read every card of the registry at root and link the tree."""
    registry = load_card("registry", root, root / "registry.md")
    entries_dir = root / "entries"
    entries: list[Card] = []
    test_sets: dict[str, list[Card]] = {}
    chain = str(registry.data.get("registry")) in (*SPECS_03, SPEC_04, SPEC_05)
    if entries_dir.is_dir():
        for path in sorted(entries_dir.glob("*.md")):
            card = load_card("entry", root, path, entry=path.stem)
            card.parent = registry
            entries.append(card)
        by_stem = {c.path.stem: c for c in entries}
        for folder in sorted(p for p in entries_dir.iterdir() if p.is_dir()):
            group = [
                load_card(TEST_SET, root, path, entry=folder.name)
                for path in sorted(folder.glob("*.md"))
            ]
            link_test_sets(by_stem.get(folder.name), registry, group, chain)
            test_sets[folder.name] = group
    tree = Tree(root=root, registry=registry, entries=entries, test_sets=test_sets)
    assign_specs(tree)
    return tree


def assign_specs(tree: Tree) -> None:
    """Pick each card's rules from the registry card's spec version.

    A registry of 0.1 to 0.3 is checked by the 0.3 rules, a 0.4 or 0.5
    registry by its own, and any other by 0.6's. Under a 0.4 or 0.5 registry a
    part may declare an older spec, 0.3 or 0.4, and is checked by that spec's
    rules; under a 0.6 registry every card is checked as 0.6.
    """
    declared = str(tree.registry.data.get("registry"))
    if declared in SPECS_03:
        spec = SPEC_03
    elif declared in (SPEC_04, SPEC_05):
        spec = declared
    else:
        spec = SPEC_06
    for card in tree.cards():
        card.spec = spec
        if spec in (SPEC_04, SPEC_05) and card.kind == TEST_SET:
            declared_part = str(card.data.get("part"))
            if declared_part in SPECS_03:
                card.spec = SPEC_03
            elif declared_part == SPEC_04:
                card.spec = SPEC_04


def version_key(card: Card) -> str | None:
    """The front matter key that states a card's spec version, if it has one:
    `registry`, and on a test-set card `test_set`, or `part` up to 0.5."""
    if card.kind == "registry":
        return "registry"
    if card.kind == TEST_SET:
        return TEST_SET if card.spec == SPEC_06 else "part"
    return None


def definer(card: Card, name: str, above_only: bool = False) -> Card | None:
    """The highest card on the chain that gives term `name` a definition."""
    chain = list(card.ancestors()) if above_only else [card, *card.ancestors()]
    found = None
    for each in chain:
        if "definition" in each.terms.get(name, {}):
            found = each
    return found
