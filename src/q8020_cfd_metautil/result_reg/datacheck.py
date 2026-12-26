"""Check a 0.6 registry's data cards against their data, and keep a record.

`q8020-reg check --data` reads each data entry's runs, from a checkout named
for it or else from a shallow clone of its url at its ref without Git LFS
content, which is removed afterwards. A row that none of its card's runs
gives a value for is an error (R7); data that cannot be reached is a note
(R8). `--record` writes `checks/<entry id>.yaml`, in the registry's `checks/`
folder (R10): when the check ran, the data's url, ref and commit, whether it
was reached and why not, the runs in all, and each card's SHA-256, nothing more;
`extract --summary` gives the counts per card and field. Without `--data`,
check reads that record back, as CI does: it reports each one and warns of a
missing record or a card changed since (R11). Nothing is written into a data
checkout.
"""

from __future__ import annotations

import hashlib
import warnings
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .cards import SPEC_06, Card, Tree
from .check import DATA_KIND, Report
from .newcard import NewCardError, Source, open_data
from .resolve import ResolveError, ResolveWarning, summarize

RECORDS = "checks"  # the registry folder that holds the check records
RECORD = ".yaml"  # a record's suffix, after its entry's id
OLD_RECORD = ".check.yaml"  # where records sat, in entries/, until moved
NOT_CHECKED = "fields not checked against the data"
NO_COMMIT = "no git commit"


@dataclass
class EntryCheck:
    """What one data check found for an entry, as its record holds it."""

    entry: str
    checked_utc: str
    url: object
    ref: object
    digests: dict[str, str]  # card key to SHA-256 of the card file
    commit: str | None = None
    reached: bool = False
    reason: str | None = None
    runs: int | None = None

    def record(self) -> dict:
        """The record's content, in its keys' order."""
        data: dict = {"url": self.url, "ref": self.ref}
        if self.reached:
            data |= {"commit": self.commit, "reached": True}
        else:
            data |= {"reached": False, "reason": self.reason}
        out: dict = {"checked_utc": self.checked_utc, "data": data}
        if self.reached:
            out["runs"] = self.runs
        out["cards"] = {key: {"sha256": sha} for key, sha in self.digests.items()}
        return out


def data_entries(tree: Tree) -> list[Card]:
    """The registry's repo cards of kind data."""
    return [
        c for c in tree.entries if c.error is None and c.data.get("kind") == DATA_KIND
    ]


def record_path(tree: Tree, entry: str) -> Path:
    """Where an entry's check-in record sits: in the registry's checks/."""
    return tree.root / RECORDS / f"{entry}{RECORD}"


def digest(card: Card) -> str:
    """The SHA-256 of a card's file, as its bytes stand."""
    return hashlib.sha256(card.path.read_bytes()).hexdigest()


def entry_cards(tree: Tree, entry: Card) -> list[Card]:
    """A repo card and its test-set cards, in card order."""
    sets = tree.test_sets.get(entry.key, [])
    return [entry, *(c for c in sets if c.error is None)]


def now_utc() -> str:
    """The time now, in UTC, to the second."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _line(check: EntryCheck) -> str:
    """The DATA line: when, at which commit, how many runs."""
    if not check.reached:
        return (
            f"DATA {check.entry}: checked {check.checked_utc}, data not "
            f"reachable ({check.reason})"
        )
    at = check.commit[:7] if check.commit else NO_COMMIT
    return f"DATA {check.entry}: checked {check.checked_utc} at {at}, {check.runs} runs"


def _open(entry: Card, named: Path | None, stack: ExitStack) -> Source:
    """The entry's data as a local folder; a NewCardError if not reached."""
    if named is not None:
        source = stack.enter_context(open_data(str(named), None))
        if not (source.root / ".git").exists():
            source.commit = None  # a folder inside some other repo
        return source
    url = entry.data.get("url")
    if not isinstance(url, str) or not url:
        raise NewCardError("the card gives no url")
    ref = entry.data.get("ref")
    return stack.enter_context(open_data(url, None if ref is None else str(ref)))


def check_entry(
    tree: Tree, entry: Card, named: Path | None, report: Report
) -> EntryCheck | None:
    """Check one data entry against its data; None if its cards stop it."""
    cards = entry_cards(tree, entry)
    check = EntryCheck(
        entry=entry.key,
        checked_utc=now_utc(),
        url=entry.data.get("url"),
        ref=entry.data.get("ref"),
        digests={c.key: digest(c) for c in cards},
    )
    with ExitStack() as stack:
        try:
            source = _open(entry, named, stack)
        except NewCardError as exc:
            if named is not None:
                report.error(entry.key, str(exc))
                return None
            check.reason = str(exc)
            report.notes.append(
                f"NOTE {entry.key}: data not reachable ({check.reason}); {NOT_CHECKED}"
            )
            return check
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResolveWarning)
            try:
                summary = summarize(tree, entry.key, source.root)
            except ResolveError as exc:
                report.error(entry.key, f"data not checked: {exc}")
                return None
        for w in caught:
            if issubclass(w.category, ResolveWarning):
                report.warnings.append(f"WARN {w.message}")
        report.warnings += summary.warnings
    check.reached = True
    check.commit = source.commit
    check.runs = next(c.runs for c in summary.cards if c.key == entry.key)
    by_key = {c.key: c for c in cards}
    for each in summary.cards:
        card = by_key.get(each.key)
        for row in card.table.rows if card is not None else []:
            if each.terms.get(row.name) == 0:
                report.error(
                    card.rel,
                    f"fields/{row.name}: no run of {each.key} gives it a value "
                    f"(0/{each.runs} runs)",
                )
    report.notes.append(_line(check))
    return check


def check_data(
    tree: Tree, report: Report, named: dict[str, Path], record: bool = False
) -> None:
    """`check --data`: every data entry against its data, optionally recorded.

    named maps an entry id to a local checkout; any other entry is cloned.
    """
    if tree.registry.spec != SPEC_06:
        report.error(
            tree.registry.rel,
            f"check --data reads a {SPEC_06} registry only; run q8020-reg migrate",
        )
        return
    for entry in data_entries(tree):
        check = check_entry(tree, entry, named.get(entry.key), report)
        if record and check is not None:
            text = yaml.safe_dump(
                check.record(),
                sort_keys=False,
                default_flow_style=False,
                allow_unicode=True,
            )
            path = record_path(tree, entry.key)
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8")


def check_records(tree: Tree, report: Report) -> None:
    """`check` without --data: each data entry's record, as CI reads it."""
    if tree.registry.spec != SPEC_06:
        return
    entries = data_entries(tree)
    keys = {e.key for e in entries}
    old = tree.root / "entries"
    for path in sorted(old.glob(f"*{OLD_RECORD}")) if old.is_dir() else []:
        name = path.name[: -len(OLD_RECORD)]
        report.warn(
            path.relative_to(tree.root).as_posix(),
            f"a check record belongs in {RECORDS}/{name}{RECORD}",
        )
    folder = tree.root / RECORDS
    for path in sorted(folder.glob(f"*{RECORD}")) if folder.is_dir() else []:
        name = path.name[: -len(RECORD)]
        if name not in keys:
            report.warn(path.relative_to(tree.root).as_posix(), f"no data entry {name}")
    for entry in entries:
        path = record_path(tree, entry.key)
        if not path.is_file():
            report.warn(entry.key, "no check record")
            continue
        rel = path.relative_to(tree.root).as_posix()
        try:
            rec = yaml.safe_load(path.read_text(encoding="utf-8"))
            check = _read_record(entry.key, rec)
        except (yaml.YAMLError, ValueError, TypeError, KeyError) as exc:
            report.error(rel, f"cannot read the check record ({_first(exc)})")
            continue
        report.notes.append(_line(check))
        for card in entry_cards(tree, entry):
            if card.key not in check.digests:
                report.warn(
                    card.key, f"data check stale, card added since {check.checked_utc}"
                )
            elif check.digests[card.key] != digest(card):
                report.warn(
                    card.key,
                    f"data check stale, card changed since {check.checked_utc}",
                )
        current = {c.key for c in entry_cards(tree, entry)}
        for key in check.digests:
            if key not in current:
                report.warn(
                    entry.key,
                    f"data check stale, card {key} removed since {check.checked_utc}",
                )


def _first(exc: Exception) -> str:
    """An exception's message, first line only."""
    text = str(exc).strip().splitlines()
    return text[0] if text else type(exc).__name__


def _read_record(entry: str, rec: object) -> EntryCheck:
    """A record read back; ValueError where it lacks what check needs."""
    if not isinstance(rec, dict):
        raise ValueError("not a mapping")
    when = rec["checked_utc"]
    if isinstance(when, datetime):  # YAML reads an unquoted time as one
        stamp = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
        when = stamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = rec["data"]
    cards = rec["cards"]
    if not isinstance(data, dict) or not isinstance(cards, dict):
        raise ValueError("data and cards must be mappings")
    check = EntryCheck(
        entry=entry,
        checked_utc=str(when),
        url=data.get("url"),
        ref=data.get("ref"),
        digests={str(k): str(v["sha256"]) for k, v in cards.items()},
        commit=None if data.get("commit") is None else str(data["commit"]),
        reached=data["reached"] is True,
        reason=data.get("reason"),
        runs=rec.get("runs"),
    )
    if check.reached and not isinstance(check.runs, int):
        raise ValueError("runs must be a number when the data was reached")
    return check
