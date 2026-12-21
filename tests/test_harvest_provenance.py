"""Tests for harvest provenance: run vs harvest host and time, code dir capture,
vendor timestamps passed through, and backend section warnings."""

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from q8020_cfd_metautil import harvest
from q8020_cfd_metautil.meta_fragment import (
    make_experiment_meta,
    write_backend,
    write_case,
    write_code,
    write_experiment,
)

HARVESTER = """
from q8020_cfd_metautil.meta_fragment import write_case


def generate_metadata(outdir, experiment_id=None, write_dir=None):
    write_case(write_dir or outdir, {"name": "nozzle"}, experiment_id=experiment_id)
"""


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def case_dir(tmp_path: Path) -> Path:
    d = tmp_path / "runs" / "case_a"
    d.mkdir(parents=True)
    (d / "solution.csv").write_text("x,u\n0,1\n")
    return d


@pytest.fixture
def harvester_file(tmp_path: Path) -> Path:
    p = tmp_path / "toy_harvester.py"
    p.write_text(HARVESTER)
    return p


@pytest.fixture
def clean_repo(tmp_path: Path) -> Path:
    r = tmp_path / "solver"
    r.mkdir()
    _git(r, "init", "-q")
    _git(r, "config", "user.email", "t@example.com")
    _git(r, "config", "user.name", "t")
    (r / "solver.py").write_text("print('v1')\n")
    _git(r, "add", ".")
    _git(r, "commit", "-qm", "init")
    return r


def _run_main(monkeypatch, *argv: str) -> None:
    monkeypatch.setattr(sys, "argv", ["q8020-harvest", *argv])
    harvest.main()


def _rollup(dest: Path, case_name: str = "case_a") -> dict:
    files = list((dest / case_name).glob("q8020_metadata_*.json"))
    assert len(files) == 1, files
    return json.loads(files[0].read_text())


def _harvest_code_entry(meta: dict) -> dict:
    entries = [c for c in meta["code"] if c.get("_source") == "harvest"]
    assert len(entries) == 1, meta["code"]
    return entries[0]["code_provenance"]


# -- R1: run host and time kept apart from the harvest's ---------------------


def test_harvested_block_and_null_run_fields(
    monkeypatch, capsys, case_dir, harvester_file, tmp_path
):
    dest = tmp_path / "out"
    _run_main(
        monkeypatch,
        "--source",
        str(case_dir),
        "--harvester",
        str(harvester_file),
        "--dest",
        str(dest),
    )
    exp = _rollup(dest)["experiment"][0]
    assert exp.get("timestamp") is None
    assert exp.get("user") is None
    harvested = exp["harvested"]
    assert harvested["user"]["hostname"]
    assert harvested["user"]["username"]
    stamp = harvested["timestamp"]
    assert stamp.endswith("Z")
    when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    assert abs((datetime.now(timezone.utc) - when).total_seconds()) < 60
    err = capsys.readouterr().err
    assert "run host" in err and "run time" in err and "unknown" in err


def test_run_options_recorded(monkeypatch, case_dir, harvester_file, tmp_path):
    dest = tmp_path / "out"
    _run_main(
        monkeypatch,
        "--source",
        str(case_dir),
        "--harvester",
        str(harvester_file),
        "--dest",
        str(dest),
        "--run-host",
        "frontier",
        "--run-user",
        "someone",
        "--run-time",
        "2025-11-11",
    )
    exp = _rollup(dest)["experiment"][0]
    assert exp["user"] == {"username": "someone", "hostname": "frontier"}
    assert exp["timestamp"] == "2025-11-11"
    assert exp["harvested"]["user"]["hostname"] != "frontier"


def test_bad_run_time_exits_before_writing(
    monkeypatch, capsys, case_dir, harvester_file, tmp_path
):
    dest = tmp_path / "out"
    before = sorted(p.name for p in case_dir.iterdir())
    with pytest.raises(SystemExit) as exc:
        _run_main(
            monkeypatch,
            "--source",
            str(case_dir),
            "--harvester",
            str(harvester_file),
            "--dest",
            str(dest),
            "--run-time",
            "11/11/2025",
        )
    assert exc.value.code != 0
    assert "--run-time" in capsys.readouterr().err
    assert not dest.exists()
    assert sorted(p.name for p in case_dir.iterdir()) == before


@pytest.mark.parametrize(
    ("given", "stored"),
    [
        ("2025-11-11", "2025-11-11"),
        ("2025-11-11T14:00:00Z", "2025-11-11T14:00:00Z"),
        ("2025-11-11T09:00:00-05:00", "2025-11-11T14:00:00Z"),
        ("2025-11-11T14:00:00", "2025-11-11T14:00:00Z"),
    ],
)
def test_run_time_parsing(given, stored):
    assert harvest.parse_run_time(given) == stored


# -- R2: solver code captured at harvest time --------------------------------


def test_code_dir_clean_checkout(
    monkeypatch, case_dir, harvester_file, tmp_path, clean_repo
):
    repo = clean_repo
    dest = tmp_path / "out"
    _run_main(
        monkeypatch,
        "--source",
        str(case_dir),
        "--harvester",
        str(harvester_file),
        "--dest",
        str(dest),
        "--code-dir",
        str(repo),
    )
    prov = _harvest_code_entry(_rollup(dest))
    assert prov["commit"] == _git(repo, "rev-parse", "HEAD")
    assert len(prov["commit"]) == 40
    assert prov["dirty"] is False
    assert prov["captured_at_harvest"] is True
    assert prov["captured_at"].endswith("Z")


@pytest.mark.parametrize("kind", ["missing", "not_a_checkout"])
def test_code_dir_unreadable_never_stops_harvest(
    monkeypatch, case_dir, harvester_file, tmp_path, kind
):
    code_dir = tmp_path / "nowhere"
    if kind == "not_a_checkout":
        code_dir.mkdir()
        (code_dir / "solver.py").write_text("print('v1')\n")
    dest = tmp_path / "out"
    _run_main(
        monkeypatch,
        "--source",
        str(case_dir),
        "--harvester",
        str(harvester_file),
        "--dest",
        str(dest),
        "--code-dir",
        str(code_dir),
    )
    prov = _harvest_code_entry(_rollup(dest))
    assert prov["commit"] is None
    assert prov["error"]
    assert prov["captured_at_harvest"] is True


def test_code_dir_without_harvester(tmp_path, clean_repo):
    case = tmp_path / "runs" / "case_a"
    case.mkdir(parents=True)
    write_case(case, {"name": "nozzle"})
    dest = tmp_path / "out"
    fragment = harvest.capture_harvest_code_provenance(clean_repo, dest)
    harvest._harvest_one(case, dest_dir=dest / "case_a", code_fragment=fragment)
    prov = _harvest_code_entry(_rollup(dest))
    assert prov["commit"] == _git(clean_repo, "rev-parse", "HEAD")


def test_code_fragment_does_not_clobber_harvester_code(tmp_path, clean_repo):
    case = tmp_path / "case"
    case.mkdir()
    write_code(case, {"algorithm": "hhl", "entry_point": "x.py"})
    data = harvest.capture_harvest_code_provenance(clean_repo, tmp_path / "rec")
    harvest.write_harvest_code_fragment(case, data)
    meta, _, _ = harvest.harvest_metadata(case)
    assert [c.get("algorithm") for c in meta["code"]] == ["hhl", None]


# -- R3: vendor timestamps pass through --------------------------------------


def test_vendor_offset_passes_through(tmp_path):
    case = tmp_path / "case"
    case.mkdir()
    stamp = "2026-11-15 14:46:39-05:00"
    write_backend(
        case,
        {
            "name": "ibm_x",
            "type": "hardware",
            "noise": True,
            "calibration_last_update": stamp,
        },
    )
    meta, _, _ = harvest.harvest_metadata(case)
    assert meta["backend"][0]["calibration_last_update"] == stamp


# -- R4: backend section warnings --------------------------------------------


def _base_case(tmp_path: Path) -> Path:
    case = tmp_path / "case_b"
    case.mkdir()
    write_experiment(case, {"name": "e"})
    write_case(case, {"name": "c"})
    write_code(case, {"algorithm": "hhl", "entry_point": "x.py"})
    return case


def test_no_backend_warns_and_still_rolls_up(capsys, tmp_path):
    case = _base_case(tmp_path)
    meta, warnings, _ = harvest.harvest_metadata(case)
    backend_warnings = [w for w in warnings if "backend" in w]
    assert len(backend_warnings) == 1
    assert str(case) in backend_warnings[0]
    assert meta["backend"] == []
    out = harvest._harvest_one(case, dest_dir=tmp_path / "out")
    assert out.is_file()
    err = capsys.readouterr().err
    assert "backend" in err and str(case) in err


def test_backend_missing_noise_warns(tmp_path):
    case = _base_case(tmp_path)
    write_backend(case, {"name": "aer", "type": "simulator"})
    _, warnings, _ = harvest.harvest_metadata(case)
    backend_warnings = [w for w in warnings if "backend" in w]
    assert len(backend_warnings) == 1
    assert str(case) in backend_warnings[0]
    assert "noise" in backend_warnings[0]
    assert "name" not in backend_warnings[0].split("missing", 1)[1]


def test_complete_backend_no_warning(tmp_path):
    case = _base_case(tmp_path)
    write_backend(case, {"name": "aer", "type": "simulator", "noise": False})
    _, warnings, _ = harvest.harvest_metadata(case)
    assert not [w for w in warnings if "backend" in w]


# -- make_experiment_meta takes the run's timestamp and user -----------------


def test_make_experiment_meta_run_fields():
    user = {"username": "someone", "hostname": "frontier"}
    meta = make_experiment_meta("e", timestamp="2025-11-11", user=user)
    assert meta["timestamp"] == "2025-11-11"
    assert meta["user"] == user
    default = make_experiment_meta("e")
    assert default["timestamp"].endswith("Z")
    assert default["user"]["hostname"]
