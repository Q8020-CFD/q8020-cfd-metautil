"""The q8020-reg command: check a result registry, or write its vocabulary.

    q8020-reg check [DIR]   check the registry at DIR (default .)
    q8020-reg write [DIR]   rewrite the glossary block and vocabulary.md, then
                            check

Prints ERROR and WARN lines and a summary; exits 1 on any error.
"""

import argparse
import sys
from pathlib import Path

try:
    from .cards import load_tree
    from .check import check_tree, summary
    from .vocab import write
except ModuleNotFoundError as exc:  # the [registry] extra is not installed
    MISSING: ModuleNotFoundError | None = exc
else:
    MISSING = None


def main(argv: list[str] | None = None) -> int:
    """Parse the command line, run the command, return the exit status."""
    parser = argparse.ArgumentParser(
        prog="q8020-reg",
        description="Check a result registry's cards (spec 0.3 or 0.4), or "
        "write its glossary block and vocabulary.md.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("check", "check the registry at DIR"),
        ("write", "rewrite the glossary block and vocabulary.md, then check"),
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
    args = parser.parse_args(argv)
    if MISSING is not None:
        print(
            f"q8020-reg needs {MISSING.name}: pip install "
            "'q8020-cfd-metautil[registry]'",
            file=sys.stderr,
        )
        return 2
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
