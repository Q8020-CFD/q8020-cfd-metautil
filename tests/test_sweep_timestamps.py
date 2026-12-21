"""Sweeper timestamps are UTC with a Z suffix (R3.S1), and a code dir whose
provenance cannot be read never stops a sweep (R2.S3).

Each sweep runs a trivial local script as its solver, never a QCFD solver.
"""

import json
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

from q8020_cfd_metautil import code_provenance, sweep
from q8020_cfd_metautil.sweep import run_sweep

SOLVER = (
    "import sys\n"
    'rc = int(sys.argv[sys.argv.index("-rc") + 1]) if "-rc" in sys.argv else 0\n'
    "sys.exit(rc)\n"
)


@pytest.fixture(autouse=True)
def _worker_imports_this_code(monkeypatch):
    """Parallel workers are subprocesses: make them import this package."""
    src = str(Path(sweep.__file__).resolve().parents[1])
    monkeypatch.setenv("PYTHONPATH", src)


@pytest.fixture
def new_york(monkeypatch):
    """Run under a non-UTC local zone, restored afterwards."""
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _sweep(tmp_path: Path, mode: str, group: str) -> dict:
    """Write a solver outside any git checkout and run a sweep over it."""
    code = tmp_path / "code"
    code.mkdir(exist_ok=True)
    solver = code / "solver.py"
    solver.write_text(SOLVER, encoding="utf-8")
    toml = tmp_path / "sweep.toml"
    toml.write_text(
        f"""
[global]
_output_dir = "{tmp_path}/out"
_run_mode = "{mode}"
_script = "{sys.executable} {solver}"

{group}
""",
        encoding="utf-8",
    )
    return run_sweep(str(toml), None, dry_run=False)


def _case_json(case: dict, pattern: str) -> dict:
    (path,) = Path(case["output_dir"]).glob(pattern)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _exec_stats(case: dict) -> dict:
    data = _case_json(case, "q8020_sweep_exec_stats_*.json")
    return data.get("exec_stats", data)


def _parse_z(stamp: str) -> datetime:
    assert stamp.endswith("Z"), stamp
    return datetime.fromisoformat(stamp[:-1] + "+00:00")


@pytest.mark.parametrize("mode", ["sequential", "parallel"])
def test_params_timestamp_is_utc_z_near_start_time(tmp_path, new_york, mode):
    results = _sweep(tmp_path, mode, "[one]\n")
    (case,) = results["cases"].values()
    params = _case_json(case, "q8020_params_*.json")
    start = _exec_stats(case)["start_time"]
    gap = abs((_parse_z(params["timestamp"]) - _parse_z(start)).total_seconds())
    assert gap <= 5


@pytest.mark.parametrize("mode", ["sequential", "parallel"])
def test_unreadable_code_dir_keeps_sweep_going(tmp_path, monkeypatch, mode):
    # More source files than the capture will read: not hashed, an error.
    monkeypatch.setattr(code_provenance, "MAX_FILES", 1)
    (tmp_path / "code").mkdir()
    (tmp_path / "code" / "data.txt").write_text("x\n", encoding="utf-8")
    results = _sweep(tmp_path, mode, '[g]\n"-rc" = [0, 3]\n')

    cases = sorted(results["cases"].values(), key=lambda c: c["case_id"])
    assert [c["case_id"] for c in cases] == ["g_0", "g_1"]
    assert [_exec_stats(c)["exit_code"] for c in cases] == [0, 3]

    record_file = Path(results["run_dir"]) / code_provenance.PROVENANCE_FILE
    with open(record_file, encoding="utf-8") as f:
        record = json.load(f)
    assert record.get("git") is None
    assert record["error"]
    for case in cases:
        summary = _case_json(case, "q8020_sweep_code_*.json")
        summary = summary.get("code", summary)["code_provenance"]
        assert summary.get("commit") is None
        assert summary["error"] == record["error"]
