"""Resolve a registry card: its fields, its runs and their values.

The resolver behind `q8020-reg terms` and `q8020-reg extract`. Like the
validator it is generic: the cards say which fields apply to a card, where
its runs are in a local checkout of its data repo, and where each value sits
in a run. At spec 0.6 a card's fields are the rows of its own `## Fields`
table, and a run belongs to the test-set card whose scope matches it most
closely; up to 0.5 they are the terms of its chain, which it reads so that
`q8020-reg migrate` can carry them over. It only reads the
checkout, and never the network.
"""

from __future__ import annotations

import csv
import json
import os
import re
import warnings
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from .cards import SPEC_06, TEST_SET, Card, Tree
from .fields import REDUCES, parse_where, render_where, typed_value
from .fields import parse_path as _parse_path
from .vocab import VOCABULARY, collect_terms, fold

COMMIT_RE = re.compile(r"[0-9a-fA-F]{7,40}")
NOTHING: Any = object()  # what a locator returns when it finds no value


class ResolveError(Exception):
    """A card error, an unknown card, or two test-set cards claiming one run."""


class ResolveWarning(UserWarning):
    """Something the resolver works around: a bad file, another commit."""


@dataclass(frozen=True)
class ResolvedTerm:
    """A term that applies to a card, and how the card's runs locate it."""

    name: str
    definition: str
    unit: str
    ucum: str | None
    datatype: str
    uri: str
    defined_in: str  # card key
    located: str  # "value", "from" or "absent"
    located_by: str  # card key
    value: object | None  # when located == "value"
    locators: tuple[dict, ...]  # when located == "from"

    @property
    def where(self) -> str:
        """How it is located: `value=<v>`, `from@<card>` or `absent@<card>`."""
        if self.located == "value":
            return f"value={_text(self.value)}"
        return f"{self.located}@{self.located_by}"

    def as_dict(self) -> dict[str, object]:
        """The fields `q8020-reg terms` prints, in its order."""
        return {
            "name": self.name,
            "definition": self.definition,
            "unit": self.unit,
            "ucum": self.ucum,
            "datatype": self.datatype,
            "uri": self.uri,
            "defined_in": self.defined_in,
            "located": self.where,
        }


@dataclass(frozen=True)
class Field:
    """A field of a card's runs, as the card's row gives it."""

    name: str
    meaning: str
    unit: str
    ucum: str | None
    type: str
    where: str
    card: str  # key of the card whose row this is
    located: str  # "from" or "value"
    value: object | None  # when located == "value"
    locators: tuple[dict, ...]  # when located == "from"

    def as_dict(self) -> dict[str, object]:
        """The fields `q8020-reg terms` prints, in its order."""
        return {
            "field": self.name,
            "meaning": self.meaning,
            "unit": self.unit,
            "ucum": self.ucum,
            "type": self.type,
            "where": self.where,
            "card": self.card,
        }


def field_of(term: ResolvedTerm) -> Field:
    """A 0.5 term that a card locates, as the field a 0.6 row would give."""
    return Field(
        name=term.name,
        meaning=term.definition,
        unit=term.unit,
        ucum=term.ucum,
        type=term.datatype,
        where=render_where(term.located, term.value, term.locators),
        card=term.located_by,
        located=term.located,
        value=term.value,
        locators=term.locators,
    )


CardTerm = ResolvedTerm | Field  # what resolves a card: a 0.5 term, a 0.6 field


@dataclass(frozen=True)
class Run:
    """One run of a data repo, and the card it belongs to."""

    path: str  # relative to the data root, POSIX
    card: str  # card key
    is_file: bool


@dataclass
class CardSummary:
    """One card's coverage: its runs, and per term the runs with a value.

    A term maps to a count of runs, or to "absent" or "not-located".
    """

    key: str
    runs: int
    terms: dict[str, int | str] = field(default_factory=dict)
    empty: list[str] = field(default_factory=list)


@dataclass
class Summary:
    """Coverage of a card and the cards below it, and any stats warning (to 0.5)."""

    cards: list[CardSummary] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        """The text `q8020-reg extract --summary` prints."""
        out: list[str] = []
        shown: set[str] = set()
        for card in self.cards:
            out.append(f"CARD {card.key} runs={card.runs}")
            for name, found in card.terms.items():
                if isinstance(found, int):
                    out.append(f"  {name} {found}/{card.runs}")
                else:
                    out.append(f"  {name} {found}")
            for folder in card.empty:
                if folder not in shown:
                    shown.add(folder)
                    out.append(f"EMPTY {folder}")
        return out + self.warnings


def card_terms(tree: Tree, card: str) -> list[CardTerm]:
    """What a card's runs are resolved by: up to 0.5 its terms, in vocabulary
    order and with those it declares absent; at 0.6 its fields."""
    resolver = _Resolver(tree, None)
    return resolver.terms(resolver.card(card))


def card_fields(tree: Tree, card: str) -> list[Field]:
    """The fields of a card's runs, as `q8020-reg terms` lists them.

    At 0.6 the rows of the card's own table, in table order. Up to 0.5 the
    terms the card locates, in vocabulary order.
    """
    out = []
    for term in card_terms(tree, card):
        if isinstance(term, Field):
            out.append(term)
        elif term.located != "absent":
            out.append(field_of(term))
    return out


def find_runs(tree: Tree, card: str, data: Path) -> list[Run]:
    """A card's runs in the checkout at data; a repo card's include those of
    its test-set cards (R2)."""
    resolver = _Resolver(tree, data)
    return resolver.runs_under(resolver.card(card))


def extract_names(tree: Tree, card: str) -> list[str]:
    """The value names extract gives a card's runs: the card's fields, then
    at 0.6, on a repo card, those of each test-set card not named yet."""
    resolver = _Resolver(tree, None)
    top = resolver.card(card)
    names: list[str] = []
    for each in resolver.below(top) if top.spec == SPEC_06 else [top]:
        names += [t.name for t in resolver.terms(each) if t.name not in names]
    return names


def extract(tree: Tree, card: str, data: Path) -> Iterator[dict[str, object]]:
    """One `{run, card, values}` per run, each run's values those of its own
    card, keyed by extract_names (R3); None where its card has no such field.

    Card and run errors are raised here; file warnings come as rows are made.
    """
    resolver = _Resolver(tree, data)
    top = resolver.card(card)
    names = extract_names(tree, card)
    runs = resolver.runs_under(top)
    for run in runs:
        resolver.terms(resolver.card(run.card))
    return _rows(resolver, runs, names)


def _rows(
    resolver: _Resolver, runs: list[Run], names: list[str]
) -> Iterator[dict[str, object]]:
    """The rows of extract, made one run at a time."""
    for run in runs:
        values = resolver.values(run)
        yield {
            "run": run.path,
            "card": run.card,
            "values": {n: values.get(n) for n in names},
        }


def summarize(tree: Tree, card: str, data: Path) -> Summary:
    """Coverage of a card and each card below it (R4).

    Up to spec 0.5 an entry's stats.runs is checked against the runs found
    (R5); at 0.6 a data entry has no stats, its check record gives its runs.
    """
    resolver = _Resolver(tree, data)
    top = resolver.card(card)
    runs = resolver.runs_under(top)
    values = {run.path: resolver.values(run) for run in runs}
    summary = Summary()
    for each in resolver.below(top):
        mine = [run for run in runs if resolver.under(run, each)]
        found: dict[str, int | str] = {}
        for term in resolver.terms(each):
            if term.located == "absent":
                found[term.name] = "absent"
            elif term.located == "from" and not term.locators:
                found[term.name] = "not-located"
            else:
                found[term.name] = sum(
                    values[run.path].get(term.name) is not None for run in mine
                )
        summary.cards.append(
            CardSummary(each.key, len(mine), found, resolver.empty(each))
        )
    stats = top.data.get("stats") if top.spec != SPEC_06 else None
    declared = stats.get("runs") if isinstance(stats, dict) else None
    if top.kind == "entry" and isinstance(declared, int) and declared != len(runs):
        summary.warnings.append(
            f"WARN {top.key}: stats.runs {declared} != {len(runs)} found"
        )
    return summary


def run_fields(tree: Tree, card: str, data: Path) -> list[tuple[Run, list[CardTerm]]]:
    """Each run of a card and the cards under it, with its own card's fields."""
    resolver = _Resolver(tree, data)
    runs = resolver.runs_under(resolver.card(card))
    return [(run, resolver.terms(resolver.card(run.card))) for run in runs]


def path_matches(pattern: str, rel: str) -> bool:
    """Whether a relative POSIX path matches a glob, `**` any folders."""
    return _path_rx(pattern).fullmatch(rel) is not None


class _Resolver:
    """One registry tree and one data checkout, each card resolved once."""

    def __init__(self, tree: Tree, data: Path | None) -> None:
        self.tree = tree
        self.data = data
        self.fs = Listing(data) if data is not None else None
        self.defined = collect_terms(tree)
        self.url = str(tree.registry.data.get("url", "")).rstrip("/")
        self._terms: dict[int, list[CardTerm]] = {}
        self._found: dict[int, dict[str, bool]] = {}
        self._bases: dict[int, list[str]] = {}
        self._runs: dict[int, dict[str, Run]] = {}
        self._cards: dict[str, Card] = {}

    def card(self, name: str) -> Card:
        """The card a name gives, or a ResolveError."""
        hit = self._cards.get(name)
        if hit is None:
            hit = self.tree.card(name)
            if hit is None:
                raise ResolveError(f"{name}: no such card in {self.tree.root}")
            if hit.error is not None:
                raise ResolveError(f"{hit.rel}: {hit.error}")
            self._cards[name] = hit
        return hit

    def below(self, top: Card) -> list[Card]:
        """The card and every card under it, in card order."""
        return [c for c in self.tree.cards() if _on_chain(top, c)]

    def under(self, run: Run, top: Card) -> bool:
        """Whether a run belongs to the card or a card under it."""
        return _on_chain(top, self.card(run.card))

    # Terms and fields (R1)

    def terms(self, card: Card) -> list[CardTerm]:
        """The terms that apply to a card, in vocabulary order; at 0.6 its
        fields."""
        hit = self._terms.get(id(card))
        if hit is not None:
            return hit
        if card.spec == SPEC_06:
            out = self._fields(card)
            self._terms[id(card)] = out
            return out
        chain = [card, *card.ancestors()]
        out: list[CardTerm] = []
        for term in self.defined:
            if not any(c is term.card for c in chain):
                continue
            hit_ = _locate(chain, term.name)
            if hit_ is None:
                continue
            how, by, given = hit_
            f = term.fields
            ucum = f.get("ucum")
            uri = f.get("uri") or f"{self.url}/blob/main/{VOCABULARY}#{term.anchor}"
            locators: tuple[dict, ...] = ()
            if how == "from":
                locators = _locators(by, term.name, given.get("from"))
            out.append(
                ResolvedTerm(
                    name=term.name,
                    definition=fold(f.get("definition", "")),
                    unit=fold(f.get("unit", "")),
                    ucum=None if ucum is None else fold(ucum),
                    datatype=fold(f.get("datatype", "")),
                    uri=fold(uri),
                    defined_in=term.card.key,
                    located=how,
                    located_by=by.key,
                    value=given.get("value") if how == "value" else None,
                    locators=locators,
                )
            )
        self._terms[id(card)] = out
        return out

    def _fields(self, card: Card) -> list[Field]:
        """The rows of a 0.6 card's own table."""
        if card.kind == "registry":
            return []
        if card.table.problems:
            raise ResolveError(f"{card.rel}: {card.table.problems[0]}")
        out = []
        seen: set[str] = set()
        for row in card.table.rows:
            name = row.name
            if name in seen:
                raise ResolveError(f"{card.rel}: fields/{name}: given twice")
            seen.add(name)
            try:
                where = parse_where(row.where)
                value = (
                    typed_value(where.value, row.type)
                    if where.kind == "value"
                    else None
                )
            except ValueError as exc:
                raise ResolveError(f"{card.rel}: fields/{name}: {exc}") from exc
            out.append(
                Field(
                    name=name,
                    meaning=row.meaning,
                    unit=row.unit,
                    ucum=row.ucum or None,
                    type=row.type,
                    where=row.where,
                    card=card.key,
                    located=where.kind,
                    value=value,
                    locators=where.locators,
                )
            )
        return out

    # Runs (R2)

    def runs_under(self, top: Card) -> list[Run]:
        """The runs of a card and the cards under it, sorted by path."""
        if top.kind == "registry":
            raise ResolveError(f"{top.key}: the registry card has no runs")
        entry = top if top.kind == "entry" else self.tree.card(str(top.entry))
        if entry is None or entry.kind != "entry":
            raise ResolveError(f"{top.rel}: its repo card {top.entry} is missing")
        runs = self._assign(entry)
        return [runs[p] for p in sorted(runs) if self.under(runs[p], top)]

    def _assign(self, entry: Card) -> dict[str, Run]:
        """Every run of a repo card, given to the test-set card that finds it
        and whose scope matches it most closely, else to the repo card. Up to
        0.5, to the deepest part that finds it."""
        hit = self._runs.get(id(entry))
        if hit is not None:
            return hit
        self._check_ref(entry)
        finders: dict[str, list[Card]] = {}
        kinds: dict[str, bool] = {}
        for card in [entry, *self.tree.test_sets.get(entry.key, [])]:
            if card.error is not None:
                raise ResolveError(f"{card.rel}: {card.error}")
            for path, is_file in self._find(card).items():
                finders.setdefault(path, []).append(card)
                kinds[path] = is_file
        runs: dict[str, Run] = {}
        for path in sorted(finders):
            cards = [c for c in finders[path] if c is not entry] or [entry]
            if entry.spec == SPEC_06:
                owner = self._closest(path, cards)
            else:
                owner = max(cards, key=lambda c: len(list(c.ancestors())))
                for other in cards:
                    if not _on_chain(other, owner):
                        a, b = sorted((owner.key, other.key))
                        raise ResolveError(
                            f"run {path} is found by both {a} and {b}, and "
                            "neither test-set card is above the other"
                        )
            runs[path] = Run(path, owner.key, kinds[path])
        self._runs[id(entry)] = runs
        return runs

    def _closest(self, path: str, cards: list[Card]) -> Card:
        """The card whose scope folder holding the run is the deepest."""
        if len(cards) == 1:
            return cards[0]

        def depth(card: Card) -> int:
            held = [
                b for b in self.bases(card) if not b or path == b or _within(path, b)
            ]
            return max((b.count("/") + 1 for b in held if b), default=0)

        ranked = sorted(cards, key=depth, reverse=True)
        if depth(ranked[0]) == depth(ranked[1]):
            a, b = sorted((ranked[0].key, ranked[1].key))
            raise ResolveError(
                f"run {path} is found by both {a} and {b}, whose scopes match "
                "it equally closely"
            )
        return ranked[0]

    def _check_ref(self, entry: Card) -> None:
        """Warn when the card pins a commit the checkout is not at."""
        ref = entry.data.get("ref")
        if not isinstance(ref, str) or not COMMIT_RE.fullmatch(ref):
            return
        head = _git_head(self.data) if self.data is not None else None
        if head is not None and not head.lower().startswith(ref.lower()):
            warnings.warn(
                f"{entry.key}: the card's ref is {ref}, but the data checkout "
                f"is at {head}; finding runs anyway",
                ResolveWarning,
                stacklevel=4,
            )

    def bases(self, card: Card) -> list[str]:
        """Where a card's run globs start: the repo root, or each scope folder."""
        hit = self._bases.get(id(card))
        if hit is not None:
            return hit
        if card.kind != TEST_SET:
            out = [""]
        else:
            out = []
            for pattern in _strings(card.data.get("scope")):
                found = self._fs().glob("", pattern, "dir")
                if not found:
                    warnings.warn(
                        f"{card.key}: scope {pattern} matches no folder",
                        ResolveWarning,
                        stacklevel=4,
                    )
                out += [f for f in found if f not in out]
        self._bases[id(card)] = out
        return out

    def _find(self, card: Card) -> dict[str, bool]:
        """The runs one card's rule finds inside its bases: path to is_file."""
        hit = self._found.get(id(card))
        if hit is not None:
            return hit
        out: dict[str, bool] = {}
        rule = runs_rule(card)
        if rule is not None:
            exclude = [_path_rx(p) for p in _strings(rule.get("exclude"))]
            fs = self._fs()

            def kept(rel: str) -> bool:
                return not any(x.fullmatch(rel) for x in exclude)

            for base in self.bases(card):
                cut = len(base) + 1 if base else 0
                for pattern in _strings(rule.get("marker")):
                    for path in fs.glob(base, pattern, "any"):
                        run = path.rpartition("/")[0]
                        if kept(path[cut:]) and (run == base or kept(run[cut:])):
                            out[run or "."] = False
                for pattern in _strings(rule.get("files")):
                    for path in fs.glob(base, pattern, "file"):
                        if kept(path[cut:]):
                            out[path] = True
        self._found[id(card)] = out
        return out

    def empty(self, card: Card) -> list[str]:
        """Immediate subfolders of a test-set card's scope folders that hold
        no run."""
        if card.kind != TEST_SET:
            return []
        entry = self.tree.card(str(card.entry))
        held: set[str] = set()
        for path in self._assign(entry) if entry is not None else {}:
            steps = path.split("/")
            held.update("/".join(steps[: i + 1]) for i in range(len(steps)))
        out = []
        for base in self.bases(card):
            for name in self._fs().list(base)[0]:
                folder = f"{base}/{name}" if base else name
                if folder not in held:
                    out.append(folder)
        return out

    def _fs(self) -> Listing:
        if self.fs is None:
            raise ResolveError("finding runs needs a data checkout")
        return self.fs

    # Values (R3)

    def values(self, run: Run) -> dict[str, object]:
        """A run's value for each term of its card; None where none is found."""
        files: dict[tuple[str, bool], Any] = {}
        out: dict[str, object] = {}
        for term in self.terms(self.card(run.card)):
            if term.located == "value":
                out[term.name] = term.value
                continue
            found = NOTHING
            if term.located == "from":
                for loc in term.locators:
                    found = self._value(run, loc, files)
                    if found is not NOTHING:
                        break
            out[term.name] = None if found is NOTHING else found
        return out

    def _value(self, run: Run, loc: dict, files: dict) -> object:
        """What one locator finds in a run, reduced; NOTHING if nothing."""
        base = run.path.rpartition("/")[0] if run.is_file else run.path
        base = "" if base == "." else base
        pattern = loc.get("file")
        if pattern is None:
            if not run.is_file:
                return NOTHING
            paths = [run.path]
        else:
            paths = self._fs().glob(base, str(pattern), "file")
        as_csv = "column" in loc
        found: list[object] = []
        read = False
        for path in paths:
            doc = self._read(path, as_csv, files)
            if doc is NOTHING:
                continue
            read = True
            if as_csv:
                found += _column(doc, str(loc["column"]), loc.get("where"))
            else:
                nodes = _select(doc, _parse_path(str(loc.get("path", "$"))))
                found += [v for v in nodes if v is not None]
        return _reduce(str(loc.get("reduce", "first")), found, read)

    def _read(self, path: str, as_csv: bool, files: dict) -> Any:
        """One file of a run, parsed once per run; NOTHING if it will not parse."""
        key = (path, as_csv)
        if key in files:
            return files[key]
        assert self.data is not None
        doc: Any = NOTHING
        try:
            with (self.data / path).open(encoding="utf-8", newline="") as fh:
                doc = _csv_rows(fh) if as_csv else json.load(fh)
        except json.JSONDecodeError as exc:
            _warn(f"{path}: not valid JSON ({exc.msg}, line {exc.lineno})")
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            what = "CSV" if as_csv else "JSON"
            _warn(f"{path}: cannot read it as {what} ({exc})")
        files[key] = doc
        return doc


class Listing:
    """Directory listings of a data checkout, each read once."""

    def __init__(self, root: Path) -> None:
        """List the checkout at root."""
        self.root = root
        self._seen: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {}

    def list(self, rel: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """The sorted subfolders and files of a folder; `.git` left out."""
        hit = self._seen.get(rel)
        if hit is None:
            dirs: list[str] = []
            files: list[str] = []
            try:
                with os.scandir(self.root / rel if rel else self.root) as it:
                    for entry in it:
                        if entry.name == ".git":
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            dirs.append(entry.name)
                        elif entry.is_file():
                            files.append(entry.name)
            except OSError:
                pass
            hit = (tuple(sorted(dirs)), tuple(sorted(files)))
            self._seen[rel] = hit
        return hit

    def glob(self, base: str, pattern: str, kind: str) -> list[str]:
        """Paths under base matching pattern, relative to the root, sorted.

        kind is "file", "dir" or "any". `**` matches zero or more folders.
        """
        steps = [s for s in pattern.split("/") if s not in ("", ".")]
        found: set[str] = set()
        if steps:
            self._step(base, steps, 0, kind, found)
        return sorted(found)

    def _step(self, rel: str, steps: list[str], i: int, kind: str, found: set) -> None:
        dirs, files = self.list(rel)
        step = steps[i]
        last = i == len(steps) - 1
        if step == "**":
            if last:
                self._everything(rel, kind, found)
                return
            self._step(rel, steps, i + 1, kind, found)
            for name in dirs:
                self._step(_join(rel, name), steps, i, kind, found)
            return
        if not last:
            names = (step,) if step in dirs else ()
            if _magic(step):
                names = tuple(n for n in dirs if _segment(step).fullmatch(n))
            for name in names:
                self._step(_join(rel, name), steps, i + 1, kind, found)
            return
        pool = {"file": files, "dir": dirs}.get(kind, dirs + files)
        if _magic(step):
            found.update(_join(rel, n) for n in pool if _segment(step).fullmatch(n))
        elif step in pool:
            found.add(_join(rel, step))

    def _everything(self, rel: str, kind: str, found: set) -> None:
        """A trailing `**`: the folder and all below it."""
        dirs, files = self.list(rel)
        if kind != "file" and rel:
            found.add(rel)
        if kind != "dir":
            found.update(_join(rel, n) for n in files)
        for name in dirs:
            self._everything(_join(rel, name), kind, found)


def _join(rel: str, name: str) -> str:
    return f"{rel}/{name}" if rel else name


def _magic(step: str) -> bool:
    return any(c in step for c in "*?[")


def _glob_rx(step: str) -> str:
    """A regex for one glob segment: `*`, `?` and `[...]` within a name."""
    out: list[str] = []
    i = 0
    while i < len(step):
        c = step[i]
        if c == "*":
            out.append("[^/]*")
        elif c == "?":
            out.append("[^/]")
        elif c == "[":
            j = i + 1
            if j < len(step) and step[j] in "!^":
                j += 1
            if j < len(step) and step[j] == "]":
                j += 1
            j = step.find("]", j)
            if j < 0:
                out.append(re.escape(c))
            else:
                body = step[i + 1 : j].replace("\\", "\\\\")
                if body[:1] in ("!", "^"):
                    body = "^" + body[1:]
                out.append(f"[{body}]")
                i = j
        else:
            out.append(re.escape(c))
        i += 1
    return "".join(out)


@lru_cache(maxsize=None)
def _segment(step: str) -> re.Pattern[str]:
    return re.compile(_glob_rx(step))


@lru_cache(maxsize=None)
def _path_rx(pattern: str) -> re.Pattern[str]:
    """A regex for a whole relative path, `**` matching zero or more folders."""
    steps = [s for s in pattern.split("/") if s not in ("", ".")]
    out = ""
    after_stars = False
    for i, step in enumerate(steps):
        if step == "**":
            if i == len(steps) - 1:
                out += "(?:/.*)?" if i else ".*"
            else:
                out += ("/" if i and not after_stars else "") + "(?:[^/]+/)*"
                after_stars = True
            continue
        if i and not after_stars:
            out += "/"
        out += _glob_rx(step)
        after_stars = False
    return re.compile(out)


def _within(path: str, folder: str) -> bool:
    """Whether a relative path lies inside a folder."""
    return path.startswith(folder + "/")


def _on_chain(top: Card, card: Card) -> bool:
    """Whether top is card or a card above it."""
    return any(c is top for c in (card, *card.ancestors()))


def _locate(chain: list[Card], name: str) -> tuple[str, Card, dict] | None:
    """The nearest card on a chain that locates a term or declares it absent."""
    for card in chain:
        given = card.terms.get(name, {})
        if "value" in given:
            return "value", card, given
        if "from" in given:
            return "from", card, given
        if name in card.absent:
            return "absent", card, {}
    return None


def _locators(card: Card, name: str, given: object) -> tuple[dict, ...]:
    """A term's `from` list, each locator checked enough to be used."""
    if not isinstance(given, list):
        return ()
    out = []
    for loc in given:
        if not isinstance(loc, dict):
            continue
        reduce = str(loc.get("reduce", "first"))
        if reduce not in REDUCES:
            raise ResolveError(f"{card.rel}: term {name}: unknown reduce {reduce}")
        if "column" not in loc:
            try:
                _parse_path(str(loc.get("path", "$")))
            except ValueError as exc:
                raise ResolveError(f"{card.rel}: term {name}: {exc}") from exc
        out.append(loc)
    return tuple(out)


def runs_rule(card: Card) -> dict | None:
    """The `runs` rule of the card, else of the nearest card above it: at 0.6
    a test-set card's repo card."""
    for each in (card, *card.ancestors()):
        if each.kind == "registry":
            break
        rule = each.data.get("runs")
        if isinstance(rule, dict):
            return rule
    return None


def _strings(value: object) -> list[str]:
    """A glob or list of globs, as a list."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(v) for v in value if isinstance(v, (str, int, float))]
    return []


def _select(doc: object, steps: tuple[tuple, ...]) -> list[object]:
    """Every node a parsed JSONPath selects in a document, in order."""
    nodes = [doc]
    for step in steps:
        nxt: list[object] = []
        for node in nodes:
            if step[0] == "key":
                if isinstance(node, dict) and step[1] in node:
                    nxt.append(node[step[1]])
            elif step[0] == "idx":
                if isinstance(node, list) and -len(node) <= step[1] < len(node):
                    nxt.append(node[step[1]])
            elif isinstance(node, list):
                nxt.extend(node)
            elif isinstance(node, dict):
                nxt.extend(node.values())
        nodes = nxt
    return nodes


def _number(cell: str) -> object:
    """A CSV cell as an int or float where it reads as one, else the text."""
    for kind in (int, float):
        try:
            return kind(cell)
        except ValueError:
            pass
    return cell


def _csv_rows(fh: Any) -> list[dict]:
    """A CSV file's rows, keyed by its header names without their spaces."""
    return [
        {k.strip() if isinstance(k, str) else k: v for k, v in row.items()}
        for row in csv.DictReader(fh)
    ]


def _column(rows: list[dict], column: str, where: object) -> list[object]:
    """A CSV column's non-empty cells, in rows that pass the `where` filters.

    Header names are matched without their surrounding spaces.
    """
    filters = where.items() if isinstance(where, dict) else ()
    out = []
    for row in rows:
        if all(_same(row.get(str(k).strip()), v) for k, v in filters):
            cell = row.get(column.strip())
            if cell is not None and cell.strip():
                out.append(_number(cell))
    return out


def _same(cell: str | None, want: object) -> bool:
    if cell is None:
        return False
    if cell == str(want) or cell.strip() == str(want):
        return True
    return isinstance(want, (int, float)) and _number(cell) == want


def _reduce(how: str, found: list[object], read: bool) -> object:
    """Reduce what a locator found; count is 0 over files with no match."""
    if how == "count":
        return len(found) if read else NOTHING
    if not found:
        return NOTHING
    if how == "first":
        return found[0]
    nums = sorted(
        v for v in found if isinstance(v, (int, float)) and not isinstance(v, bool)
    )
    if not nums:
        return NOTHING
    if how == "sum":
        return sum(nums)
    if how == "min":
        return nums[0]
    if how == "max":
        return nums[-1]
    mid = len(nums) // 2
    return nums[mid] if len(nums) % 2 else (nums[mid - 1] + nums[mid]) / 2


def _text(value: object) -> str:
    """A value as text: strings as they are, anything else as JSON."""
    return value if isinstance(value, str) else json.dumps(value)


def csv_cell(value: object) -> str:
    """A value as a CSV cell: empty for none, floats by repr."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float, str)):
        return value if isinstance(value, str) else repr(value)
    return json.dumps(value, ensure_ascii=False)


def _warn(message: str) -> None:
    warnings.warn(message, ResolveWarning, stacklevel=3)


def _git_head(root: Path) -> str | None:
    """The commit a git checkout is at, read from its files; None if unknown."""
    dotgit = root / ".git"
    try:
        if dotgit.is_file():
            text = dotgit.read_text(encoding="utf-8").strip()
            if not text.startswith("gitdir:"):
                return None
            gitdir = (root / text[len("gitdir:") :].strip()).resolve()
        elif dotgit.is_dir():
            gitdir = dotgit
        else:
            return None
        head = (gitdir / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref:"):
            return head or None
        ref = head[len("ref:") :].strip()
        common = gitdir
        if (gitdir / "commondir").is_file():
            common = (gitdir / (gitdir / "commondir").read_text().strip()).resolve()
        for where in (gitdir, common):
            if (where / ref).is_file():
                return (where / ref).read_text(encoding="utf-8").strip() or None
        packed = common / "packed-refs"
        if packed.is_file():
            for line in packed.read_text(encoding="utf-8").splitlines():
                sha, _, name = line.partition(" ")
                if name.strip() == ref:
                    return sha
    except OSError:
        return None
    return None
