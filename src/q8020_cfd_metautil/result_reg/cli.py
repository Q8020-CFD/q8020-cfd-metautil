"""The q8020-reg command: check a result registry, or resolve a card into its
fields and its runs' values.

    q8020-reg check [DIR]   check the registry at DIR (default .)
    q8020-reg write [DIR]   up to spec 0.5, rewrite the generated vocabulary.md,
                            then check; a 0.6 registry generates no file
    q8020-reg migrate [DIR] move a 0.5 registry to spec 0.6 in place, then check
    q8020-reg terms CARD [--registry DIR] [--json]
                            list the fields of CARD's runs: field, meaning,
                            unit, UCUM, type, where and the card whose row
                            gives it
    q8020-reg extract CARD --data PATH [--registry DIR] [--json | --summary]
                            one row per run of CARD in the checkout at PATH,
                            or a coverage summary

check, write and migrate print ERROR and WARN lines and a summary, and exit 1
on any error; migrate first prints each file it rewrote or deleted, and
changes nothing when it cannot migrate. terms and extract print their output
on stdout and warnings on stderr; they exit 1 on a card error, an unknown card
or a run two unrelated parts find. Every command exits 2 on a usage error or a
missing [registry] extra.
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
    from .migrate import MigrateError, migrate
    from .resolve import (
        ResolveError,
        ResolveWarning,
        card_fields,
        card_terms,
        csv_cell,
        extract,
        summarize,
    )
    from .vocab import write
except ModuleNotFoundError as exc:  # the [registry] extra is not installed
    MISSING: ModuleNotFoundError | None = exc
else:
    MISSING = None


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
            default=Path("."),
            type=Path,
            metavar="DIR",
            help="the registry's root directory (default: .)",
        )
    card_help = (
        "the card: [<registry id>/]<entry id>, or [<registry id>/]<entry id>/<part id>"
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
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse the command line, run the command, return the exit status."""
    args = _parser().parse_args(argv)
    if MISSING is not None:
        print(
            f"q8020-reg needs {MISSING.name}: pip install "
            "'q8020-cfd-metautil[registry]'",
            file=sys.stderr,
        )
        return 2
    if args.command in ("terms", "extract"):
        return _resolve(args)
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
    for line in report.errors + report.warnings:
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
    names = [t.name for t in card_terms(tree, args.card)]
    out = csv.writer(sys.stdout)
    out.writerow(["run", "card", *names])
    for row in rows:
        values = row["values"]
        assert isinstance(values, dict)
        out.writerow([row["run"], row["card"], *(csv_cell(values[n]) for n in names)])
