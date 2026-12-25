"""Check a result registry's cards against the spec its registry card names.

Generic: it knows the card kinds and the schemas of spec 0.3 and 0.4, which
ship in schemas/, and takes everything else from the cards. A registry of
spec 0.1 to 0.3 gets the 0.3 schemas and checks as errors and the 0.4 checks
as warnings. A 0.4 registry gets every 0.4 check, except on part cards that
still declare 0.3, where the 0.4 checks are warnings.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from .cards import SPEC_04, SPECS_03, Card, Tree, definer, load_tree
from .vocab import (
    GLOSSARY_RE,
    LOCAL_HEADING,
    SHARED_HEADING,
    VOCABULARY,
    anchor,
    collect_terms,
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
    "part": (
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
NONE_STATED = "none-stated"
MEANING = ("definition", "unit", "datatype", "ucum", "qudt", "uri")
COUNTED = ("integer", "number")
UNITLESS = ("string", "boolean", "datetime")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
LICENSE_TOKEN_RE = re.compile(r"\(|\)|[^\s()]+")
LICENSE_ID_RE = re.compile(r"[A-Za-z0-9.+\-]+")
LICENSE_OPERATORS = ("AND", "OR", "WITH")
SHOWN = 8


@dataclass
class Report:
    """Errors and warnings, each a line naming the file it is about."""

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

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
    """One validator per card kind for a spec version, resolving $refs."""
    base = files(__package__) / "schemas" / spec
    by_name = {
        p.name: json.loads(p.read_text(encoding="utf-8"))
        for p in base.iterdir()
        if p.name.endswith(".schema.json")
    }
    registry = Registry().with_resources(
        (s["$id"], Resource.from_contents(s)) for s in by_name.values()
    )
    return {
        name.removesuffix(".schema.json"): Draft202012Validator(
            s, registry=registry, format_checker=FormatChecker()
        )
        for name, s in by_name.items()
        if name != "defs.schema.json"
    }


def schema_errors(card: Card, spec: str) -> list[str]:
    """The card's front matter against one spec's schema for its kind."""
    v = validators(spec)[card.kind]
    return [
        f"{'/'.join(map(str, e.path)) or '(card)'}: {e.message}"
        for e in sorted(v.iter_errors(card.data), key=lambda e: list(e.path))
    ]


def check_schema(card: Card, report: Report) -> None:
    """Schema errors, and on a 0.3 card the 0.4 schema's findings as warnings."""
    for msg in schema_errors(card, card.spec):
        report.error(card.rel, msg)
    if card.spec != SPEC_04:
        version_key = "registry" if card.kind == "registry" else "part"
        extra = [
            m
            for m in schema_errors(card, SPEC_04)
            if not m.startswith(f"{version_key}: ")
        ]
        report.rule(card, extra)


def body_problems(card: Card) -> list[str]:
    """The card's level-2 sections against its kind's list (R19)."""
    order, required = BODY[card.kind]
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


def _names(names: list[str]) -> str:
    """A short list of names: the first few, then how many more."""
    shown = ", ".join(names[:SHOWN])
    more = len(names) - SHOWN
    return f"{shown} and {more} more" if more > 0 else shown


def check_ids(tree: Tree, report: Report) -> None:
    """Ids against file names and unique; parts under an entry; parents."""
    seen = {tree.registry.data.get("id")}
    for card in tree.entries:
        eid = card.data.get("id")
        if eid is not None and eid != card.path.stem:
            report.error(card.rel, f"id {eid!r} is not the file name")
        if eid in seen:
            report.error(card.rel, f"id {eid!r} is not unique")
        seen.add(eid)
    stems = {c.path.stem for c in tree.entries}
    for name, group in tree.parts.items():
        if name not in stems:
            report.error(f"entries/{name}/", f"no entry card entries/{name}.md")
        parents: dict[object, object] = {}
        for card in group:
            pid = card.data.get("id")
            if pid is not None and pid != card.path.stem:
                report.error(card.rel, f"id {pid!r} is not the file name")
            if pid in parents:
                report.error(card.rel, f"id {pid!r} is not unique in its entry")
            if pid is not None:
                parents[pid] = card.data.get("parent")
        for pid, parent in parents.items():
            chain = {pid}
            while parent is not None:
                if parent not in parents:
                    report.error(
                        f"{name}/{pid}",
                        f"parent {parent!r} is not a part of this entry",
                    )
                    break
                if parent in chain:
                    report.error(f"{name}/{pid}", "parent cycle")
                    break
                chain.add(parent)
                parent = parents[parent]


def check_generated(tree: Tree, report: Report) -> None:
    """The generated file matches the cards: vocabulary.md for spec 0.4, the
    glossary block in registry.md for 0.3."""
    reg = tree.registry
    text = reg.path.read_text(encoding="utf-8") if reg.error is None else ""
    m = GLOSSARY_RE.search(text)
    if reg.spec != SPEC_04:
        if m is None or m.group(1) != glossary_03(tree):
            report.error(
                reg.rel, "glossary missing or out of date; run q8020-reg write"
            )
        report.warn(reg.rel, f"0.4 asks: {VOCABULARY}, written by q8020-reg write")
        return
    if m is not None:
        report.error(
            reg.rel,
            f"a glossary block is not used in 0.4, {VOCABULARY} holds the terms; "
            "run q8020-reg write to remove it",
        )
    terms = collect_terms(tree)
    path = tree.root / VOCABULARY
    old = path.read_text(encoding="utf-8") if path.is_file() else None
    if old != vocabulary(terms):
        report.error(VOCABULARY, "missing or out of date; run q8020-reg write")
    headings: dict[str, list[str]] = {}
    for heading in (SHARED_HEADING, LOCAL_HEADING):
        headings.setdefault(anchor(heading), []).append(f"## {heading}")
    for term in terms:
        headings.setdefault(term.anchor, []).append(f"### {term.heading}")
    for slug, names in headings.items():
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
    if reg.error is None and str(declared) not in (*SPECS_03, SPEC_04):
        report.error(
            reg.rel, f"registry: unknown spec version {declared!r}; checked as 0.4"
        )
    for card in tree.cards():
        if card.error is not None:
            report.error(card.rel, card.error)
            continue
        check_schema(card, report)
        if card.kind == "part" and card.spec != SPEC_04 and reg.spec == SPEC_04:
            report.warn(card.rel, "part 0.3 under a 0.4 registry")
        report.rule(card, body_problems(card))
        check_license(card, report)
        report.rule(card, term_problems(card))
    check_ids(tree, report)
    check_generated(tree, report)
    return report


def check(root: Path) -> Report:
    """Check the registry at root."""
    return check_tree(load_tree(root))


def summary(tree: Tree, report: Report) -> str:
    """One line: the outcome and what was checked."""
    n_parts = sum(len(g) for g in tree.parts.values())
    outcome = "FAIL" if report.errors else "OK"
    return (
        f"{outcome}: registry.md (spec {tree.registry.spec}), "
        f"{len(tree.entries)} entries and {n_parts} parts checked; "
        f"{len(report.errors)} errors, {len(report.warnings)} warnings"
    )
