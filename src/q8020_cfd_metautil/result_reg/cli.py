"""The q8020-reg command: check a result registry, or resolve a card into its
fields and its runs' values.

    q8020-reg check [DIR]   check the registry at DIR (default .), and report
                            each data entry's check record
    q8020-reg check [DIR] --data [--data ENTRY=PATH ...] [--record]
                            also check each data card against its data: from
                            the checkout named for its entry, else a shallow
                            clone of its url at its ref, removed afterwards;
                            --record writes entries/<entry>.check.yaml
    q8020-reg write [DIR]   up to spec 0.5, rewrite the generated vocabulary.md,
                            then check; a 0.6 registry generates no file
    q8020-reg migrate [DIR] move a 0.5 registry to spec 0.6 in place, then check
    q8020-reg terms CARD [--registry DIR] [--json]
                            list the fields of CARD's runs: field, meaning,
                            unit, UCUM, type, where and the card whose row
                            gives it
    q8020-reg extract CARD --data PATH [--registry DIR] [--json | --summary
                            [--unannounced]]
                            one row per run of CARD in the checkout at PATH,
                            or a coverage summary, with the fields its runs
                            carry that no row reads
    q8020-reg new-card --data PATH|URL [--ref REF] [--scope GLOB ...]
                       [--exclude GLOB ...] [--runs-marker GLOB ... |
                       --runs-files GLOB ...] (--entry ID | --test-set REPO/ID)
                       [--registry DIR] [--out FILE]
                            draft a repo card or a test-set card from its
                            data: one Fields row per field its runs carry,
                            meaning and unit TODO

check, write and migrate print ERROR and WARN lines and a summary, and exit 1
on any error; check first prints a DATA line per data entry, or a NOTE where
its data cannot be reached, which is no error. migrate first prints each file
it rewrote or deleted, and changes nothing when it cannot migrate. At spec 0.6
check without --data warns of a data entry with no check record, or a card
changed since its record was written. terms and extract print their output
on stdout and warnings on stderr; they exit 1 on a card error, an unknown card
or a run two test-set cards claim alike. new-card prints the file it wrote, and exits
1 when it cannot draft the card or the file is there. Every command exits 2 on
a usage error or a missing [registry] extra.
"""

import argparse
import csv
import json
import sys
import warnings
from pathlib import Path

try:
    from .cards import Tree, load_tree
    from .check import check_tree, summary
    from .datacheck import check_data, check_records, data_entries
    from .migrate import MigrateError, migrate
    from .newcard import (
        NewCardError,
        draft_card,
        open_data,
        unannounced_lines,
        write_draft,
    )
    from .resolve import (
        ResolveError,
        ResolveWarning,
        card_fields,
        csv_cell,
        extract,
        extract_names,
        summarize,
    )
    from .vocab import write
except ModuleNotFoundError as exc:  # the [registry] extra is not installed
    MISSING: ModuleNotFoundError | None = exc
else:
    MISSING = None

ALL = "\0all"  # what a bare --data gives: check every data entry


def _parser() -> argparse.ArgumentParser:
    """The command line of q8020-reg."""
    parser = argparse.ArgumentParser(
        prog="q8020-reg",
        description="Check a result registry's cards (spec 0.3 to 0.6), "
        "or resolve a card into its fields and its runs' values.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("check", "check the registry at DIR"),
        (
            "write",
            "up to spec 0.5, rewrite the generated vocabulary.md; then check",
        ),
        ("migrate", "move a 0.5 registry to spec 0.6 in place; then check"),
    ):
        cmd = sub.add_parser(name, help=text, description=text)
        cmd.add_argument(
            "dir",
            nargs="?",
            default=None,
            type=Path,
            metavar="DIR",
            help="the registry's root directory (default: .)",
        )
        if name == "check":
            _data_options(cmd)
    card_help = (
        "the card: [<registry id>/]<repo id>, or "
        "[<registry id>/]<repo id>/<test-set id>"
    )
    reg_help = "the registry's root directory (default: .)"
    text = "list the fields of a card's runs"
    terms = sub.add_parser("terms", help=text, description=text)
    terms.add_argument("card", metavar="CARD", help=card_help)
    terms.add_argument(
        "--registry", type=Path, default=Path("."), metavar="DIR", help=reg_help
    )
    terms.add_argument("--json", action="store_true", help="print one JSON array")
    text = "write one row per run of a card, with its fields' values"
    ext = sub.add_parser("extract", help=text, description=text)
    ext.add_argument("card", metavar="CARD", help=card_help)
    ext.add_argument(
        "--data",
        type=Path,
        required=True,
        metavar="PATH",
        help="the root of a local checkout of the entry's url",
    )
    ext.add_argument(
        "--registry", type=Path, default=Path("."), metavar="DIR", help=reg_help
    )
    how = ext.add_mutually_exclusive_group()
    how.add_argument(
        "--json", action="store_true", help="print one JSON object per run, not CSV"
    )
    how.add_argument(
        "--summary",
        action="store_true",
        help="print each card's runs and the runs each field is found in",
    )
    ext.add_argument(
        "--unannounced",
        action="store_true",
        help="with --summary, also print each field path the card's runs carry "
        "that no row reads, with the runs that carry it",
    )
    _new_card(sub)
    return parser


def _data_options(check: argparse.ArgumentParser) -> None:
    """The check subcommand's data check options."""
    check.add_argument(
        "--data",
        nargs="?",
        action="append",
        const=ALL,
        metavar="ENTRY=PATH",
        help="check each data card against its data; ENTRY=PATH names a local "
        "checkout for that entry, else its url is cloned at its ref",
    )
    check.add_argument(
        "--record",
        action="store_true",
        help="with --data, write each data entry's check record, "
        "entries/<entry>.check.yaml",
    )


def _named(
    parser: argparse.ArgumentParser, args: argparse.Namespace
) -> dict[str, Path] | None:
    """The checkouts --data names, by entry; None without --data.

    A bare --data value with no `=` is the registry's DIR, when none is given.
    """
    if args.data is None:
        if args.record:
            parser.error("--record needs --data")
        return None
    named: dict[str, Path] = {}
    for value in args.data:
        if value == ALL:
            continue
        name, eq, path = value.partition("=")
        if not eq:
            if args.dir is not None:
                parser.error(f"--data {value}: give ENTRY=PATH")
            args.dir = Path(value)
            continue
        if not name or not path:
            parser.error(f"--data {value}: give ENTRY=PATH")
        if name in named:
            parser.error(f"--data {name}: named twice")
        named[name] = Path(path)
    return named


def _new_card(sub: argparse._SubParsersAction) -> None:
    """The new-card subcommand's options."""
    text = "draft a card from its data, one Fields row per field its runs carry"
    new = sub.add_parser("new-card", help=text, description=text)
    new.add_argument(
        "--data",
        required=True,
        metavar="PATH|URL",
        help="a local checkout, or a repo URL to clone shallow, without LFS",
    )
    new.add_argument(
        "--ref", metavar="REF", help="the commit, tag or branch (default: HEAD)"
    )
    new.add_argument(
        "--scope",
        nargs="+",
        action="extend",
        default=[],
        metavar="GLOB",
        help="the folders the card's runs are in, from the repo root",
    )
    new.add_argument(
        "--exclude",
        nargs="+",
        action="extend",
        default=[],
        metavar="GLOB",
        help="paths to leave out: from the repo root for a repo card, from the "
        "scope folders for a test-set card",
    )
    rule = new.add_mutually_exclusive_group()
    rule.add_argument(
        "--runs-marker",
        nargs="+",
        action="extend",
        metavar="GLOB",
        help="a file that marks a run's folder, from the scope folders "
        "(default: detected)",
    )
    rule.add_argument(
        "--runs-files",
        nargs="+",
        action="extend",
        metavar="GLOB",
        help="the files that are runs, from the scope folders (default: detected)",
    )
    card = new.add_mutually_exclusive_group(required=True)
    card.add_argument("--entry", metavar="ID", help="draft a repo card")
    card.add_argument(
        "--test-set",
        metavar="REPO/ID",
        help="draft a test-set card of a repo card",
    )
    new.add_argument(
        "--registry",
        type=Path,
        metavar="DIR",
        help="the registry the card is for: a test-set card's draft finds the "
        "runs its sibling cards do not claim, and goes in its entries/",
    )
    new.add_argument(
        "--out",
        type=Path,
        metavar="FILE",
        help="where to write the draft (default: in the registry's entries/, "
        "else ./<id>.md); never overwritten",
    )


def main(argv: list[str] | None = None) -> int:
    """Parse the command line, run the command, return the exit status."""
    parser = _parser()
    args = parser.parse_args(argv)
    if getattr(args, "unannounced", False) and not args.summary:
        parser.error("--unannounced needs --summary")
    named = _named(parser, args) if args.command == "check" else None
    if getattr(args, "dir", None) is None:
        args.dir = Path(".")
    if MISSING is not None:
        print(
            f"q8020-reg needs {MISSING.name}: pip install "
            "'q8020-cfd-metautil[registry]'",
            file=sys.stderr,
        )
        return 2
    if args.command in ("terms", "extract"):
        return _resolve(args)
    if args.command == "new-card":
        return _draft(args)
    if args.command == "migrate":
        try:
            for line in migrate(args.dir):
                print(line)
        except MigrateError as exc:
            for line in exc.lines:
                print(line)
            print(f"ERROR {exc}")
            return 1
    tree = load_tree(args.dir)
    if args.command == "write":
        if tree.registry.error is not None:
            print(f"ERROR {tree.registry.rel}: {tree.registry.error}")
            return 1
        try:
            for line in write(tree):
                print(line)
        except ValueError as exc:
            print(f"ERROR {tree.registry.rel}: {exc}")
            return 1
        tree = load_tree(args.dir)
    report = check_tree(tree)
    if args.command == "check":
        if named is None:
            check_records(tree, report)
        else:
            known = {e.key for e in data_entries(tree)}
            unknown = sorted(set(named) - known)
            if unknown:
                print(
                    f"q8020-reg check: --data {', '.join(unknown)}: no data entry "
                    f"of that id in {args.dir}",
                    file=sys.stderr,
                )
                return 2
            check_data(tree, report, named, record=args.record)
    for line in report.notes + report.errors + report.warnings:
        print(line)
    print(summary(tree, report))
    return 1 if report.errors else 0


def _show(message: Warning | str, *_: object, **__: object) -> None:
    """Print a resolver warning as a WARN line on stderr."""
    print(f"WARN {message}", file=sys.stderr)


def _resolve(args: argparse.Namespace) -> int:
    """Run terms or extract; card errors become an ERROR line and status 1."""
    tree = load_tree(args.registry)
    if tree.registry.error is not None:
        print(f"ERROR {tree.registry.rel}: {tree.registry.error}", file=sys.stderr)
        return 1
    with warnings.catch_warnings():
        warnings.simplefilter("always", ResolveWarning)
        warnings.showwarning = _show
        try:
            if args.command == "terms":
                _terms(tree, args)
            elif args.summary:
                for line in summarize(tree, args.card, args.data).lines():
                    print(line)
                if args.unannounced:
                    for line in unannounced_lines(tree, args.card, args.data):
                        print(line)
            else:
                _extract(tree, args)
        except ResolveError as exc:
            print(f"ERROR {exc}", file=sys.stderr)
            return 1
    return 0


def _terms(tree: Tree, args: argparse.Namespace) -> None:
    """Print a card's fields, tab-separated or as a JSON array."""
    rows = [f.as_dict() for f in card_fields(tree, args.card)]
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    for row in rows:
        print("\t".join("" if v is None else str(v) for v in row.values()))


def _extract(tree: Tree, args: argparse.Namespace) -> None:
    """Print a card's runs and values, as CSV or JSON lines."""
    rows = extract(tree, args.card, args.data)
    if args.json:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False))
        return
    names = extract_names(tree, args.card)
    out = csv.writer(sys.stdout)
    out.writerow(["run", "card", *names])
    for row in rows:
        values = row["values"]
        assert isinstance(values, dict)
        out.writerow([row["run"], row["card"], *(csv_cell(values[n]) for n in names)])


def _draft(args: argparse.Namespace) -> int:
    """Run new-card: draft the card, write it, say where."""
    if args.test_set is not None:
        key = args.test_set.strip("/")
        if key.count("/") != 1:
            print(f"ERROR --test-set {args.test_set}: give REPO/ID", file=sys.stderr)
            return 2
    else:
        key = args.entry
    out = args.out
    if out is None:
        name = f"{key.split('/')[-1]}.md"
        if args.registry is None:
            out = Path(name)
        else:
            out = args.registry / "entries" / Path(*key.split("/")[:-1]) / name
    with warnings.catch_warnings():
        warnings.simplefilter("always", ResolveWarning)
        warnings.showwarning = _show
        try:
            if out.exists():
                raise NewCardError(f"{out} is there; new-card never overwrites a card")
            with open_data(args.data, args.ref) as source:
                draft = draft_card(
                    source,
                    key,
                    args.scope,
                    args.exclude,
                    marker=args.runs_marker,
                    files=args.runs_files,
                    registry=args.registry,
                )
            write_draft(draft, out)
        except NewCardError as exc:
            print(f"ERROR {exc}", file=sys.stderr)
            return 1
    for what in draft.skipped:
        print(f"WARN not read: {what}", file=sys.stderr)
    rule = (
        ", ".join(f"{k} {v}" for k, v in draft.rule.items()) or "the repo card's rule"
    )
    print(f"wrote {out}: {draft.runs} runs ({rule}), {draft.rows} rows to complete")
    return 0
