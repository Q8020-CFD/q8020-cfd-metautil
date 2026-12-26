"""Draft a card from its data (`q8020-reg new-card`), and list the fields a
card's runs carry that no row of it reads (`extract --summary --unannounced`).

A field is a place in a run where some run holds a value: a JSON leaf, with
`[*]` for the items of a list, or a CSV column. A run that is a folder reads
its files by a glob, its ids made `*`. The draft gives one `## Fields` row per
field, with its where, its inferred type and TODO for what a person must
write, and a comment below the table with the runs each field is found in, as
`extract --summary` counts them. The tools only read the data.
"""

from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .cards import SPEC_06, Card, Tree, load_tree
from .fields import (
    ABSENT,
    COUNTED,
    SECTION,
    Row,
    parse_path,
    render_table,
)
from .resolve import (
    CardTerm,
    Listing,
    ResolveError,
    Run,
    card_fields,
    find_runs,
    path_matches,
    run_fields,
    summarize,
)

ID_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
URL_RE = re.compile(r"^(https?://|ssh://|file://|git@)")
SCP_RE = re.compile(r"^git@([^:/]+):(.+)$")
CRED_RE = re.compile(r"^(https?://)[^/@]+@")
KEY_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
ID_TOKEN_RE = re.compile(r"\d+|(?=[0-9a-f]*\d)[0-9a-f]{6,}")
DATETIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
SEP_RE = re.compile(r"([._-])")
SHORT_SHA_RE = re.compile(r"[0-9a-fA-F]{4,39}")  # a commit id, abbreviated
NUMBER_KEY_RE = re.compile(r"-?\d+")
FRAGMENT_RE = re.compile(r"q8020_(?:sweep_)?(.+?)_[^_/]+(?:_\d+)?\.json")
METADATA = "q8020_metadata_*.json"  # a metautil run's rollup, its marker
READ = (".json", ".csv")
TOO_BIG = 64 * 2**20  # bytes; a larger file is not read for fields
TODO = "TODO"
_END = ("end",)  # marks where a field's path ends in the order trie


class NewCardError(Exception):
    """Why a draft cannot be made."""


@dataclass
class Source:
    """A data checkout to read, and what the card says of it."""

    root: Path
    url: str | None
    ref: str | None
    commit: str | None


@dataclass
class Found:
    """One field of the runs: where it is, its values' kinds, its runs."""

    file: str | None  # the glob a folder run reads it by
    steps: tuple[tuple, ...] | None  # JSON path steps, or None for a column
    column: str | None
    kinds: set[str] = field(default_factory=set)

    @property
    def where(self) -> str:
        """The where text a row gives it."""
        loc = (
            f"column {self.column}"
            if self.column is not None
            else (render_path(self.steps or ()))
        )
        return f"{self.file} {loc}" if self.file else loc


@dataclass
class Draft:
    """A drafted card: its text, and what was found to make it."""

    key: str
    text: str
    runs: int
    rows: int
    rule: dict
    skipped: list[str] = field(default_factory=list)


# The data


def is_url(data: str) -> bool:
    """Whether --data names a remote repo rather than a local folder."""
    return URL_RE.match(data) is not None


def card_url(url: str) -> str:
    """A remote as a card's url: https, no credentials, no `.git`."""
    url = url.strip()
    m = SCP_RE.match(url)
    if m:
        url = f"https://{m.group(1)}/{m.group(2)}"
    elif url.startswith("ssh://"):
        url = "https://" + url[len("ssh://") :].split("@", 1)[-1]
    url = CRED_RE.sub(r"\1", url).rstrip("/")
    return url[: -len(".git")] if url.endswith(".git") else url


def _git(args: Sequence[str], cwd: Path | None = None) -> str:
    """Run git, returning its stdout; a NewCardError with its message if not."""
    env = {
        **os.environ,
        "GIT_LFS_SKIP_SMUDGE": "1",
        "GIT_TERMINAL_PROMPT": "0",
    }
    cmd = ["git", "-c", "filter.lfs.smudge=", "-c", "filter.lfs.process="]
    cmd += ["-c", "filter.lfs.required=false"]
    if cwd is not None:
        cmd += ["-C", str(cwd)]
    proc = subprocess.run(
        [*cmd, *args], capture_output=True, text=True, env=env, check=False
    )
    if proc.returncode != 0:
        lines = (proc.stderr or proc.stdout).strip().splitlines()
        fatal = [ln for ln in lines if ln.startswith(("fatal: ", "error: "))]
        why = (fatal or lines or ["failed"])[0 if fatal else -1]
        raise NewCardError(f"git {args[0]}: {why}")
    return proc.stdout.strip()


def clone(url: str, ref: str | None, dest: Path) -> str:
    """Clone url at ref (else its default branch) into dest, without Git LFS
    content, and return the commit checked out.

    The fetch is shallow; a short commit id, which a server will not serve
    by name, is found in a fetch of the branches without their files.
    """
    _git(["init", "-q", str(dest)])
    _git(["remote", "add", "origin", url], dest)
    want = ref or "HEAD"
    try:
        _git(["fetch", "-q", "--depth", "1", "--no-tags", "origin", want], dest)
        target = "FETCH_HEAD"
    except NewCardError:
        if not SHORT_SHA_RE.fullmatch(want):
            raise
        heads = "+refs/heads/*:refs/remotes/origin/*"
        _git(["fetch", "-q", "--filter=blob:none", "--no-tags", "origin", heads], dest)
        target = _git(["rev-parse", "--verify", "-q", f"{want}^{{commit}}"], dest)
    _git(["-c", "advice.detachedHead=false", "checkout", "-q", target], dest)
    return _git(["rev-parse", "HEAD"], dest)


@contextmanager
def open_data(data: str, ref: str | None) -> Iterator[Source]:
    """The data as a local folder: a checkout, or a clone removed afterwards."""
    if is_url(data):
        with tempfile.TemporaryDirectory(prefix="q8020-reg-") as tmp:
            commit = clone(data, ref, Path(tmp) / "data")
            yield Source(Path(tmp) / "data", card_url(data), _pin(ref, commit), commit)
        return
    root = Path(data)
    if not root.is_dir():
        raise NewCardError(f"--data {data}: no such folder")
    url = commit = None
    try:
        commit = _git(["rev-parse", "HEAD"], root)
        url = card_url(_git(["remote", "get-url", "origin"], root))
    except NewCardError:
        pass
    if ref and commit:
        try:
            want = _git(["rev-parse", "--verify", "-q", f"{ref}^{{commit}}"], root)
        except NewCardError:
            want = None
        if want != commit:
            raise NewCardError(
                f"--ref {ref} is not the checkout's HEAD ({commit[:7]}); check "
                "it out there, or give the repo's URL"
            )
    yield Source(root, url, _pin(ref, commit), commit)


def _pin(ref: str | None, commit: str | None) -> str | None:
    """The card's ref: a branch or tag as given, a commit id in full."""
    if ref is None or (commit and re.fullmatch(r"[0-9a-fA-F]{4,40}", ref)):
        return commit
    return ref


# The runs rule


def _generalize(rel: str) -> str:
    """A file's path in a run as a glob, its numbers and ids made `*`."""
    out = []
    for seg in rel.split("/"):
        bits = SEP_RE.split(seg)
        bits = ["*" if ID_TOKEN_RE.fullmatch(b) else b for b in bits]
        glob = "".join(bits)
        out.append("*" if not re.search(r"[A-Za-z]", glob) else glob)
    return "/".join(out)


def _walk_files(fs: Listing, rel: str) -> Iterator[str]:
    """Every file under a folder of the checkout, `.git` left out."""
    dirs, files = fs.list(rel)
    for name in files:
        yield f"{rel}/{name}" if rel else name
    for name in dirs:
        yield from _walk_files(fs, f"{rel}/{name}" if rel else name)


def detect_rule(
    fs: Listing, bases: list[str], exclude: list[str], from_root: bool
) -> dict[str, object]:
    """A runs rule for the files under the base folders, relative to them.

    A metautil rollup marks a run. Else, for JSON files and then CSV files:
    those right in the base folders are the runs; else a name found once in
    each of several folders marks one; else the files in the folder most of
    them are in are the runs. The exclude globs read paths from the root, or
    from each base.
    """
    under: list[tuple[str, str]] = []  # (base, path relative to it)
    for base in bases:
        cut = len(base) + 1 if base else 0
        for path in _walk_files(fs, base):
            rel = path[cut:]
            if not any(path_matches(x, path if from_root else rel) for x in exclude):
                under.append((base, rel))
    names = [rel.rpartition("/")[2] for _, rel in under]
    if any(path_matches(METADATA, n) for n in names):
        return {"marker": f"**/{METADATA}"}
    for ext in READ:
        mine = [(b, rel) for b, rel in under if rel.endswith(ext)]
        if any("/" not in rel for _, rel in mine):
            return {"files": f"*{ext}"}
        if not mine:
            continue
        # A name that marks a run's folder: in several folders, once in each.
        folders: dict[str, set[str]] = {}
        for base, rel in mine:
            folder, _, name = rel.rpartition("/")
            folders.setdefault(_generalize(name), set()).add(f"{base}/{folder}")
        marks = [n for n in sorted(folders) if len(folders[n]) > 1]
        if marks:
            best = max(marks, key=lambda n: (len(folders[n]), -len(n)))
            return {"marker": f"**/{best}"}
        # Else the files are runs, in the folders most of them are in.
        dirs: dict[str, int] = {}
        for _, rel in mine:
            folder = _generalize(rel.rpartition("/")[0])
            dirs[folder] = dirs.get(folder, 0) + 1
        best = max(sorted(dirs), key=lambda d: dirs[d])
        return {"files": f"{best}/*{ext}"}
    raise NewCardError("no JSON or CSV file under the scope; no runs to find")


def entry_rule(rule: dict, scopes: list[str], exclude: list[str]) -> dict:
    """A rule relative to the scope folders, as an entry's, from the root."""
    out: dict[str, object] = {}
    for key in ("marker", "files"):
        globs = rule.get(key)
        if globs is None:
            continue
        globs = [globs] if isinstance(globs, str) else list(globs)
        full = [f"{s.rstrip('/')}/{g}" for s in scopes for g in globs] or globs
        out[key] = full[0] if len(full) == 1 else full
    if exclude:
        out["exclude"] = list(exclude)
    return out


# Fields of the runs


def render_path(steps: Sequence[tuple]) -> str:
    """JSONPath text for steps: `.key`, `['key']` or `[*]`."""
    out = "$"
    for step in steps:
        if step[0] == "*":
            out += "[*]"
        elif KEY_RE.fullmatch(step[1]):
            out += f".{step[1]}"
        elif "'" not in step[1] and "\\" not in step[1]:
            out += f"['{step[1]}']"
        else:
            text = step[1].replace("\\", "\\\\").replace('"', '\\"')
            out += f'["{text}"]'
    return out


def _kind(value: object) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "datetime" if DATETIME_RE.match(value) else "string"
    return "container"


def infer_type(kinds: set[str]) -> str:
    """A row's type from the kinds of value the runs hold there."""
    kinds = kinds - {"container"}
    if not kinds:
        return "string"
    if len(kinds) == 1:
        return next(iter(kinds))
    if kinds <= {"integer", "number"}:
        return "number"
    return "string"


def _leaves(doc: object, steps: tuple, out: dict[tuple, set[str]]) -> None:
    """Each JSON leaf with a value: its path steps and its values' kinds.

    The items of a list, and the values of a key that is a number (a map by
    qubit, say), are one field each, at `[*]`.
    """
    if isinstance(doc, dict) and doc:
        for key, value in doc.items():
            step = ("*",) if NUMBER_KEY_RE.fullmatch(str(key)) else ("key", str(key))
            _leaves(value, (*steps, step), out)
    elif isinstance(doc, list) and doc:
        here = (*steps, ("*",))
        if all(not isinstance(v, (dict, list)) for v in doc):
            kinds = {_kind(v) for v in doc if v is not None}
            if kinds:
                out.setdefault(here, set()).update(kinds)
            return
        for value in doc:
            _leaves(value, here, out)
    elif doc is not None:
        out.setdefault(steps, set()).add(_kind(doc))


def _csv_columns(path: Path) -> dict[str, set[str]]:
    """A CSV file's columns with a non-empty cell, and their cells' kinds."""
    out: dict[str, set[str]] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            for name, cell in row.items():
                if not isinstance(name, str) or not name.strip():
                    continue
                if isinstance(cell, str) and cell.strip():
                    out.setdefault(name.strip(), set()).add(_kind(_cell(cell)))
    return out


def _cell(text: str) -> object:
    for kind in (int, float):
        try:
            return kind(text)
        except ValueError:
            pass
    return text


@dataclass
class _Concrete:
    """What one file of a run holds: its path in the run and its fields."""

    rel: str  # relative to the run's folder; the run's own path for a file run
    json: dict[tuple, set[str]] = field(default_factory=dict)
    columns: dict[str, set[str]] = field(default_factory=dict)


def _run_files(fs: Listing, run: Run, runs: set[str]) -> Iterator[tuple[str, str]]:
    """(path from the root, path in the run) of each file a run reads."""
    if run.is_file:
        yield run.path, run.path
        return
    base = "" if run.path == "." else run.path

    def walk(rel: str) -> Iterator[str]:
        dirs, files = fs.list(rel)
        for name in files:
            yield f"{rel}/{name}" if rel else name
        for name in dirs:
            sub = f"{rel}/{name}" if rel else name
            if sub not in runs:  # a run inside a run reads its own files
                yield from walk(sub)

    cut = len(base) + 1 if base else 0
    for path in walk(base):
        yield path, path[cut:]


def _rolled_up(root: Path, files: list[tuple[str, str]]) -> set[str]:
    """The fragment files a run's metautil rollup holds, by path in the run.

    The rollup, `q8020_metadata_<id>.json`, holds each fragment the run's
    folder has as `q8020_<kind>_<id>.json` or `q8020_sweep_<kind>_<id>.json`
    under its `<kind>` key.
    """
    kinds: set[str] = set()
    for path, rel in files:
        if "/" not in rel and path_matches(METADATA, rel):
            try:
                with (root / path).open(encoding="utf-8") as fh:
                    doc = json.load(fh)
            except (OSError, UnicodeDecodeError, ValueError):
                continue
            if isinstance(doc, dict):
                kinds |= {str(k) for k in doc}
    out = set()
    for _, rel in files:
        m = FRAGMENT_RE.fullmatch(rel) if "/" not in rel else None
        if m and not path_matches(METADATA, rel):
            kind = m.group(1)
            if kind in kinds or kind.rpartition("_")[0] in kinds:
                out.add(rel)
    return out


def run_contents(
    root: Path,
    fs: Listing,
    run: Run,
    runs: set[str],
    skipped: list[str],
    rollup: bool = False,
) -> list[_Concrete]:
    """The JSON and CSV files of a run, each with its fields.

    With `rollup`, a fragment that the run's metautil rollup holds is not
    read, as the rollup gives its fields.
    """
    out = []
    files = sorted(  # the rollup first, so that its fields lead the table
        _run_files(fs, run, runs), key=lambda f: not path_matches(METADATA, f[1])
    )
    held = _rolled_up(root, files) if rollup and not run.is_file else set()
    for path, rel in files:
        if not path.endswith(READ) or re.search(r"\s", rel) or rel in held:
            continue
        full = root / path
        try:
            if full.stat().st_size > TOO_BIG:
                skipped.append(f"{path}: larger than {TOO_BIG} bytes")
                continue
            one = _Concrete(rel)
            if path.endswith(".csv"):
                one.columns = _csv_columns(full)
            else:
                with full.open(encoding="utf-8") as fh:
                    _leaves(json.load(fh), (), one.json)
        except (OSError, UnicodeDecodeError, ValueError, csv.Error) as exc:
            skipped.append(f"{path}: {type(exc).__name__}")
            continue
        out.append(one)
    return out


def contents_of(
    root: Path,
    fs: Listing,
    runs: list[Run],
    skipped: list[str],
    rollup: bool = False,
) -> list[tuple[Run, list[_Concrete]]]:
    """Each run with the fields of each JSON and CSV file it reads."""
    paths = {r.path for r in runs if not r.is_file}
    return [(r, run_contents(root, fs, r, paths, skipped, rollup)) for r in runs]


def found_fields(contents: list[tuple[Run, list[_Concrete]]]) -> dict[str, Found]:
    """Every field the runs carry, by where text, files and paths in order."""
    by_where: dict[str, Found] = {}
    trie: dict = {}
    for run, files in contents:
        for one in files:
            glob = None if run.is_file else _generalize(one.rel)
            items: list[tuple[tuple, Found]] = []
            for steps, kinds in one.json.items():
                items.append(((glob, *steps), Found(glob, steps, None, set(kinds))))
            for name, kinds in one.columns.items():
                items.append(
                    ((glob, ("col", name)), Found(glob, None, name, set(kinds)))
                )
            for order, found in items:
                hit = by_where.get(found.where)
                if hit is None:
                    by_where[found.where] = found
                    node = trie
                    for step in order:
                        node = node.setdefault(step, {})
                    node[_END] = found.where
                else:
                    hit.kinds |= found.kinds
    ordered: list[str] = []

    def visit(node: dict) -> None:
        if _END in node:
            ordered.append(node[_END])
        for step, child in node.items():
            if step is not _END:
                visit(child)

    visit(trie)
    return {w: by_where[w] for w in ordered}


def reads(
    term: CardTerm, rel: str, steps: tuple | None, column: str | None, is_file: bool
) -> bool:
    """Whether a row's where reads a field of one file of a run, or above it.

    A JSONPath reads the leaf it selects and every leaf under what it selects.
    """
    if term.located != "from":
        return False
    for loc in term.locators:
        glob = loc.get("file")
        if glob is None and not is_file:
            continue
        if glob is not None and not path_matches(str(glob), rel):
            continue
        if "column" in loc:
            if column is not None and str(loc["column"]).strip() == column:
                return True
            continue
        if steps is None:
            continue
        want = parse_path(str(loc.get("path", "$")))
        if len(want) <= len(steps) and all(
            w == s or ("*",) in (w, s) for w, s in zip(want, steps)
        ):
            return True
    return False


# Names


def _words(text: str) -> str:
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", text).lower()
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def _segments(found: Found) -> list[str]:
    """The words a field's name is made from, outermost first."""
    segs = []
    if found.file:
        stem = re.sub(r"\.(json|csv)$", "", found.file.rpartition("/")[2])
        segs.append(_words(stem.replace("*", "")))
    if found.column is not None:
        segs.append(_words(found.column))
    for step in found.steps or ():
        if step[0] == "key":
            segs.append(_words(step[1]))
    segs = [s for s in segs if s] or ["field"]
    if found.steps and found.steps[-1] == ("*",):
        segs[-1] += "_items"
    return segs


def field_names(found: Sequence[Found], taken: set[str] = frozenset()) -> list[str]:
    """A short name for each field: the fewest last words that are unique.

    Names in `taken` are avoided; a tie no word can break gets a number.
    """
    segs = [_segments(f) for f in found]
    depth = [1] * len(found)

    def name(i: int) -> str:
        return "_".join(segs[i][-depth[i] :])

    while True:
        groups: dict[str, list[int]] = {}
        for i in range(len(found)):
            groups.setdefault(name(i), []).append(i)
        grew = False
        for key, members in groups.items():
            if len(members) < 2 and key not in taken:
                continue
            for i in members:
                if depth[i] < len(segs[i]):
                    depth[i] += 1
                    grew = True
        if not grew:
            break
    out: list[str] = []
    used = set(taken)
    for i in range(len(found)):
        base = name(i)
        text, n = base, 1
        while text in used:
            n += 1
            text = f"{base}_{n}"
        used.add(text)
        out.append(text)
    return out


# The draft


def _yaml(value: object) -> str:
    """A front matter value: a JSON scalar or list, which YAML reads alike."""
    return json.dumps(value, ensure_ascii=False)


def _front_matter(
    kind: str,
    key: str,
    source: Source,
    rule: dict,
    scopes: list[str],
    formats: list[str],
) -> str:
    today = datetime.now(timezone.utc).date().isoformat()
    lines = ["---"]
    todo = [
        "# To complete: uncomment each line below and write its value.",
        f"# title: {TODO}",
    ]
    if kind == "entry":
        lines += [f"id: {key}", "kind: data"]
        lines.append(f"url: {source.url}" if source.url else f"# url: {TODO}")
        lines.append(f"ref: {_yaml(source.ref)}" if source.ref else f"# ref: {TODO}")
        todo += [
            f"# access: {TODO}  # public, restricted or non-public",
            f"# license: {TODO}  # an SPDX expression, or none-stated",
            f"# description: {TODO}  # 50 to 5000 characters",
            f"# contact: {TODO}  # an email address or a URL to ask at",
        ]
        lines += [f"listed: {_yaml(today)}"]
    else:
        part = key.split("/")[-1]
        lines += ['part: "0.6"', f"id: {part}", f"scope: {_yaml(scopes)}"]
    if formats:
        lines.append(f"formats: {_yaml(formats)}")
    if rule:
        lines.append("runs:")
    for name in ("marker", "files", "exclude"):
        if name in rule:
            lines.append(f"  {name}: {_yaml(rule[name])}")
    return "\n".join([*lines, *todo, "---"]) + "\n"


def _body(kind: str, table: str, comment: str) -> str:
    sections = (
        ["Summary", "Access", "License and reuse", "Provenance", "Structure"]
        if kind == "entry"
        else ["Summary"]
    )
    out = [f"\n# {TODO}: the card's title\n"]
    for name in sections:
        out.append(f"## {name}\n\n{TODO}\n")
    out.append(f"## {SECTION}\n\n{table}\n{comment}")
    out.append(f"## Quality and known issues\n\n{TODO}\n")
    return "\n".join(out)


def _comment(sha: str | None, n: int, counts: list[tuple[str, int | str]]) -> str:
    at = f" at {sha[:7]}" if sha else ""
    lines = [
        f"<!-- q8020-reg new-card found {n} runs{at}. The runs each row is found",
        "in, as extract --summary counts them:",
        "",
    ]
    for name, count in counts:
        lines.append(
            f"{name} {count}/{n}" if isinstance(count, int) else (f"{name} {count}")
        )
    lines += [
        "",
        "Write each row's meaning, unit and UCUM code, check its type, delete",
        "the rows not wanted, then delete this comment. -->",
    ]
    return "\n".join(lines) + "\n"


def _media(found: dict[str, Found], runs: list[Run]) -> list[str]:
    names = [f.file or "" for f in found.values()] + [r.path for r in runs if r.is_file]
    out = []
    if any(n.endswith(".json") for n in names):
        out.append("application/json")
    if any(n.endswith(".csv") for n in names):
        out.append("text/csv")
    return out


def _tree(
    root: Path,
    kind: str,
    key: str,
    data: dict,
    body: str,
    registry: Path | None,
) -> tuple[Tree, Card]:
    """A tree holding the draft, to find its runs as the resolver does."""
    if kind == "part" and registry is not None:
        tree = load_tree(registry)
        if tree.registry.error is not None:
            raise NewCardError(f"--registry {registry}: {tree.registry.error}")
        if tree.registry.spec != SPEC_06:
            raise NewCardError(
                f"--registry {registry} is at spec {tree.registry.spec}; run "
                "q8020-reg migrate first"
            )
        if tree.card(key) is not None:
            raise NewCardError(f"{key}: the registry already holds this card")
    else:
        reg = Card(kind="registry", root=root, path=root / "registry.md")
        reg.data = {"registry": SPEC_06, "id": "draft"}
        tree = Tree(root=root, registry=reg, entries=[], parts={})
    entry_id, _, part_id = key.partition("/")
    if kind == "entry":
        card = Card(
            kind="entry",
            root=tree.root,
            entry=entry_id,
            data=data,
            body=body,
            path=tree.root / "entries" / f"{entry_id}.md",
        )
        card.parent = tree.registry
        tree.entries.append(card)
        return tree, card
    entry = tree.card(entry_id)
    if entry is None:
        entry = Card(
            kind="entry",
            root=tree.root,
            entry=entry_id,
            data={"kind": "data"},
            path=tree.root / "entries" / f"{entry_id}.md",
        )
        entry.parent = tree.registry
        tree.entries.append(entry)
    card = Card(
        kind="part",
        root=tree.root,
        entry=entry_id,
        data=data,
        body=body,
        path=tree.root / "entries" / entry_id / f"{part_id}.md",
    )
    card.parent = entry
    tree.parts.setdefault(entry_id, []).append(card)
    return tree, card


def draft_card(
    source: Source,
    key: str,
    scopes: list[str],
    exclude: list[str],
    marker: list[str] | None = None,
    files: list[str] | None = None,
    registry: Path | None = None,
) -> Draft:
    """Draft the card `key` (`<entry>` or `<entry>/<part>`) from its data."""
    kind = "part" if "/" in key else "entry"
    for name in key.split("/"):
        if not ID_RE.fullmatch(name):
            raise NewCardError(f"{name}: an id is lowercase words joined by -")
    if kind == "part" and not scopes:
        raise NewCardError("a part needs --scope")
    fs = Listing(source.root)
    bases = [""]
    if scopes:
        bases = []
        for scope in scopes:
            hit = fs.glob("", scope, "dir")
            if not hit:
                raise NewCardError(f"--scope {scope} matches no folder")
            bases += [b for b in hit if b not in bases]
    rule: dict = {}
    if marker or files:
        rule = {"marker": marker} if marker else {"files": files}
        rule = {k: v[0] if len(v) == 1 else v for k, v in rule.items()}
    if kind == "entry":
        rule = rule or detect_rule(fs, bases, exclude, from_root=True)
        rule = entry_rule(rule, scopes, exclude)
        data = {"id": key, "kind": "data", "runs": rule}
    else:
        data = {"part": SPEC_06, "id": key.split("/")[-1], "scope": scopes}
    tree, card = _tree(source.root, kind, key, data, "", registry)
    runs = _runs(tree, card, source.root) if kind == "entry" or not rule else []
    if kind == "part" and not runs:
        # A part keeps the rule above it where that finds its runs.
        rule = rule or detect_rule(fs, bases, exclude, from_root=False)
        card.data["runs"] = {**rule, **({"exclude": exclude} if exclude else {})}
        rule = card.data["runs"]
        runs = _runs(tree, card, source.root)
    if not runs:
        raise NewCardError(f"the runs rule {rule or '(none)'} finds no run")
    skipped: list[str] = []
    contents = contents_of(source.root, fs, runs, skipped, rollup=True)
    found = found_fields(contents)
    above: list[CardTerm] = []
    if kind == "part" and card.parent is not None:
        try:
            above = list(card_fields(tree, card.parent.key))
        except ResolveError as exc:
            raise NewCardError(str(exc)) from exc
    own = [
        f
        for f in found.values()
        if not any(
            reads(t, rel, steps, column, is_file)
            for rel, steps, column, is_file in _concrete_of(f, contents)
            for t in above
        )
    ]
    names = field_names(own, {t.name for t in above})
    rows = [
        Row(
            name,
            TODO,
            TODO,
            TODO if infer_type(f.kinds) in COUNTED else "",
            infer_type(f.kinds),
            f.where,
        )
        for name, f in zip(names, own)
    ]
    card.body = f"## {SECTION}\n\n{render_table(rows)}"
    card.__dict__.pop("table", None)
    counts = _counts(tree, card, source.root)
    dropped = [t.name for t in above if counts.get(t.name) == 0]
    if dropped:
        rows += [Row(n, "", "", "", "", ABSENT) for n in dropped]
        card.body = f"## {SECTION}\n\n{render_table(rows)}"
        card.__dict__.pop("table", None)
        counts = {**counts, **{n: "absent" for n in dropped}}
    listed = [(r.name, counts.get(r.name, 0)) for r in rows]
    table = render_table(rows)
    text = _front_matter(kind, key, source, rule, scopes, _media(found, runs))
    text += _body(kind, table, _comment(source.commit, len(runs), listed))
    return Draft(key, text, len(runs), len(rows), rule, skipped)


def _runs(tree: Tree, card: Card, root: Path) -> list[Run]:
    try:
        return find_runs(tree, card.key, root)
    except ResolveError as exc:
        raise NewCardError(str(exc)) from exc


def _concrete_of(
    found: Found, contents: list[tuple[Run, list[_Concrete]]]
) -> Iterator[tuple[str, tuple | None, str | None, bool]]:
    """The files of the runs a field sits in, as `reads` takes them."""
    for run, files in contents:
        for one in files:
            glob = None if run.is_file else _generalize(one.rel)
            if glob != found.file:
                continue
            if found.steps is not None and found.steps in one.json:
                yield one.rel, found.steps, None, run.is_file
            elif found.column is not None and found.column in one.columns:
                yield one.rel, None, found.column, run.is_file
            else:
                continue
            return


def _counts(tree: Tree, card: Card, root: Path) -> dict[str, int | str]:
    """The runs each field of the draft is found in, by extract --summary."""
    try:
        summary = summarize(tree, card.key, root)
    except ResolveError as exc:
        raise NewCardError(str(exc)) from exc
    for each in summary.cards:
        if each.key == card.key:
            return dict(each.terms)
    return {}


def write_draft(draft: Draft, out: Path) -> None:
    """Write a draft, never over a file that is there."""
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with out.open("x", encoding="utf-8") as fh:
            fh.write(draft.text)
    except FileExistsError:
        raise NewCardError(f"{out} is there; new-card never overwrites a card")


# Fields no row reads (R6)


def unannounced(tree: Tree, card: str, data: Path) -> tuple[int, list[tuple[str, int]]]:
    """The fields a card's runs carry that no row in force for a run reads.

    Returns the card's run count and, per field's where text, the runs that
    carry it unread.
    """
    pairs = run_fields(tree, card, data)
    runs = [r for r, _ in pairs]
    contents = contents_of(data, Listing(data), runs, [])
    order = list(found_fields(contents))
    counts: dict[str, int] = {}
    for (run, terms), (_, files) in zip(pairs, contents):
        unread: set[str] = set()
        for one in files:
            glob = None if run.is_file else _generalize(one.rel)
            for steps in one.json:
                if not any(reads(t, one.rel, steps, None, run.is_file) for t in terms):
                    unread.add(Found(glob, steps, None).where)
            for column in one.columns:
                if not any(reads(t, one.rel, None, column, run.is_file) for t in terms):
                    unread.add(Found(glob, None, column).where)
        for where in unread:
            counts[where] = counts.get(where, 0) + 1
    rank = {w: i for i, w in enumerate(order)}
    listed = sorted(counts.items(), key=lambda kv: rank.get(kv[0], len(rank)))
    return len(runs), listed


def unannounced_lines(tree: Tree, card: str, data: Path) -> list[str]:
    """The UNANNOUNCED lines `extract --summary --unannounced` adds."""
    n, listed = unannounced(tree, card, data)
    key = card.strip("/")
    hit = tree.card(key)
    if hit is not None:
        key = hit.key
    return [f"UNANNOUNCED {key} {where} {runs}/{n}" for where, runs in listed]
