"""Write a run's metautil metadata as an RO-Crate: ``q8020-crate``.

A run directory holding a rollup, ``q8020_metadata_<id>.json``, becomes a
Process Run Crate 0.6 (RO-Crate 1.3) ``ro-crate-metadata.json``: the run as
one ``CreateAction`` (a harvested run gets a second one, for the harvest), the
run's files as data entities split into the action's inputs and outputs, the
solver code with its packages, and the backend with any calibration snapshot.
Every listed file carries its SHA-256 digest and size. The crate goes to a
mirror tree under ``--out``; the run directory is only read. With
``--with-data`` the run's files are copied in beside the metadata, an
attached crate, or with ``--zip`` written as one ZIP; files that are missing
or are Git LFS pointers are refused. With ``--registry`` the root's
``variableMeasured`` holds the run's value of each field its result registry
card gives one for, named, described and in the unit as the card's row states
them. Hostnames and absolute local paths never reach the crate's metadata.
See docs/run-crate.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import os
import re
import subprocess
import sys
import warnings
import zipfile
from collections.abc import Sequence
from datetime import datetime, timezone
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any
from urllib.parse import quote

from q8020_cfd_metautil.code_provenance import strip_url_credentials

try:  # the [registry] extra; only --registry needs it
    from q8020_cfd_metautil.result_reg.cards import Tree, load_tree
    from q8020_cfd_metautil.result_reg.resolve import (
        Field,
        ResolveError,
        card_fields,
        extract,
    )
    from q8020_cfd_metautil.result_reg.resolve import find_runs as card_runs
except ModuleNotFoundError as exc:
    REGISTRY_MISSING: ModuleNotFoundError | None = exc
else:
    REGISTRY_MISSING = None

log = logging.getLogger(__name__)

CRATE_FILE = "ro-crate-metadata.json"
ROLLUP_GLOB = "q8020_metadata_*.json"
RO_CRATE = "https://w3id.org/ro/crate/1.3"
PROCESS_RUN_CRATE = "https://w3id.org/ro/wfrun/process/0.6"
CONTEXT = [f"{RO_CRATE}/context", "https://w3id.org/ro/terms/workflow-run/context"]
HARVESTER_URL = "https://github.com/Q8020-CFD/q8020-cfd-metautil"
CODE_ID = "#code"
HARVESTER_ID = "#q8020-harvest"
SCRIPT_TYPE = ["File", "SoftwareSourceCode"]
COMPLETED = "http://schema.org/CompletedActionStatus"
FAILED = "http://schema.org/FailedActionStatus"
NO_LICENSE = "No license is recorded with these data; ask their owner."

# The action's inputs: case, parameter and config files. Every other file
# of the run is an output.
INPUT_PATTERNS = (
    "q8020_case_*.json",
    "q8020_sweep_case_*.json",
    "q8020_params_*.json",
    "*.toml",
    "*.yaml",
    "*.yml",
    "*.ini",
    "*.cfg",
)
MEDIA_TYPES = {
    ".csv": "text/csv",
    ".json": "application/json",
    ".log": "text/plain",
    ".md": "text/markdown",
    ".patch": "text/x-diff",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".toml": "application/toml",
    ".txt": "text/plain",
    ".yaml": "application/yaml",
    ".yml": "application/yaml",
}
BACKEND_PROPERTIES = ("type", "num_qubits", "method", "noise")
CALIBRATION_KEYS = ("captured_at", "t1", "t2", "readout_error", "gate_error")
HOST_KEYS = {"hostname", "host", "run_host"}
LOCAL_PATH = re.compile(r"^(/|~/|[A-Za-z]:[\\/])")
# A Git LFS pointer is a small text file whose first line names the spec.
LFS_POINTER_MAX = 1024
LFS_HEADERS = (
    b"version https://git-lfs.github.com/spec/",
    b"version https://hawser.github.com/spec/v1",
)
ZIP_SUFFIX = ".crate.zip"
ZIP_DATE = (1980, 1, 1, 0, 0, 0)  # every entry's time, for the same bytes
# Entries this size or more are written as ZIP64, well short of ZIP32's 2 GiB
# limit, so a deflated entry's growth cannot cross it; smaller stay plain ZIP.
ZIP64_FROM = 1 << 30
CHUNK = 1 << 20

Entity = dict[str, Any]


def _ref(entity_id: str) -> dict[str, str]:
    return {"@id": entity_id}


def _refs(ids: list[str]) -> list[dict[str, str]]:
    return [_ref(i) for i in ids]


def _q(text: Any) -> str:
    return quote(str(text), safe="")


def _fragments(rollup: dict, section: str) -> list[dict]:
    """A rollup section as its list of fragment dicts (a dict alone, too)."""
    value = rollup.get(section)
    values = value if isinstance(value, list) else [value]
    return [v for v in values if isinstance(v, dict)]


def _first(fragments: list[dict], key: str) -> Any:
    """The first value of *key* across *fragments* that is not empty."""
    for fragment in fragments:
        value = fragment.get(key)
        if value not in (None, "", [], {}):
            return value
    return None


def _username(user: Any) -> str | None:
    if isinstance(user, dict) and user.get("username"):
        return str(user["username"])
    return None


def _basename(path: Any) -> str | None:
    """A file name without its directories: entry points can be full paths."""
    if not path:
        return None
    return PureWindowsPath(PurePosixPath(str(path)).name).name or None


def _http_url(remote: Any) -> str | None:
    """A git remote as a credential-free https URL, or None if it is local."""
    if not isinstance(remote, str):
        return None
    url = strip_url_credentials(remote) or ""
    scp = re.match(r"^[\w.-]+@([\w.-]+):(.+)$", url)
    if scp:
        url = f"https://{scp.group(1)}/{scp.group(2)}"
    url = url.rstrip("/").removesuffix(".git")
    return url if re.match(r"^https?://", url) else None


def _hostnames(value: Any) -> set[str]:
    """Every hostname a rollup records, at any depth."""
    found: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key in HOST_KEYS and isinstance(item, str) and len(item) > 1:
                found.add(item)
            found |= _hostnames(item)
    elif isinstance(value, list):
        for item in value:
            found |= _hostnames(item)
    return found


def _strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _local(text: str, hostnames: set[str]) -> bool:
    """Whether *text* is an absolute local path or holds a hostname."""
    return bool(LOCAL_PATH.match(text)) or any(h in text for h in hostnames)


def _check_shareable(crate: dict, hostnames: set[str], where: Path) -> None:
    """Refuse a crate holding a hostname or an absolute local path (R8)."""
    for text in _strings(crate):
        if _local(text, hostnames):
            raise ValueError(f"{where}: the crate would hold a local detail: {text!r}")


def _find_rollup(run_dir: Path) -> Path:
    rollups = sorted(run_dir.glob(ROLLUP_GLOB))
    if not rollups:
        raise ValueError(f"{run_dir}: no {ROLLUP_GLOB} rollup in the directory")
    if len(rollups) > 1:
        names = ", ".join(p.name for p in rollups)
        raise ValueError(f"{run_dir}: more than one rollup ({names})")
    return rollups[0]


def _load_rollup(path: Path) -> dict:
    try:
        rollup = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path}: not a readable JSON rollup: {exc}") from exc
    if not isinstance(rollup, dict):
        raise ValueError(f"{path}: the rollup is not a JSON object")
    return rollup


def _repo_root(run_dir: Path) -> Path | None:
    """The nearest folder at or above *run_dir* that holds ``.git``."""
    for folder in (run_dir, *run_dir.parents):
        if (folder / ".git").exists():
            return folder
    return None


def crate_path(run_dir: Path, out_dir: Path) -> Path:
    """Where *run_dir*'s crate goes: its data repo path mirrored under *out_dir*."""
    run = Path(run_dir).resolve()
    root = _repo_root(run) or run
    return Path(out_dir) / run.relative_to(root) / CRATE_FILE


def _walk(run_dir: Path) -> tuple[list[str], list[str]]:
    """The run's files and subfolders, as sorted POSIX paths relative to it.
    Hidden entries and a crate at the top are left out."""
    files: list[str] = []
    folders: list[str] = []
    for root, dirs, names in os.walk(run_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        rel = Path(root).relative_to(run_dir)
        for d in dirs:
            folders.append((rel / d).as_posix())
        for name in sorted(names):
            if name.startswith(".") or (rel == Path(".") and name == CRATE_FILE):
                continue
            files.append((rel / name).as_posix())
    return sorted(files), sorted(folders)


def _citation(root: Path | None) -> tuple[str | None, Entity | None]:
    """The license and first author a data repo's CITATION.cff names."""
    cff = root / "CITATION.cff" if root else None
    if cff is None or not cff.is_file():
        return None, None
    license_id = None
    author: dict[str, str] = {}
    section = None
    for line in cff.read_text(encoding="utf-8").splitlines():
        top = re.match(r"^([\w-]+):\s*(.*?)\s*$", line)
        if top:
            section, value = top.group(1), top.group(2).strip("'\"")
            if section == "license" and value:
                license_id = value
            continue
        item = re.match(r"^\s*(-\s+)?([\w-]+):\s*(.*?)\s*$", line)
        if section == "license" and license_id is None:
            listed = re.match(r"^\s*-\s+(\S+)\s*$", line)
            license_id = listed.group(1).strip("'\"") if listed else None
        elif section == "authors" and item:
            if item.group(1) and author:
                section = None  # only the first author
                continue
            author[item.group(2)] = item.group(3).strip("'\"")
    publisher = None
    if author.get("name"):
        name = author["name"]
        publisher = {"@id": f"#organization-{_q(name)}", "@type": "Organization"}
        publisher["name"] = name
    elif author.get("family-names"):
        name = " ".join(
            n for n in (author.get("given-names"), author["family-names"]) if n
        )
        publisher = {"@id": f"#person-{_q(name)}", "@type": "Person", "name": name}
    return license_id, publisher


def _date_published(rollup: dict, rollup_path: Path) -> str:
    """The run's latest recorded time; else the rollup file's, as UTC."""
    experiment = _fragments(rollup, "experiment")
    harvested = _first(experiment, "harvested") or {}
    for value in (
        _first(_fragments(rollup, "exec_stats"), "end_time"),
        harvested.get("timestamp") if isinstance(harvested, dict) else None,
        _first(experiment, "timestamp"),
    ):
        if isinstance(value, str) and re.match(r"^\d{4}-\d{2}-\d{2}", value):
            return value
    mtime = datetime.fromtimestamp(rollup_path.stat().st_mtime, timezone.utc)
    return mtime.strftime("%Y-%m-%dT%H:%M:%SZ")


def _digest(path: Path) -> tuple[str, int]:
    """The SHA-256 hex digest and the size in bytes of *path*'s content."""
    sha = hashlib.sha256()
    size = 0
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            sha.update(chunk)
            size += len(chunk)
    return sha.hexdigest(), size


def _is_lfs_pointer(path: Path) -> bool:
    """Whether *path* holds a Git LFS pointer in place of its content."""
    if path.stat().st_size > LFS_POINTER_MAX:
        return False
    return path.read_bytes().startswith(LFS_HEADERS)


def _check_files(run_dir: Path, files: list[str], with_data: bool) -> None:
    """Refuse a run with listed files that are missing (R13), or, when
    packing, are Git LFS pointers; without packing, warn of the pointers."""
    missing = [rel for rel in files if not (run_dir / rel).is_file()]
    pointers = [rel for rel in files if rel not in missing]
    pointers = [rel for rel in pointers if _is_lfs_pointer(run_dir / rel)]
    problems = [f"{rel} is missing" for rel in missing]
    if with_data:
        problems += [f"{rel} is a Git LFS pointer, not its content" for rel in pointers]
    elif pointers:
        log.warning(
            "%s: Git LFS pointers, described as the pointer files: %s",
            run_dir,
            ", ".join(pointers),
        )
    if problems:
        raise ValueError(f"{run_dir}: cannot pack the run: " + "; ".join(problems))


def _data_entities(
    files: list[str], folders: list[str], run_dir: Path, base: str
) -> tuple[dict[str, Entity], list[str]]:
    """File and Dataset entities, and the ids the root's hasPart lists. Each
    file carries its SHA-256 digest and its size in bytes (R12)."""
    entities: dict[str, Entity] = {}
    top: list[str] = []
    for rel in files:
        path = PurePosixPath(rel)
        sha256, size = _digest(run_dir / rel)
        entity: Entity = {
            "@id": base + quote(rel),
            "@type": "File",
            "name": path.name,
            "contentSize": str(size),
            "sha256": sha256,
        }
        media = MEDIA_TYPES.get(path.suffix.lower())
        if media:
            entity["encodingFormat"] = media
        entities[rel] = entity
    for rel in folders:
        entities[rel + "/"] = {
            "@id": base + quote(rel) + "/",
            "@type": "Dataset",
            "name": PurePosixPath(rel).name,
            "hasPart": [],
        }
    for rel in sorted(entities):
        parent = PurePosixPath(rel.rstrip("/")).parent.as_posix()
        if parent == ".":
            top.append(entities[rel]["@id"])
        else:
            entities[parent + "/"]["hasPart"].append(_ref(entities[rel]["@id"]))
    return {e["@id"]: e for e in entities.values()}, top


def _code_entities(code: list[dict]) -> tuple[Entity, list[Entity]]:
    """The solver code as a script, with its packages (R3, R5).

    The code is a ``File`` and ``SoftwareSourceCode`` with a local id: its
    bytes are not in the crate, and a rollup often records no repo or
    commit, which a ``SoftwareApplication`` would need.
    """
    entry = _basename(_first(code, "entry_point"))
    algorithm = _first(code, "algorithm")
    prov = _first(code, "code_provenance")
    prov = prov if isinstance(prov, dict) else {}
    commit, remote = prov.get("commit"), prov.get("remote_url")
    versions = _first(code, "code_versions")
    if not commit and isinstance(versions, dict) and len(versions) == 1:
        (only,) = versions.values()
        if isinstance(only, dict):
            commit, remote = only.get("commit"), remote or only.get("repo")
    url = _http_url(remote)
    name = entry or algorithm or (url.rsplit("/", 1)[-1] if url else "solver code")
    entity: Entity = {"@id": CODE_ID, "@type": SCRIPT_TYPE, "name": str(name)}
    extra: list[Entity] = []
    if url:
        entity["codeRepository"] = url
        entity["url"] = url
    if commit:
        entity["version"] = str(commit)
    if algorithm:
        entity["description"] = f"Solver code; algorithm {algorithm}."
    props = []
    if isinstance(prov.get("dirty"), bool):
        props.append(("dirty", prov["dirty"], "The checkout had local changes."))
    if prov.get("captured_at_harvest") is True:
        note = "The commit was read at harvest time, not when the run started."
        props.append(("captured_at_harvest", True, note))
    for key, value, note in props:
        extra.append(
            {
                "@id": f"#code-{key}",
                "@type": "PropertyValue",
                "name": key,
                "value": value,
                "description": note,
            }
        )
    if props:
        entity["additionalProperty"] = _refs([f"#code-{key}" for key, _, _ in props])
    packages = _packages(_first(code, "library_versions_before"))
    ids = []
    for pkg_name, version in packages:
        # The rollup has only name and version; the id is the PyPI release
        # page for them, which a package from elsewhere lacks.
        pid = f"https://pypi.org/project/{_q(pkg_name)}/{_q(version)}/"
        ids.append(pid)
        extra.append(
            {
                "@id": pid,
                "@type": "SoftwareApplication",
                "name": pkg_name,
                "url": pid,
                "version": version,
            }
        )
    if ids:
        entity["softwareRequirements"] = _refs(ids)
    return entity, extra


def _packages(libraries: Any) -> list[tuple[str, str]]:
    """(name, version) pairs of a ``library_versions_before`` record, sorted."""
    if not isinstance(libraries, dict):
        return []
    packages = libraries.get("packages")
    pairs: set[tuple[str, str]] = set()
    if isinstance(packages, dict):
        items = packages.items()
    elif isinstance(packages, list):
        items = [
            (p.get("name"), p.get("version")) for p in packages if isinstance(p, dict)
        ]
    else:
        items = []
    for pkg_name, version in items:
        if pkg_name and version is not None:
            pairs.add((str(pkg_name), str(version)))
    return sorted(pairs, key=lambda p: (p[0].lower(), p[0], p[1]))


def _backend_entities(backend: list[dict]) -> list[Entity]:
    """The backend, its vendor, properties and calibration snapshot (R6)."""
    if not backend:
        return []
    name = str(_first(backend, "name") or "unknown")
    bid = f"#backend-{_q(name)}"
    entity: Entity = {"@id": bid, "@type": "IndividualProduct", "name": name}
    entities = [entity]
    vendor = _first(backend, "vendor")
    if vendor:
        vid = f"#vendor-{_q(vendor)}"
        entities.append({"@id": vid, "@type": "Organization", "name": str(vendor)})
        entity["manufacturer"] = _ref(vid)
    props = []
    for key in BACKEND_PROPERTIES:
        value = _first(backend, key)
        if value is None and any(key in f for f in backend):
            value = next(f[key] for f in backend if key in f)
        if value is not None and not isinstance(value, (dict, list)):
            pid = f"{bid}-{key}"
            props.append(pid)
            entities.append(
                {"@id": pid, "@type": "PropertyValue", "name": key, "value": value}
            )
    if props:
        entity["additionalProperty"] = _refs(props)
    if any(_first(backend, key) is not None for key in CALIBRATION_KEYS):
        cid = f"#calibration-{_q(name)}"
        calibration: Entity = {
            "@id": cid,
            "@type": "CreativeWork",
            "name": f"Calibration snapshot of {name}",
            "description": (
                "The qubit and gate calibration the run's backend section "
                "records: T1, T2, readout and gate errors."
            ),
            "about": _ref(bid),
        }
        captured = _first(backend, "captured_at")
        if captured is not None:
            calibration["dateCreated"] = str(captured)
        entity["subjectOf"] = _ref(cid)
        entities.append(calibration)
    return entities


def _person(username: str | None) -> Entity | None:
    if not username:
        return None
    return {"@id": f"#person-{_q(username)}", "@type": "Person", "name": username}


class Registry:
    """A result registry, read through q8020-reg's resolver: which card a run
    belongs to, and its value of each of that card's fields.

    A run is looked for among the data entries whose ``url`` is the data
    repo's ``origin`` remote, else among all of them. Runs and values are
    found once per data repo and card, so a tree of runs reads each once.
    """

    def __init__(self, root: Path) -> None:
        """Read the registry at *root*; ValueError if it cannot be read."""
        if REGISTRY_MISSING is not None:
            raise ValueError(
                f"--registry needs {REGISTRY_MISSING.name}: pip install "
                "'q8020-cfd-metautil[registry]'"
            )
        self.tree: Tree = load_tree(Path(root))
        if self.tree.registry.error is not None:
            raise ValueError(
                f"{root}: not a readable result registry: "
                f"{self.tree.registry.rel}: {self.tree.registry.error}"
            )
        self.name = self.tree.registry.key
        self._runs: dict[tuple[Path, str], dict[str, str]] = {}
        self._values: dict[tuple[Path, str], dict[str, dict]] = {}

    def values(self, run_dir: Path) -> list[tuple[Field, object]]:
        """Each field of the run's card that the run gives a value for, with
        that value as ``q8020-reg extract`` gives it, in the card's order.

        Raises ValueError on a card error; warns and gives none when no card,
        or more than one entry, finds the run.
        """
        run = Path(run_dir).resolve()
        data = _repo_root(run) or run
        rel = run.relative_to(data).as_posix()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                found = self._card_of(data, rel)
                if found is None:
                    return []
                row = self._extracted(data, found).get(rel, {})
                fields = card_fields(self.tree, found)
            except ResolveError as exc:
                raise ValueError(f"{run_dir}: registry {self.name}: {exc}") from exc
            finally:
                for w in caught:
                    log.warning("%s: registry %s: %s", run_dir, self.name, w.message)
        out = []
        for f in fields:
            value = row.get(f.name)
            if value is None or (isinstance(value, float) and not math.isfinite(value)):
                continue
            out.append((f, value))
        return out

    def _card_of(self, data: Path, rel: str) -> str | None:
        """The key of the card that finds the run at *rel* in *data*."""
        entries = [
            e
            for e in self.tree.entries
            if e.error is None and e.data.get("kind") in ("data", "both")
        ]
        remote = _http_url(_origin(data))
        mine = [e for e in entries if remote and _same_url(e.data.get("url"), remote)]
        hits: dict[str, str] = {}
        for entry in mine or entries:
            key = (data, entry.key)
            if key not in self._runs:
                runs = card_runs(self.tree, entry.key, data)
                self._runs[key] = {r.path: r.card for r in runs if not r.is_file}
            if rel in self._runs[key]:
                hits[entry.key] = self._runs[key][rel]
        if len(hits) == 1:
            return next(iter(hits.values()))
        if hits:
            names = " and ".join(sorted(hits))
            warnings.warn(f"entries {names} both find the run; no values added")
        else:
            warnings.warn("no card finds the run; no values added")
        return None

    def _extracted(self, data: Path, card: str) -> dict[str, dict]:
        """``q8020-reg extract``'s values of a card's runs, by run path."""
        key = (data, card)
        if key not in self._values:
            rows = extract(self.tree, card, data)
            self._values[key] = {str(r["run"]): dict(r["values"]) for r in rows}
        return self._values[key]


def _origin(root: Path) -> str | None:
    """The ``origin`` remote of the git checkout at *root*, if any."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "config", "--get", "remote.origin.url"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def _same_url(url: Any, other: str) -> bool:
    """Whether a card's *url* names the repo at the https URL *other*."""
    mine = _http_url(url)
    return mine is not None and mine.lower() == other.lower()


def _measured_entities(
    fields: Sequence[tuple[Field, object]], hostnames: set[str], where: Path
) -> list[Entity]:
    """A ``PropertyValue`` per field value: the row's name, meaning, unit and
    UCUM code. A value that is a local detail is left out, with a warning."""
    out = []
    for f, value in fields:
        if isinstance(value, (dict, list)):
            value = json.dumps(value, sort_keys=True, ensure_ascii=False)
        if isinstance(value, str) and _local(value, hostnames):
            log.warning(
                "%s: field %s left out: its value is a local detail", where, f.name
            )
            continue
        entity: Entity = {
            "@id": f"#field-{_q(f.name)}",
            "@type": "PropertyValue",
            "name": f.name,
            "value": value,
            "unitText": f.unit,
        }
        if f.meaning:
            entity["description"] = f.meaning
        if f.ucum:
            entity["unitCode"] = f.ucum
        out.append(entity)
    return out


def build_crate(
    run_dir: Path,
    rollup_path: Path,
    rollup: dict,
    base_url: str | None = None,
    listing: tuple[list[str], list[str]] | None = None,
    fields: Sequence[tuple[Field, object]] = (),
) -> dict:
    """The crate of *run_dir* as a JSON-LD dict, in its written order.
    *listing* is the run's ``(files, folders)``, walked when not given;
    *fields* are its card's fields with their values, as
    :meth:`Registry.values` gives them."""
    run_dir = Path(run_dir)
    rid = rollup_path.stem.removeprefix("q8020_metadata_")
    base = base_url if not base_url or base_url.endswith("/") else base_url + "/"
    base = base or ""
    files, folders = listing or _walk(run_dir)
    entities, top = _data_entities(files, folders, run_dir, base)
    rollup_id = base + quote(rollup_path.name)
    harvested = any(
        f.get("_source") == "harvest"
        for section in rollup
        for f in _fragments(rollup, section)
    )

    inputs = [
        base + quote(rel)
        for rel in files
        if any(fnmatch(PurePosixPath(rel).name, p) for p in INPUT_PATTERNS)
    ]
    outputs = [base + quote(rel) for rel in files if base + quote(rel) not in inputs]
    if harvested:
        outputs = [i for i in outputs if i != rollup_id]

    code, extra = _code_entities(_fragments(rollup, "code"))
    backend = _backend_entities(_fragments(rollup, "backend"))
    for entity in [code, *extra, *backend]:
        entities.setdefault(entity["@id"], entity)

    experiment = _fragments(rollup, "experiment")
    exp_name = _first(experiment, "name")
    case_name = _first(_fragments(rollup, "case"), "name")
    harvest_info = _first(experiment, "harvested")
    harvest_info = harvest_info if isinstance(harvest_info, dict) else {}
    user = _username(_first(experiment, "user"))
    exp_by_harvest = any(f.get("_source") == "harvest" for f in experiment)
    # An older harvest wrote its own user as experiment.user, with no
    # experiment.harvested record: that user is the harvest's, not the run's.
    old_harvest = exp_by_harvest and not harvest_info
    run_agent = _person(None if old_harvest else user)
    harvest_user = _username(harvest_info.get("user"))
    harvest_agent = _person(harvest_user or (user if old_harvest else None))

    about = f"metautil run {rid}"
    if case_name:
        about += f", case {case_name}"
    if backend:
        about += f", on backend {backend[0]['name']}"
    run_action: Entity = {
        "@id": f"#run-{_q(rid)}",
        "@type": "CreateAction",
        "name": f"Run {rid}" + (f" ({exp_name})" if exp_name else ""),
        "description": f"The solver run: {about}.",
        "instrument": _ref(code["@id"]),
        "object": _refs(inputs),
        "result": _refs(outputs),
    }
    stats = _fragments(rollup, "exec_stats")
    if not stats:
        log.warning(
            "%s: no exec_stats; the run's action has no times or status", run_dir
        )
    for key, prop in (("start_time", "startTime"), ("end_time", "endTime")):
        value = _first(stats, key)
        if value is not None:
            run_action[prop] = str(value)
    success = _first(stats, "success")
    if isinstance(success, bool):
        run_action["actionStatus"] = COMPLETED if success else FAILED
    actions = [run_action]
    if harvested:
        harvester: Entity = {
            "@id": HARVESTER_ID,
            "@type": SCRIPT_TYPE,
            "name": "q8020-harvest",
            "description": "metautil's harvester: rolls a run's outputs and "
            "fragments up into its rollup. Its version is not recorded.",
            "codeRepository": HARVESTER_URL,
            "url": HARVESTER_URL,
        }
        entities.setdefault(HARVESTER_ID, harvester)
        harvest: Entity = {
            "@id": f"#harvest-{_q(rid)}",
            "@type": "CreateAction",
            "name": f"Harvest of run {rid}",
            "description": "metautil's harvester read the run's raw outputs, "
            "after the run, and wrote its rollup.",
            "instrument": _ref(HARVESTER_ID),
            "object": _refs(outputs),
            "result": _refs([rollup_id]),
        }
        if harvest_info.get("timestamp"):
            harvest["endTime"] = str(harvest_info["timestamp"])
        actions.append(harvest)
    agents = [(run_action, run_agent)]
    if harvested:
        agents.append((actions[-1], harvest_agent))
    for action, agent in agents:
        if agent:
            entities.setdefault(agent["@id"], agent)
            action["agent"] = _ref(agent["@id"])
    for action in actions:
        entities[action["@id"]] = action

    root_dir = _repo_root(run_dir.resolve())
    license_id, publisher = _citation(root_dir)
    root: Entity = {
        "@id": "./",
        "@type": "Dataset",
        "name": f"q8020 run {rid}" + (f": {exp_name}" if exp_name else ""),
        "description": f"Process Run Crate of {about}, written by q8020-crate "
        f"from the run's rollup, {rollup_path.name}.",
        "datePublished": _date_published(rollup, rollup_path),
        "conformsTo": _refs([RO_CRATE, PROCESS_RUN_CRATE]),
        "hasPart": _refs(top + [a["instrument"]["@id"] for a in actions]),
        "mentions": _refs(
            sorted(a["@id"] for a in actions) + [e["@id"] for e in backend[:1]]
        ),
    }
    if license_id:
        lid = f"https://spdx.org/licenses/{_q(license_id)}"
        entities[lid] = {
            "@id": lid,
            "@type": "CreativeWork",
            "name": license_id,
            "identifier": license_id,
        }
        root["license"] = _ref(lid)
    else:
        log.warning("%s: no license in a CITATION.cff at the data repo root", run_dir)
        root["license"] = NO_LICENSE
    if publisher:
        entities.setdefault(publisher["@id"], publisher)
        root["publisher"] = _ref(publisher["@id"])
    measured = _measured_entities(fields, _hostnames(rollup), run_dir)
    if measured:
        root["variableMeasured"] = _refs([e["@id"] for e in measured])
        entities.update({e["@id"]: e for e in measured})
    for pid, label, version in (
        (RO_CRATE, "RO-Crate", "1.3"),
        (PROCESS_RUN_CRATE, "Process Run Crate", "0.6"),
    ):
        entities[pid] = {
            "@id": pid,
            "@type": ["CreativeWork", "Profile"],
            "name": label,
            "version": version,
        }
    descriptor = {
        "@id": CRATE_FILE,
        "@type": "CreativeWork",
        "conformsTo": _ref(RO_CRATE),
        "about": _ref("./"),
    }
    graph = [descriptor, root] + [entities[i] for i in sorted(entities)]
    return {"@context": CONTEXT, "@graph": [_compact(e) for e in graph]}


def _compact(entity: Entity) -> Entity:
    """Drop empty lists and write one-item lists as their item (RO-Crate 1.3)."""
    out: Entity = {}
    for key, value in entity.items():
        if isinstance(value, list) and key != "@type":
            if not value:
                continue
            if len(value) == 1:
                value = value[0]
        out[key] = value
    return out


def _dumps(crate: dict) -> str:
    """UTF-8 JSON with sorted keys, a 2-space indent and a final newline."""
    text = json.dumps(
        crate, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False
    )
    return text + "\n"


def zip_path(run_dir: Path, out_dir: Path) -> Path:
    """Where *run_dir*'s zipped crate goes: ``OUT_DIR/<run path>.crate.zip``,
    or ``OUT_DIR/<run folder name>.crate.zip`` for a run with no data repo."""
    run = Path(run_dir).resolve()
    rel = run.relative_to(_repo_root(run) or run)
    return Path(out_dir) / ((rel.as_posix() if rel.parts else run.name) + ZIP_SUFFIX)


def _copy_checked(src: Path, dst, sha256: str) -> None:
    """Copy *src* to the open binary *dst*, and refuse a copy whose digest is
    not the one the crate records (the file changed during the export)."""
    sha = hashlib.sha256()
    with open(src, "rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            sha.update(chunk)
            dst.write(chunk)
    if sha.hexdigest() != sha256:
        raise ValueError(f"{src}: changed while it was packed; export it again")


def _mkdirs(folder: Path, made: list[Path]) -> None:
    """Make *folder* and any missing parents, adding each to *made*."""
    for path in [*reversed(folder.parents), folder]:
        if not path.exists():
            path.mkdir()
            made.append(path)


def _undo(made: list[Path]) -> None:
    """Remove the files and folders an export made, newest first."""
    for path in reversed(made):
        if path.is_dir():
            path.rmdir()
        else:
            path.unlink(missing_ok=True)


def _pack_folder(
    run_dir: Path,
    folder: Path,
    files: list[str],
    digests: dict[str, str],
    made: list[Path],
) -> None:
    """Copy the run's *files* into the crate *folder*, adding what it makes
    to *made*."""
    for rel in files:
        dst = folder / rel
        _mkdirs(dst.parent, made)
        new = not dst.exists()
        with open(dst, "wb") as out:
            if new:
                made.append(dst)
            _copy_checked(run_dir / rel, out, digests[rel])


def _write_zip(
    run_dir: Path,
    target: Path,
    text: str,
    listing: tuple[list[str], list[str]],
    digests: dict[str, str],
    made: list[Path],
) -> None:
    """Write the attached crate as one ZIP: the metadata first, then the
    folders and files in path order, every entry with one fixed time."""
    files, folders = listing
    _mkdirs(target.parent, made)
    partial = target.with_name(target.name + ".partial")

    def entry(name: str, mode: int) -> zipfile.ZipInfo:
        info = zipfile.ZipInfo(name, ZIP_DATE)
        info.external_attr = mode << 16
        info.compress_type = zipfile.ZIP_DEFLATED
        return info

    made.append(partial)
    try:
        with zipfile.ZipFile(partial, "w") as zf:
            zf.writestr(entry(CRATE_FILE, 0o100644), text.encode("utf-8"))
            for rel in sorted([f + "/" for f in folders] + files):
                if rel.endswith("/"):
                    zf.writestr(entry(rel, 0o40755), b"")
                    continue
                big = (run_dir / rel).stat().st_size >= ZIP64_FROM
                with zf.open(entry(rel, 0o100644), "w", force_zip64=big) as out:
                    _copy_checked(run_dir / rel, out, digests[rel])
    except (OSError, ValueError):
        raise
    except Exception as exc:  # zipfile's own errors: the run's failure
        raise ValueError(f"{run_dir}: could not write {target}: {exc}") from exc
    os.replace(partial, target)
    made.remove(partial)


def export(
    run_dir: Path,
    out_dir: Path,
    base_url: str | None = None,
    force: bool = False,
    with_data: bool = False,
    as_zip: bool = False,
    registry: Registry | Path | None = None,
) -> Path:
    """Write *run_dir*'s ``ro-crate-metadata.json`` under *out_dir*; return it.

    With *with_data*, the run's listed files are copied in beside it (R11);
    with *as_zip* too, the whole crate is written as one ZIP, whose path is
    returned (R14). With a *registry*, the root's ``variableMeasured`` holds
    the run's values of its card's fields. Raises ValueError, with the
    reason, when the run cannot be exported: no rollup or an unreadable one,
    an existing crate without *force*, a target inside the data, a crate
    that would hold a local detail, when packing, a listed file missing or a
    Git LFS pointer (R13), a ZIP that could not be written, or an error in
    the run's card. Nothing is then left for the run but files *force*
    overwrote.
    """
    run_dir = Path(run_dir)
    if as_zip and not with_data:
        raise ValueError("a ZIP holds the run's data: pass with_data too")
    if with_data and base_url:
        raise ValueError("a crate with its data names its files by path: no base_url")
    if not run_dir.is_dir():
        raise ValueError(f"{run_dir}: not a directory")
    rollup_path = _find_rollup(run_dir)
    rollup = _load_rollup(rollup_path)
    target = zip_path(run_dir, out_dir) if as_zip else crate_path(run_dir, out_dir)
    data_root = _repo_root(run_dir.resolve()) or run_dir.resolve()
    if target.resolve().is_relative_to(data_root):
        raise ValueError(
            f"{run_dir}: {target} is inside the data; pick an --out beside it"
        )
    if target.exists() and not force:
        raise ValueError(
            f"{target} exists (the crate of {run_dir}); pass --force to overwrite"
        )
    if registry is not None and not isinstance(registry, Registry):
        registry = Registry(registry)
    fields = registry.values(run_dir) if registry is not None else []
    made: list[Path] = []
    try:
        listing = _walk(run_dir)
        _check_files(run_dir, listing[0], with_data)
        crate = build_crate(run_dir, rollup_path, rollup, base_url, listing, fields)
        _check_shareable(crate, _hostnames(rollup), run_dir)
        text = _dumps(crate)
        if as_zip or with_data:
            graph = {e["@id"]: e for e in crate["@graph"]}
            digests = {rel: graph[quote(rel)]["sha256"] for rel in listing[0]}
        if as_zip:
            _write_zip(run_dir, target, text, listing, digests, made)
            return target
        _mkdirs(target.parent, made)
        if with_data:
            _pack_folder(run_dir, target.parent, listing[0], digests, made)
        target.write_text(text, encoding="utf-8")
    except (OSError, ValueError) as exc:
        _undo(made)
        if isinstance(exc, ValueError):
            raise
        raise ValueError(f"{run_dir}: {exc}") from exc
    return target


def find_runs(root: Path) -> list[Path]:
    """Run directories below *root*, by their rollups; metapatches excluded."""
    root = Path(root)
    runs = {
        p.parent
        for p in root.rglob(ROLLUP_GLOB)
        if "metapatches" not in p.relative_to(root).parts
    }
    return sorted(runs)


def export_tree(
    root: Path,
    out_dir: Path,
    base_url: str | None = None,
    force: bool = False,
    with_data: bool = False,
    as_zip: bool = False,
    registry: Registry | Path | None = None,
) -> tuple[list[Path], list[tuple[Path, str]]]:
    """Export every run below *root*, going on past failures.

    A *base_url* names *root*; each run's files are joined to it below the
    run's path relative to *root*. *with_data*, *as_zip* and *registry* are
    as for :func:`export`. Returns the written crates and the
    ``(run, reason)`` failures.
    """
    root = Path(root)
    if registry is not None and not isinstance(registry, Registry):
        registry = Registry(registry)
    written: list[Path] = []
    failed: list[tuple[Path, str]] = []
    for run in find_runs(root):
        run_url = None
        if base_url:
            rel = run.relative_to(root).as_posix()
            run_url = base_url.rstrip("/") + "/"
            run_url += quote(rel) + "/" if rel != "." else ""
        try:
            written.append(
                export(run, out_dir, run_url, force, with_data, as_zip, registry)
            )
        except ValueError as exc:
            failed.append((run, str(exc)))
    return written, failed


class _Formatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return f"q8020-crate: {record.levelname.lower()}: {record.getMessage()}"


def main(argv: list[str] | None = None) -> int:
    """``q8020-crate``: 0 when every run was exported, 1 when any failed."""
    parser = argparse.ArgumentParser(
        prog="q8020-crate",
        description=(
            "Write a run's metautil rollup as an RO-Crate (Process Run Crate "
            "0.6), ro-crate-metadata.json, in a mirror tree under --out. The "
            "run directory is only read."
        ),
    )
    parser.add_argument("run_dirs", nargs="+", type=Path, metavar="RUN_DIR")
    parser.add_argument("--out", required=True, type=Path, help="where the crates go")
    parser.add_argument(
        "--base-url",
        help="make each file's @id this URL joined with its path in the run "
        "(with --tree, the URL of each RUN_DIR)",
    )
    parser.add_argument(
        "--tree",
        action="store_true",
        help="export every run below each RUN_DIR, found by its rollup",
    )
    parser.add_argument(
        "--with-data",
        action="store_true",
        help="copy every listed file in beside the metadata, an attached crate "
        "(the files as they are, with any hostname or path they record); "
        "refuses missing files and Git LFS pointers",
    )
    parser.add_argument(
        "--zip",
        action="store_true",
        help="with --with-data, write the crate as OUT_DIR/<run path>.crate.zip "
        "in place of the folder",
    )
    parser.add_argument(
        "--force", action="store_true", help="overwrite an existing crate"
    )
    parser.add_argument(
        "--registry",
        type=Path,
        metavar="DIR",
        help="a result registry checkout: add the run's value of each field "
        "its card gives one for, named, described and in the unit as the "
        "card's row states them (needs the [registry] extra)",
    )
    args = parser.parse_args(argv)
    if args.zip and not args.with_data:
        parser.error("--zip needs --with-data")
    if args.with_data and args.base_url:
        parser.error("--with-data names files by their paths; drop --base-url")
    registry = None
    if args.registry is not None:
        try:
            registry = Registry(args.registry)
        except ValueError as exc:
            parser.error(str(exc))
    pack = (args.with_data, args.zip, registry)

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_Formatter())
    log.addHandler(handler)
    log.propagate = False

    written: list[Path] = []
    failed: list[tuple[Path, str]] = []
    for run_dir in args.run_dirs:
        if args.tree:
            if not run_dir.is_dir():
                failed.append((run_dir, f"{run_dir}: not a directory"))
                continue
            w, f = export_tree(run_dir, args.out, args.base_url, args.force, *pack)
            if not w and not f:
                log.warning("%s: no runs found below it", run_dir)
            written += w
            failed += f
            continue
        try:
            written.append(export(run_dir, args.out, args.base_url, args.force, *pack))
        except ValueError as exc:
            failed.append((run_dir, str(exc)))
    for path in written:
        print(path)
    for _, reason in failed:
        print(f"q8020-crate: error: {reason}", file=sys.stderr)
    print(f"exported {len(written)} run(s), {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
