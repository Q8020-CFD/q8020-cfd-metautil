"""Check a result registry's cards against the spec its registry card names.

Generic: it knows the card kinds and the schemas of spec 0.3 to 0.6, which
ship in schemas/, and takes everything else from the cards. A registry of
spec 0.1 to 0.3 gets the 0.3 schemas and checks as errors and the 0.4 checks
as warnings. A 0.4 or 0.5 registry gets every check of its spec, except on
parts that declare an older one, which are checked by that spec's rules.
A 0.6 registry gets every check of 0.6 on every card: each data card's
`## Fields` table, complete on its own; no `## Fields` on a repo card with
test-set cards; no terms or vocabulary.md; and no `verified` or `stats` on a
data card, which its check record holds. The fields 0.5 retired are warnings
below 0.5 and errors on any card of a 0.5 or 0.6 registry. Links are checked
at every spec; restated front matter is warned of from 0.5.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from urllib.parse import unquote

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from .cards import (
    RETIRED,
    SPEC_03,
    SPEC_04,
    SPEC_05,
    SPEC_06,
    SPECS,
    TEST_SET,
    Card,
    Tree,
    definer,
    load_tree,
)
from .fields import FENCE_RE, HEADING_RE, SECTION, row_problems
from .resolve import ResolveError
from .vocab import (
    FIELDS_HEADING,
    GLOSSARY_RE,
    LOCAL_HEADING,
    SHARED_HEADING,
    VOCABULARY,
    anchor,
    collect_terms,
    field_cards,
    fields_heading,
    glossary_03,
    vocabulary,
)

BODY = {
    "registry": (
        ["Summary", "Membership", "Vocabulary", "License and reuse", "Access"],
        {"Summary", "Membership", "Vocabulary", "License and reuse", "Access"},
    ),
    "entry": (
        [
            "Summary",
            "Access",
            "License and reuse",
            "Provenance",
            "Structure",
            "Terms",
            "Quality and known issues",
            "Related",
        ],
        {"Summary", "Access", "License and reuse", "Provenance"},
    ),
    TEST_SET: (
        [
            "Summary",
            "Provenance",
            "Structure",
            "Terms",
            "Quality and known issues",
            "Related",
        ],
        {"Summary"},
    ),
}
# Spec 0.6: the registry holds no vocabulary, and a data card's Fields
# section, its table, takes the place of Terms. A test-set card must have one;
# so must a data repo card, unless it has test-set cards, when it must not.
BODY_06 = {
    "registry": (
        ["Summary", "Membership", "License and reuse", "Access"],
        {"Summary", "Membership", "License and reuse", "Access"},
    ),
    "entry": (
        [n if n != "Terms" else "Fields" for n in BODY["entry"][0]],
        BODY["entry"][1],
    ),
    TEST_SET: (
        [n if n != "Terms" else "Fields" for n in BODY[TEST_SET][0]],
        BODY[TEST_SET][1] | {"Fields"},
    ),
}
DATA_KIND = "data"  # the repo card kind whose cards state fields, at 0.6
KINDS_05 = ("data", "both")  # those up to 0.5
NONE_STATED = "none-stated"
MEANING = ("definition", "unit", "datatype", "ucum", "qudt", "uri")
COUNTED = ("integer", "number")
UNITLESS = ("string", "boolean", "datetime")
LICENSE_TOKEN_RE = re.compile(r"\(|\)|[^\s()]+")
LICENSE_ID_RE = re.compile(r"[A-Za-z0-9.+\-]+")
LICENSE_OPERATORS = ("AND", "OR", "WITH")
SHOWN = 8
RETIRED_MSG = "retired in spec 0.5; say it in the card's body"
RETIRED_06_MSG = {
    "registry": "retired in spec 0.6; a 0.6 registry holds no fields, each "
    "data card states its own in its ## Fields table",
    "terms": "retired in spec 0.6; state the card's fields in its ## Fields table",
    "absent": "retired in spec 0.6; a card lists only the fields its runs carry",
    "verified": "retired in spec 0.6 on a data card; its entry's check record "
    "says when it was checked",
    "stats": "retired in spec 0.6 on a data card; its check record gives its runs",
    "part": 'gone in spec 0.6; a test-set card begins test_set: "0.6"',
    "parent": "gone in spec 0.6; a test-set card inherits no field, its table "
    "lists every field of its runs",
    "registry_path": "gone in spec 0.6; cards live only in a registry repo",
}
LINKED = ("README.md", VOCABULARY)  # the files beside the cards R16 checks
LINK_RE = re.compile(r"!?\[([^\[\]]*(?:\[[^\[\]]*\][^\[\]]*)*)\]\(\s*([^\s)]*)")
CODE_RE = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)", re.S)
SCHEME_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*:")
RESTATED = ("license", "ref", "doi", "url", "listed", "verified", "issued")
RESTATED_MIN = 4  # shorter values are too common in prose to warn of
IN_URLS = ("url", "doi")  # the fields still sought inside the body's URLs
URL_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://\S+")


@dataclass
class Report:
    """Errors and warnings, each a line naming the file it is about, and the
    DATA and NOTE lines of a data check, printed before them."""

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def error(self, where: str, msg: str) -> None:
        """Record an error."""
        self.errors.append(f"ERROR {where}: {msg}")

    def warn(self, where: str, msg: str) -> None:
        """Record a warning."""
        self.warnings.append(f"WARN {where}: {msg}")

    def rule(self, card: Card, msgs: list[str]) -> None:
        """Record a 0.4 rule's findings: errors if the card is strict.

        On a card under the 0.3 rules they become one warning.
        """
        if not msgs:
            return
        if card.strict:
            for msg in msgs:
                self.error(card.rel, msg)
        else:
            self.warn(card.rel, "0.4 asks: " + "; ".join(msgs))


@lru_cache
def validators(spec: str) -> dict[str, Draft202012Validator]:
    """One validator per card kind for a spec version, resolving $refs.

    The test-set card's schema is part.schema.json up to 0.5.
    """
    base = files(__package__) / "schemas" / spec
    by_name = {
        p.name: json.loads(p.read_text(encoding="utf-8"))
        for p in base.iterdir()
        if p.name.endswith(".schema.json")
    }
    registry = Registry().with_resources(
        (s["$id"], Resource.from_contents(s)) for s in by_name.values()
    )
    kinds = {"part": TEST_SET, "test-set": TEST_SET}
    out = {}
    for name, s in by_name.items():
        stem = name.removesuffix(".schema.json")
        if stem != "defs":
            out[kinds.get(stem, stem)] = Draft202012Validator(
                s, registry=registry, format_checker=FormatChecker()
            )
    return out


def schema_errors(card: Card, spec: str) -> list[str]:
    """The card's front matter against one spec's schema for its kind."""
    v = validators(spec)[card.kind]
    out = []
    for e in sorted(v.iter_errors(card.data), key=lambda e: list(e.path)):
        where = "/".join(map(str, e.path)) or "(card)"
        if isinstance(e.schema, dict) and e.schema.get("not") == {}:  # retired
            if where in RETIRED:
                reason = RETIRED_MSG
            elif spec == SPEC_06 and where in RETIRED_06_MSG:
                key = "registry" if card.kind == "registry" else where
                reason = RETIRED_06_MSG[key]
            else:
                reason = f"not allowed in {spec}"
            out.append(f"{where}: {reason}")
        else:
            out.append(f"{where}: {e.message}")
    return out


def check_retired(card: Card, registry_spec: str, report: Report) -> None:
    """The fields 0.5 retired, on a card whose own schema still allows them.

    Errors on any card of a 0.5 or 0.6 registry (such a card's schema
    reports them itself), warnings under an older registry.
    """
    if card.spec in (SPEC_05, SPEC_06):
        return
    for key in RETIRED:
        if key in card.data:
            if registry_spec in (SPEC_05, SPEC_06):
                report.error(card.rel, f"{key}: {RETIRED_MSG}")
            else:
                report.warn(card.rel, f"{key}: {RETIRED_MSG}")


def check_schema(card: Card, report: Report) -> None:
    """Schema errors, and on a 0.3 card the 0.4 schema's findings as warnings."""
    for msg in schema_errors(card, card.spec):
        report.error(card.rel, msg)
    if card.spec == SPEC_03:
        version_key = "registry" if card.kind == "registry" else "part"
        extra = [
            m
            for m in schema_errors(card, SPEC_04)
            if not m.startswith(f"{version_key}: ")
        ]
        report.rule(card, extra)


def body_problems(card: Card, test_sets: bool = False) -> list[str]:
    """The card's level-2 sections against its kind's list (R19).

    `test_sets` says a repo card has test-set cards, so needs no Fields.
    """
    order, required = (BODY_06 if card.spec == SPEC_06 else BODY)[card.kind]
    if card.spec == SPEC_06 and card.kind == "entry":
        if card.data.get("kind") == DATA_KIND and not test_sets:
            required = required | {"Fields"}
    problems: list[str] = []
    sections: dict[str, bool] = {}
    current: str | None = None
    fence: str | None = None
    started = False
    loose = False
    last = -1
    for line in card.body.splitlines():
        m = FENCE_RE.match(line)
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            continue
        if m:
            fence = m.group(1)
        h = None if m else HEADING_RE.match(line)
        level = len(h.group(1)) if h else 0
        text = (h.group(2) or "").rstrip("#").strip() if h else ""
        if level == 1:
            if started:
                problems.append(f"'# {text}': a level-1 heading only as line 1")
            started = True
            continue
        if level == 2:
            started = True
            current = text
            if text not in order:
                problems.append(f"unknown section '## {text}'")
            elif order.index(text) <= last:
                problems.append(f"'## {text}' out of order or repeated")
            else:
                last = order.index(text)
            sections.setdefault(text, False)
            continue
        if line.strip():
            started = True
            if current is None:
                loose = True
            else:
                sections[current] = True
    if loose:
        problems.append("text before the first '## ' section")
    for name in order:
        if name in required and name not in sections:
            problems.append(f"missing section '## {name}'")
        elif name in required and not sections[name]:
            problems.append(f"section '## {name}' is empty; write 'None known.'")
    return problems


def license_problem(value: object) -> str | None:
    """Why a license is not an SPDX expression or none-stated, if it is not."""
    if not isinstance(value, str) or value == NONE_STATED:
        return None
    expect_id, depth = True, 0
    for tok in LICENSE_TOKEN_RE.findall(value):
        is_op = tok in LICENSE_OPERATORS
        if tok == "(" and expect_id:
            depth += 1
        elif tok == ")" and not expect_id and depth:
            depth -= 1
        elif is_op and not expect_id:
            expect_id = True
        elif expect_id and not is_op and LICENSE_ID_RE.fullmatch(tok):
            expect_id = False
        else:
            break
    else:
        if not expect_id and not depth:
            return None
    return (
        f"license {value!r} is not an SPDX expression (ids joined only by "
        f"AND, OR or WITH) or {NONE_STATED!r}"
    )


def check_license(card: Card, report: Report) -> None:
    """The license expression, and a warning where none is stated."""
    value = card.data.get("license")
    problem = license_problem(value)
    if problem:
        report.rule(card, [problem])
    if value == NONE_STATED:
        report.warn(
            card.rel,
            "license: none-stated; the holder states no license, so reuse "
            "needs the holder's permission",
        )


def term_problems(card: Card) -> list[str]:
    """R25 and the defining-card rules for each term the card names."""
    found: dict[str, list[str]] = {}
    for name, t in card.terms.items():
        above = definer(card, name, above_only=True)
        if above is not None:
            given = [k for k in MEANING if k in t]
            if given:
                msg = (
                    f"R25: defined on {above.key}, so give only value or "
                    f"from here, not {', '.join(given)}"
                )
                found.setdefault(msg, []).append(name)
            continue
        msgs = []
        if "definition" not in t:
            msgs.append("not defined on this card or above")
        else:
            missing = [k for k in ("unit", "datatype") if k not in t]
            if missing:
                msgs.append(f"defined here without {' or '.join(missing)}")
            dt = t.get("datatype")
            if dt in COUNTED and "ucum" not in t:
                msgs.append(f"datatype {dt} needs ucum")
            if dt in UNITLESS and t.get("unit") != "none":
                msgs.append(f"datatype {dt} needs unit none")
            if dt in UNITLESS and "ucum" in t:
                msgs.append(f"datatype {dt} takes no ucum")
        for msg in msgs:
            found.setdefault(msg, []).append(name)
    if card.strict:
        return [f"terms/{n}: {msg}" for msg, names in found.items() for n in names]
    return [f"terms {_names(names)}: {msg}" for msg, names in found.items()]


def field_problems(card: Card, test_sets: bool = False) -> list[str]:
    """A 0.6 card's Fields table: its form and each row, the card's own and
    complete (R1, R2). `test_sets` says a repo card has test-set cards, so
    states no fields."""
    table = card.table
    if card.kind == "registry":
        return []
    if card.kind == "entry" and test_sets:
        if not table.found:
            return []
        return [
            f"## {SECTION}: a repo card with test-set cards has no {SECTION} "
            "section; each test-set card lists every field of its runs"
        ]
    out = list(table.problems)
    seen: set[str] = set()
    for row in table.rows:
        msgs = row_problems(row)
        if row.name in seen:
            msgs.append("given twice in this table")
        seen.add(row.name)
        out += [f"fields/{row.name or '(no name)'}: {m}" for m in msgs]
    return out


def version_problems(card: Card) -> list[str]:
    """A 0.6 test-set card's front matter begins `test_set: "0.6"` (R2)."""
    if card.kind != TEST_SET or TEST_SET not in card.data:
        return []
    if next(iter(card.data)) == TEST_SET:
        return []
    return [f'{TEST_SET}: the front matter begins {TEST_SET}: "{SPEC_06}"']


def absent_problems(card: Card) -> list[str]:
    """Names in `absent` the card does not inherit, or also locates (R7)."""
    problems = []
    for name in card.absent:
        given = card.terms.get(name, {})
        if "value" in given or "from" in given:
            problems.append(f"absent/{name}: also located on this card")
            continue
        above = None
        for each in card.ancestors():
            t = each.terms.get(name, {})
            if "value" in t or "from" in t or name in each.absent:
                above = each
                break
        if above is None:
            problems.append(f"absent/{name}: not inherited; no card above locates it")
        elif name in above.absent:
            problems.append(f"absent/{name}: already absent on {above.key}")
    return problems


def _code_blanked(text: str) -> str:
    """The text with fenced blocks and code spans blanked, lines kept."""
    out: list[str] = []
    fence: str | None = None
    for line in text.split("\n"):
        m = FENCE_RE.match(line)
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            out.append("")
            continue
        if m:
            fence = m.group(1)
            out.append("")
            continue
        out.append(line)
    return CODE_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), "\n".join(out))


def headings(text: str) -> set[str]:
    """The GitHub anchors of a Markdown file's headings, outside fences."""
    found = set()
    for line in _code_blanked(text).splitlines():
        h = HEADING_RE.match(line)
        if h and h.group(2):
            found.add(anchor(h.group(2).rstrip("#").strip()))
    return found


def link_problems(root: Path, rel: str, text: str, anchors: set[str]) -> list[str]:
    """Relative links in one file whose file, or vocabulary.md heading, is
    missing (R16). Links with a scheme are not followed."""
    problems = []
    top = Path(os.path.normpath(root.absolute()))
    folder = (root / rel).parent
    for m in LINK_RE.finditer(_code_blanked(text)):
        target = m.group(2).strip("<>")
        if not target or SCHEME_RE.match(target):
            continue
        path, _, frag = target.partition("#")
        path = unquote(path.split("?")[0])
        if path.startswith("/"):
            dest = root / path.lstrip("/")
        elif path:
            dest = folder / path
        else:
            dest = root / rel
        full = Path(os.path.normpath(dest.absolute()))
        try:
            inside = full.relative_to(top).as_posix()
        except ValueError:
            problems.append(f"link {target}: outside the registry")
            continue
        if not full.exists():
            problems.append(f"link {target}: no such file")
        elif inside == VOCABULARY and frag and unquote(frag) not in anchors:
            problems.append(f"link {target}: no heading #{frag} in {VOCABULARY}")
    return problems


def check_links(tree: Tree, report: Report) -> None:
    """Every relative link in the cards, README.md and vocabulary.md (R16)."""
    root = tree.root
    vpath = root / VOCABULARY
    anchors = headings(vpath.read_text(encoding="utf-8")) if vpath.is_file() else set()
    texts: list[tuple[str, str]] = []
    for name in LINKED:
        path = root / name
        if path.is_file():
            texts.append((name, path.read_text(encoding="utf-8")))
    texts += [(c.rel, c.body) for c in tree.cards() if c.error is None]
    for rel, text in texts:
        for msg in link_problems(root, rel, text, anchors):
            report.error(rel, msg)


def restated(card: Card) -> list[tuple[str, str]]:
    """Front matter values the body repeats, as (field, section) (R18).

    A value counts where it stands as a whole word. Values other than url
    and doi are not sought inside URLs, where a ref such as `main` is part
    of a path, not a restatement.
    """
    data = card.data
    values = [(k, data.get(k)) for k in RESTATED]
    stats = data.get("stats")
    if isinstance(stats, dict):
        values += [
            (f"stats.{k}", v)
            for k, v in stats.items()
            if isinstance(v, int) and not isinstance(v, bool)
        ]
        values.append(("stats.counted", stats.get("counted")))
    wanted = [
        (k, str(v))
        for k, v in values
        if isinstance(v, (str, int)) and len(str(v)) >= RESTATED_MIN
    ]
    found: list[tuple[str, str]] = []
    section = "before the first section"
    for line in card.body.splitlines():
        h = HEADING_RE.match(line)
        if h and len(h.group(1)) == 2:
            section = (h.group(2) or "").rstrip("#").strip()
            continue
        plain = URL_RE.sub(" ", line)
        for key, value in wanted:
            pattern = rf"(?<!\w){re.escape(value)}(?!\w)"
            text = line if key in IN_URLS else plain
            if (key, section) not in found and re.search(pattern, text):
                found.append((key, section))
    return found


def _names(names: list[str]) -> str:
    """A short list of names: the first few, then how many more."""
    shown = ", ".join(names[:SHOWN])
    more = len(names) - SHOWN
    return f"{shown} and {more} more" if more > 0 else shown


def check_ids(tree: Tree, report: Report) -> None:
    """Ids against file names and unique; test-set cards under a repo card;
    up to 0.5, each part's parent."""
    seen = {tree.registry.data.get("id")}
    for card in tree.entries:
        eid = card.data.get("id")
        if eid is not None and eid != card.path.stem:
            report.error(card.rel, f"id {eid!r} is not the file name")
        if eid in seen:
            report.error(card.rel, f"id {eid!r} is not unique")
        seen.add(eid)
    stems = {c.path.stem for c in tree.entries}
    for name, group in tree.test_sets.items():
        if name not in stems:
            report.error(f"entries/{name}/", f"no repo card entries/{name}.md")
        parents: dict[object, object] = {}
        for card in group:
            pid = card.data.get("id")
            if pid is not None and pid != card.path.stem:
                report.error(card.rel, f"id {pid!r} is not the file name")
            if pid in parents:
                report.error(card.rel, f"id {pid!r} is not unique in its folder")
            if pid is not None:
                parents[pid] = card.data.get("parent")
        if tree.registry.spec == SPEC_06:
            continue  # the schema reports a parent, which 0.6 has not
        for pid, parent in parents.items():
            chain = {pid}
            while parent is not None:
                if parent not in parents:
                    report.error(
                        f"{name}/{pid}",
                        f"parent {parent!r} is not a test-set card of this repo card",
                    )
                    break
                if parent in chain:
                    report.error(f"{name}/{pid}", "parent cycle")
                    break
                chain.add(parent)
                parent = parents[parent]


def check_generated(tree: Tree, report: Report) -> None:
    """The generated file matches the cards: vocabulary.md for spec 0.4 and
    later, the glossary block in registry.md for 0.3."""
    reg = tree.registry
    text = reg.path.read_text(encoding="utf-8") if reg.error is None else ""
    m = GLOSSARY_RE.search(text)
    if reg.spec == SPEC_06:
        if (tree.root / VOCABULARY).is_file():
            report.error(
                VOCABULARY,
                f"a 0.6 registry has no {VOCABULARY}; each data card states "
                "its fields in its ## Fields table, so delete it",
            )
        if m is not None:
            report.error(reg.rel, "a glossary block is not used from 0.4")
        return
    if reg.spec == SPEC_03:
        if m is None or m.group(1) != glossary_03(tree):
            report.error(
                reg.rel, "glossary missing or out of date; run q8020-reg write"
            )
        report.warn(reg.rel, f"0.4 asks: {VOCABULARY}, written by q8020-reg write")
        return
    if m is not None:
        report.error(
            reg.rel,
            f"a glossary block is not used from 0.4, {VOCABULARY} holds the "
            "terms; run q8020-reg write to remove it",
        )
    terms = collect_terms(tree)
    path = tree.root / VOCABULARY
    old = path.read_text(encoding="utf-8") if path.is_file() else None
    try:
        new = vocabulary(tree, terms)
    except ResolveError as exc:
        report.error(VOCABULARY, f"cannot list the field sets: {exc}")
        new = None
    if new is not None and old != new:
        report.error(VOCABULARY, "missing or out of date; run q8020-reg write")
    by_slug: dict[str, list[str]] = {}
    tops = [SHARED_HEADING, LOCAL_HEADING]
    if reg.spec == SPEC_05:
        tops.append(FIELDS_HEADING)
        for card in field_cards(tree):
            text = fields_heading(card)
            by_slug.setdefault(anchor(text), []).append(f"### {text}")
    for heading in tops:
        by_slug.setdefault(anchor(heading), []).append(f"## {heading}")
    for term in terms:
        by_slug.setdefault(term.anchor, []).append(f"### {term.heading}")
    for slug, names in by_slug.items():
        if len(names) > 1:
            report.error(VOCABULARY, f"anchor #{slug} is shared by {', '.join(names)}")


def check_tree(tree: Tree) -> Report:
    """Every check on a loaded registry."""
    report = Report()
    reg = tree.registry
    if reg.error is not None and not reg.path.is_file():
        report.error(reg.rel, "no registry card; is this a registry?")
        return report
    declared = reg.data.get("registry")
    if reg.error is None and str(declared) not in SPECS:
        report.error(
            reg.rel,
            f"registry: unknown spec version {declared!r}; checked as {SPEC_06}",
        )
    held = {name for name, group in tree.test_sets.items() if group}
    for card in tree.cards():
        if card.error is not None:
            report.error(card.rel, card.error)
            continue
        check_schema(card, report)
        check_retired(card, reg.spec, report)
        if card.kind == TEST_SET and card.spec != reg.spec:
            report.warn(
                card.rel, f"test-set card at {card.spec} under a {reg.spec} registry"
            )
        has_sets = card.kind == "entry" and card.key in held
        report.rule(card, body_problems(card, has_sets))
        check_license(card, report)
        if card.spec == SPEC_06:
            report.rule(card, version_problems(card))
            report.rule(card, field_problems(card, has_sets))
        else:
            report.rule(card, term_problems(card))
            report.rule(card, absent_problems(card))
        if card.spec in (SPEC_05, SPEC_06):
            for key, section in restated(card):
                report.warn(card.rel, f"body restates {key} ({section})")
    check_ids(tree, report)
    check_generated(tree, report)
    check_links(tree, report)
    return report


def check(root: Path) -> Report:
    """Check the registry at root."""
    return check_tree(load_tree(root))


def summary(tree: Tree, report: Report) -> str:
    """One line: the outcome and what was checked."""
    n_sets = sum(len(g) for g in tree.test_sets.values())
    outcome = "FAIL" if report.errors else "OK"
    return (
        f"{outcome}: registry.md (spec {tree.registry.spec}), "
        f"{len(tree.entries)} repo cards and {n_sets} test-set cards checked; "
        f"{len(report.errors)} errors, {len(report.warnings)} warnings"
    )
