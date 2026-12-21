"""Metadata fragment system for quantum CFD experiments.

Provides:
    ID generation: generate_experiment_id, generate_workflow_id
    User/env capture: make_user_meta, make_library_meta
    Dict builders: make_experiment_meta, make_case_meta, make_code_meta,
                   make_axequalsb_case
    Fragment I/O: write_fragment, write_experiment, ..., read_fragments
    Constants: VALID_SECTIONS, SINGLETON_SECTIONS, MULTI_SECTIONS
    Contracts: BackendMeta (neutral backend-metadata shape)

Usage:
    from q8020_cfd_metautil.meta_fragment import (
        make_experiment_meta, write_experiment
    )
    data = make_experiment_meta(name="my_run")
    write_experiment(outdir, data)
"""

from __future__ import annotations

import getpass
import importlib.metadata
import json
import platform
import re
import socket
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypedDict

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

VALID_SECTIONS = frozenset(
    [
        "experiment",
        "case",
        "code",
        "backend",
        "artifacts",
        "exec_stats",
        "results",
        "analysis",
    ]
)

SINGLETON_SECTIONS = frozenset(["experiment", "case", "code", "backend"])
MULTI_SECTIONS = frozenset(["artifacts", "exec_stats", "results", "analysis"])

# Pattern: q8020_{section}_{index}.json or q8020_{section}_{exp_id}_{index}.json
# Also: q8020_sweep_{section}_{index}.json or
#       q8020_sweep_{section}_{exp_id}_{index}.json
FRAGMENT_PATTERN = re.compile(r"^q8020_([a-z_]+)_(?:([a-f0-9]{8})_)?(\d+)\.json$")
SWEEP_FRAGMENT_PATTERN = re.compile(
    r"^q8020_sweep_([a-z_]+)_(?:([a-f0-9]{8})_)?(\d+)\.json$"
)


# ---------------------------------------------------------------------------
# Backend metadata contract
# ---------------------------------------------------------------------------


class BackendMeta(TypedDict, total=False):
    """
    Neutral, vendor-agnostic shape of the "backend" metadata section.

    This is the contract that vendor-specific code fills in and that
    ``write_backend`` consumes. metautil is a pure core: it does not know
    how to build this dict from any concrete backend object -- it only
    reads and writes it. The actual extraction lives in vendor packages
    (e.g. ``q8020_backend_utils.ibm.backend_meta.make_backend_meta``),
    which produce a dict conforming to this shape.

    Required fields: ``name``, ``vendor``, ``type``, ``noise``. All other
    fields are optional (``total=False``); vendors include whatever their
    hardware/simulator exposes.
    """

    name: str  # backend name
    vendor: str  # e.g. "ibm" -- the vendor that produced this backend
    type: str  # "simulator" | "hardware"
    noise: bool  # whether a noise model is active
    num_qubits: int
    coupling_map: list[list[int]] | None  # list of 2-element [a, b] edges
    basis_gates: list[str]
    t1: dict[int, float] | None  # per-qubit, MICROSECONDS
    t2: dict[int, float] | None  # per-qubit, microseconds
    readout_error: dict | None  # per-qubit; shape varies by vendor
    gate_error: dict | None  # {gate_name: {"q0,q1": error_rate}}
    dt: float | None  # sample time (seconds)
    captured_at: str  # ISO-8601 UTC timestamp


# ---------------------------------------------------------------------------
# ID generators
# ---------------------------------------------------------------------------


def _generate_id() -> str:
    """Generate a unique ID (8 hex chars = 32 bits)."""
    return uuid.uuid4().hex[:8]


def generate_experiment_id() -> str:
    """Generate a unique experiment ID (bare 8-char hex)."""
    return _generate_id()


def generate_workflow_id(experiment_id: str | None = None) -> str:
    """
    Generate a workflow ID with _ prefix.

    For sweeps: generates a new workflow ID.
    For single runs: uses the experiment_id so _<exp_id>/<exp_id> structure.

    Args:
        experiment_id: If provided, workflow_id = _<experiment_id>
    """
    if experiment_id:
        return f"_{experiment_id}"
    return f"_{_generate_id()}"


# ---------------------------------------------------------------------------
# Environment capture
# ---------------------------------------------------------------------------


def make_user_meta() -> dict[str, str]:
    """Capture username and hostname."""
    try:
        username = getpass.getuser()
    except (OSError, KeyError, ImportError):
        username = "unknown"

    try:
        hostname = socket.gethostname()
    except OSError:
        hostname = "unknown"

    return {"username": username, "hostname": hostname}


def make_library_meta() -> dict[str, str]:
    """Capture versions of all installed packages plus Python version."""
    versions = {}
    for dist in importlib.metadata.distributions():
        versions[dist.name] = dist.version
    versions["python"] = platform.python_version()
    return dict(sorted(versions.items()))


# ---------------------------------------------------------------------------
# Dict builders
# ---------------------------------------------------------------------------


def make_experiment_meta(
    name: str,
    experiment_id: str | None = None,
    workflow_id: str | None = None,
    timestamp: str | None = None,
    user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Build full experiment metadata dict.

    Args:
        name: User-provided display name for the experiment
        experiment_id: Optional experiment ID; auto-generated if None
        workflow_id: Optional workflow ID; auto-generated if None
        timestamp: The run's time; now, in UTC with a Z suffix, if None.
            A harvester building the fragment after the run passes the run's.
        user: The run's ``{"username", "hostname"}``; this process's if None

    Returns:
        Full experiment dict ready for write_experiment
    """
    exp_id = experiment_id or generate_experiment_id()
    wf_id = workflow_id or exp_id  # When standalone, wf_id = exp_id
    if timestamp is None:
        timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    return {
        "name": name,
        "experiment_id": exp_id,
        "workflow_id": wf_id,
        "timestamp": timestamp,
        "user": user if user is not None else make_user_meta(),
    }


def make_case_meta(name: str, **extras: Any) -> dict[str, Any]:
    """
    Build case dict describing the problem being solved.

    Args:
        name: Case type name (e.g., "ax_equals_b", "vqe_molecule")
        **extras: Case-specific fields (from make_axequalsb_case, etc.)

    Returns:
        Case dict ready for write_case
    """
    return {**extras, "name": name}


def make_axequalsb_case(
    name: str,
    matrix: list,
    rhs: list,
    dimension: int,
    condition_number: float,
    **extras: Any,
) -> dict[str, Any]:
    """
    Build case dict for Ax=b linear system problems.

    Args:
        name: Case name identifier
        matrix: The matrix A as nested list
        rhs: The right-hand side vector b as list
        dimension: Problem dimension
        condition_number: Condition number of the matrix
        **extras: Additional fields (eigenvalues, scale_factor, etc.)

    Returns:
        Case dict ready for write_case
    """
    case = {
        "name": name,
        "matrix": matrix,
        "rhs": rhs,
        "dimension": dimension,
        "condition_number": condition_number,
    }
    case.update(extras)
    return case


def make_code_meta(
    algorithm: str,
    entry_point: str,
    run_args: dict[str, Any] | None = None,
    **extras: Any,
) -> dict[str, Any]:
    """
    Build code dict describing the implementation.

    Args:
        algorithm: Algorithm token name (e.g., "hhl", "vqls", "cks")
        entry_point: Entry point script (e.g., "ax_equals_b_hhl.py")
        run_args: Algorithm-specific configuration. Use vars(args) to convert
                  argparse Namespace to dict, or pass a dict directly.
        **extras: Additional code-specific fields

    Returns:
        Code dict ready for write_code
    """
    code: dict[str, Any] = {
        "algorithm": algorithm,
        "entry_point": entry_point,
    }
    if run_args is not None:
        code["run_args"] = run_args
    code.update(extras)
    return code


# ---------------------------------------------------------------------------
# Fragment I/O
# ---------------------------------------------------------------------------


def write_fragment(
    outdir: Path,
    section: str,
    data: dict[str, Any],
    index: int = 0,
    prefix: str = "q8020",
    experiment_id: str | None = None,
) -> Path:
    """
    Write a metadata section fragment to a JSON file.

    Args:
        outdir: Directory to write the fragment file
        section: Section name (one of the 8 valid section names)
        data: Dict data to write
        index: Zero-based index for multiple fragments (default 0)
        prefix: File prefix (default "q8020", sweeper uses "q8020_sweep")
        experiment_id: Optional experiment ID to include in filename

    Returns:
        Path to the written file

    Raises:
        ValueError: If section name is not valid
    """
    if section not in VALID_SECTIONS:
        raise ValueError(
            f"Unknown section '{section}'. Valid sections: {sorted(VALID_SECTIONS)}"
        )

    if "_source" not in data:
        data["_source"] = "solver"

    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    if experiment_id:
        filename = f"{prefix}_{section}_{experiment_id}_{index}.json"
    else:
        filename = f"{prefix}_{section}_{index}.json"
    filepath = outdir / filename

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    return filepath


def write_experiment(
    outdir: Path,
    data: dict[str, Any],
    index: int = 0,
    prefix: str = "q8020",
    experiment_id: str | None = None,
) -> Path:
    """Write experiment section fragment."""
    return write_fragment(outdir, "experiment", data, index, prefix, experiment_id)


def write_case(
    outdir: Path,
    data: dict[str, Any],
    index: int = 0,
    prefix: str = "q8020",
    experiment_id: str | None = None,
) -> Path:
    """Write case section fragment."""
    return write_fragment(outdir, "case", data, index, prefix, experiment_id)


def write_code(
    outdir: Path,
    data: dict[str, Any],
    index: int = 0,
    prefix: str = "q8020",
    experiment_id: str | None = None,
) -> Path:
    """Write code section fragment."""
    return write_fragment(outdir, "code", data, index, prefix, experiment_id)


def write_backend(
    outdir: Path,
    data: dict[str, Any],
    index: int = 0,
    prefix: str = "q8020",
    experiment_id: str | None = None,
) -> Path:
    """Write backend section fragment."""
    return write_fragment(outdir, "backend", data, index, prefix, experiment_id)


def write_artifacts(
    outdir: Path,
    data: dict[str, Any],
    index: int = 0,
    prefix: str = "q8020",
    experiment_id: str | None = None,
) -> Path:
    """Write artifacts section fragment."""
    return write_fragment(outdir, "artifacts", data, index, prefix, experiment_id)


def write_exec_stats(
    outdir: Path,
    data: dict[str, Any],
    index: int = 0,
    prefix: str = "q8020",
    experiment_id: str | None = None,
) -> Path:
    """Write exec_stats section fragment."""
    return write_fragment(outdir, "exec_stats", data, index, prefix, experiment_id)


def write_results(
    outdir: Path,
    data: dict[str, Any],
    index: int = 0,
    prefix: str = "q8020",
    experiment_id: str | None = None,
) -> Path:
    """Write results section fragment."""
    return write_fragment(outdir, "results", data, index, prefix, experiment_id)


def write_analysis(
    outdir: Path,
    data: dict[str, Any],
    index: int = 0,
    prefix: str = "q8020",
    experiment_id: str | None = None,
) -> Path:
    """Write analysis section fragment."""
    return write_fragment(outdir, "analysis", data, index, prefix, experiment_id)


def read_fragments(outdir: Path) -> dict[str, list[tuple[int, dict[str, Any]]]]:
    """
    Read all fragment files from a directory.

    Args:
        outdir: Directory containing fragment files

    Returns:
        Dict keyed by section name, value is list of (index, data) tuples
        sorted by index. Only includes valid section names.
    """
    outdir = Path(outdir)
    if not outdir.exists():
        return {}

    fragments: dict[str, list[tuple[int, dict[str, Any]]]] = {
        section: [] for section in VALID_SECTIONS
    }

    for filepath in outdir.iterdir():
        if not filepath.is_file():
            continue

        # Skip metadata.json (assembled output)
        if filepath.name == "metadata.json" or filepath.name == "q8020_metadata.json":
            continue

        # Try sweep pattern first (more specific), then general pattern
        match = SWEEP_FRAGMENT_PATTERN.match(filepath.name)
        if not match:
            match = FRAGMENT_PATTERN.match(filepath.name)
        if not match:
            continue

        section = match.group(1)
        # Group 2 is optional exp_id, group 3 is index
        index = int(match.group(3))

        if section not in VALID_SECTIONS:
            continue

        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            fragments[section].append((index, data))
        except (json.JSONDecodeError, OSError):
            # Skip malformed or unreadable files
            continue

    # Sort each section's fragments by index
    for section in fragments:
        fragments[section].sort(key=lambda x: x[0])

    return fragments
