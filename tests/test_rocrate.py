"""Tests for q8020-crate: a run's metautil rollup written as a Process Run
Crate, checked against the experiments repo's sample runs and small
synthetic runs.  The experiments checkout comes from Q8020_EXPERIMENTS."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from q8020_cfd_metautil.rocrate import CRATE_FILE, export, export_tree, main

FVM = "results/fvm_euler_1d_solver/2026-11-07-hhl-nelem5-optlevel/nov2025/shots0/opt3"
HW = "results/burgers-ch-lbm/ch_hw1_qs_ladder/2026-08-24/_c0ccc727/1413af3e"
HARVESTED = "results/fvm_euler_1d_solver/2025-11-11/exact_09899a29"
TREE = "results/fvm_euler_1d_solver/2026-11-07-hhl-nelem5-optlevel"
HW_URL = "https://github.com/Q8020-CFD/q8020-cfd-experiments/blob/75b5bf748/" + HW + "/"
CLI = Path(sys.executable).parent / "q8020-crate"
LOCAL_PATH = re.compile(r"(/Users/|/home/|[A-Za-z]:\\)")


@pytest.fixture(scope="module")
def experiments() -> Path:
    root = os.environ.get("Q8020_EXPERIMENTS")
    if not root:
        pytest.fail("Q8020_EXPERIMENTS is not set: point it at the experiments repo")
    return Path(root)


@pytest.fixture(autouse=True)
def data_untouched(request: pytest.FixtureRequest):
    yield
    root = os.environ.get("Q8020_EXPERIMENTS")
    if root:
        status = subprocess.run(
            ["git", "-C", root, "status", "--porcelain"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        assert status == ""


def _cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(CLI), *map(str, args)], capture_output=True, text=True, check=False
    )


def _crate(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _graph(crate: dict) -> dict:
    return {e["@id"]: e for e in crate["@graph"]}


def _types(entity: dict) -> list:
    t = entity.get("@type", [])
    return t if isinstance(t, list) else [t]


def _ids(value) -> list:
    if value is None:
        return []
    values = value if isinstance(value, list) else [value]
    return [v["@id"] for v in values]


def _actions(crate: dict) -> dict:
    return {e["@id"]: e for e in crate["@graph"] if "CreateAction" in _types(e)}


def _run_action(crate: dict) -> dict:
    (action,) = [a for i, a in _actions(crate).items() if i.startswith("#run-")]
    return action


def _rollup(run: Path) -> dict:
    (path,) = run.glob("q8020_metadata_*.json")
    return json.loads(path.read_text(encoding="utf-8"))


def _issues(crate_path: Path, payload: bool = False) -> list[str]:
    """REQUIRED-level issues of RO-Crate and Process Run Crate 0.6. A crate
    beside its data has no payload, so only its metadata is checked, unless
    it was written with its data (*payload*)."""
    # Imported here: the validator is a dev-only tool, slow to import, and
    # only the validity tests need it. It fetches the RO-Crate contexts over
    # HTTPS, so trust the OS store where a proxy re-signs TLS.
    try:
        import truststore

        truststore.inject_into_ssl()
    except ImportError:
        pass
    from rocrate_validator import services
    from rocrate_validator.models import Severity

    result = services.validate(
        {
            "rocrate_uri": str(crate_path.parent),
            "profile_identifier": "process-run-crate-0.6",
            "requirement_severity": Severity.REQUIRED,
            "metadata_only": not payload,
        }
    )
    return [f"{i.check.identifier}: {i.message}" for i in result.get_issues()]


def _synthetic_run(root: Path, rollup: dict, name: str = "case_a") -> Path:
    run = root / name
    (run / "metapatches" / "20261201").mkdir(parents=True)
    (run / "q8020_metadata_abcd1234.json").write_text(json.dumps(rollup))
    (run / "q8020_case_abcd1234_0.json").write_text("{}")
    (run / "solution.csv").write_text("x,u\n0,1\n")
    (run / "metapatches" / "20261201" / "q8020_patch_code_0.json").write_text("{}")
    return run


MINIMAL = {
    "experiment": [{"_source": "sweep", "name": "toy", "experiment_id": "abcd1234"}],
    "case": [{"_source": "sweep", "name": "toy_case"}],
    "code": [{"_source": "sweep", "entry_point": "toy.py"}],
    "backend": [{"name": "aer", "type": "simulator", "_source": "solver"}],
}


# R1 export a run


def test_r1_s1_solver_run_written_under_its_repo_path(experiments, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    proc = _cli(experiments / FVM, "--out", out)
    assert proc.returncode == 0, proc.stderr
    crate = out / FVM / CRATE_FILE
    assert crate.is_file()
    assert str(crate) in proc.stdout
    assert not (experiments / FVM / CRATE_FILE).exists()


def test_r1_s2_no_rollup_is_an_error_and_writes_nothing(tmp_path):
    run = tmp_path / "empty_run"
    run.mkdir()
    (run / "solution.csv").write_text("x\n")
    out = tmp_path / "out"
    proc = _cli(run, "--out", out)
    assert proc.returncode == 1
    assert str(run) in proc.stderr
    assert not out.exists()
    with pytest.raises(ValueError, match="empty_run"):
        export(run, tmp_path / "out2")


def test_r1_s3_existing_crate_kept_without_force(experiments, tmp_path):
    out = tmp_path / "out"
    crate = export(experiments / FVM, out)
    crate.write_text("keep me\n")
    proc = _cli(experiments / FVM, "--out", out)
    assert proc.returncode == 1
    assert str(crate) in proc.stderr
    assert crate.read_text() == "keep me\n"
    proc = _cli(experiments / FVM, "--out", out, "--force")
    assert proc.returncode == 0, proc.stderr
    assert _crate(crate)["@graph"]


def test_help_exits_zero():
    proc = _cli("--help")
    assert proc.returncode == 0
    assert "--base-url" in proc.stdout


# R2 valid by a general tool (the blind test covers the three runs; here,
# the synthetic runs of R3.S2 and R5.S2 below)


# R3 the run as an action


def test_r3_s1_times_and_commit_copied(experiments, tmp_path):
    crate = _crate(export(experiments / FVM, tmp_path))
    rollup = _rollup(experiments / FVM)
    stats = rollup["exec_stats"][0]
    prov = next(f for f in rollup["code"] if "code_provenance" in f)
    prov = prov["code_provenance"]
    action = _run_action(crate)
    assert action["startTime"] == stats["start_time"]
    assert action["endTime"] == stats["end_time"]
    assert action["actionStatus"] == "http://schema.org/CompletedActionStatus"
    graph = _graph(crate)
    (instrument,) = _ids(action["instrument"])
    code = graph[instrument]
    assert code["version"] == prov["commit"]
    dirty = {
        graph[i]["name"]: graph[i]["value"] for i in _ids(code["additionalProperty"])
    }
    assert dirty["dirty"] is True


def test_r3_s2_missing_exec_stats_warns_and_still_valid(tmp_path):
    run = _synthetic_run(tmp_path / "data", MINIMAL)
    proc = _cli(run, "--out", tmp_path / "out")
    assert proc.returncode == 0, proc.stderr
    assert "warning" in proc.stderr and str(run) in proc.stderr
    crate_path = tmp_path / "out" / CRATE_FILE
    action = _run_action(_crate(crate_path))
    for key in ("startTime", "endTime", "actionStatus"):
        assert key not in action
    assert _issues(crate_path) == []


def test_r3_failed_run_status(tmp_path):
    rollup = dict(MINIMAL, exec_stats=[{"start_time": "t0", "success": False}])
    run = _synthetic_run(tmp_path / "data", rollup)
    action = _run_action(_crate(export(run, tmp_path / "out")))
    assert action["actionStatus"] == "http://schema.org/FailedActionStatus"
    assert action["startTime"] == "t0"
    assert "endTime" not in action


# R4 inputs and outputs


def test_r4_s1_relative_and_absolute_ids(experiments, tmp_path):
    rel = _crate(export(experiments / HW, tmp_path / "a"))
    assert "q8020_case_0.json" in _ids(_run_action(rel)["object"])
    assert _graph(rel)["q8020_case_0.json"]["@type"] == "File"
    absolute = _crate(export(experiments / HW, tmp_path / "b", base_url=HW_URL))
    action = _run_action(absolute)
    assert HW_URL + "q8020_case_0.json" in _ids(action["object"])
    assert HW_URL + "q8020_results_0.json" in _ids(action["result"])
    assert "q8020_case_0.json" not in _graph(absolute)


def test_r4_inputs_and_outputs_split(experiments, tmp_path):
    crate = _crate(export(experiments / FVM, tmp_path))
    action = _run_action(crate)
    inputs, outputs = set(_ids(action["object"])), set(_ids(action["result"]))
    assert inputs == {
        "q8020_case_97b4c3a1_0.json",
        "q8020_case_postproc_97b4c3a1.json",
        "q8020_params_97b4c3a1.json",
        "q8020_sweep_case_97b4c3a1_0.json",
    }
    assert "final_results_nelem5_HHL_statevector.csv" in outputs
    assert "q8020_metadata_97b4c3a1.json" in outputs
    assert not inputs & outputs
    assert CRATE_FILE not in inputs | outputs


def test_r4_s2_metapatch_files_listed_with_subfolder_paths(experiments, tmp_path):
    crate = _crate(export(experiments / FVM, tmp_path))
    graph = _graph(crate)
    patch = "metapatches/20261117/q8020_patch_code_0.json"
    assert graph[patch]["@type"] == "File"
    assert patch in _ids(graph["metapatches/20261117/"]["hasPart"])
    assert "metapatches/" in _ids(graph["./"]["hasPart"])


# R5 software environment


def test_r5_s1_qiskit_version_is_a_requirement(experiments, tmp_path):
    crate = _crate(export(experiments / HW, tmp_path))
    graph = _graph(crate)
    rollup = _rollup(experiments / HW)
    want = rollup["code"][0]["library_versions_before"]["packages"]["qiskit"]
    code = graph[_ids(_run_action(crate)["instrument"])[0]]
    reqs = {
        graph[i]["name"]: graph[i]["version"]
        for i in _ids(code["softwareRequirements"])
    }
    assert reqs["qiskit"] == want
    assert len(reqs) == len(rollup["code"][0]["library_versions_before"]["packages"])


def test_r5_s2_no_versions_no_requirements_still_valid(tmp_path):
    run = _synthetic_run(tmp_path / "data", MINIMAL)
    crate_path = export(run, tmp_path / "out")
    crate = _crate(crate_path)
    code = _graph(crate)[_ids(_run_action(crate)["instrument"])[0]]
    assert "softwareRequirements" not in code
    assert _issues(crate_path) == []


# R6 backend and calibration


def _backend(crate: dict) -> dict:
    (backend,) = [e for e in crate["@graph"] if "IndividualProduct" in _types(e)]
    return backend


def _props(graph: dict, entity: dict) -> dict:
    return {
        graph[i]["name"]: graph[i]["value"] for i in _ids(entity["additionalProperty"])
    }


def test_r6_s1_hardware_backend_and_calibration(experiments, tmp_path):
    crate = _crate(export(experiments / HW, tmp_path))
    graph = _graph(crate)
    backend = _backend(crate)
    rollup = _rollup(experiments / HW)["backend"][0]
    assert backend["name"] == rollup["name"]
    vendor = graph[backend["manufacturer"]["@id"]]
    assert vendor["name"] == rollup["vendor"]
    props = _props(graph, backend)
    assert props["type"] == "hardware"
    assert props["num_qubits"] == rollup["num_qubits"]
    calibration = graph[backend["subjectOf"]["@id"]]
    assert calibration["dateCreated"] == rollup["captured_at"]
    assert calibration["about"] == {"@id": backend["@id"]}


def test_r6_s2_simulator_backend_has_no_calibration(experiments, tmp_path):
    crate = _crate(export(experiments / FVM, tmp_path))
    graph = _graph(crate)
    backend = _backend(crate)
    assert _props(graph, backend)["type"] == "simulator"
    assert "subjectOf" not in backend
    assert not [e for e in crate["@graph"] if e["@id"].startswith("#calibration")]


# R7 a harvest is its own action; R8 no machine details (blind tests cover
# both; these keep the builder's checks close to the code)


def test_r7_harvested_run_has_two_actions(experiments, tmp_path):
    crate = _crate(export(experiments / HARVESTED, tmp_path))
    actions = _actions(crate)
    assert len(actions) == 2
    harvest = actions["#harvest-09899a29"]
    assert _ids(harvest["result"]) == ["q8020_metadata_09899a29.json"]
    run = _run_action(crate)
    assert set(_ids(harvest["object"])) == set(_ids(run["result"]))
    assert "q8020_metadata_09899a29.json" not in _ids(run["result"])
    assert len(_actions(_crate(export(experiments / FVM, tmp_path / "b")))) == 1


@pytest.mark.parametrize("run", [FVM, HW, HARVESTED])
def test_r8_no_hostname_or_local_path(experiments, tmp_path, run):
    text = export(experiments / run, tmp_path).read_text(encoding="utf-8")
    user = _rollup(experiments / run)["experiment"][0]["user"]
    assert user["hostname"] not in text
    assert not LOCAL_PATH.search(text)


def test_r8_old_harvest_user_is_the_harvest_agent(experiments, tmp_path):
    crate = _crate(export(experiments / HARVESTED, tmp_path))
    graph = _graph(crate)
    harvest = _actions(crate)["#harvest-09899a29"]
    user = _rollup(experiments / HARVESTED)["experiment"][0]["user"]["username"]
    assert graph[harvest["agent"]["@id"]]["name"] == user
    assert "agent" not in _run_action(crate)


def test_harvest_with_run_user_names_both_agents(tmp_path):
    rollup = dict(
        MINIMAL,
        experiment=[
            {
                "_source": "harvest",
                "experiment_id": "abcd1234",
                "timestamp": "2025-11-11",
                "user": {"username": "runner", "hostname": "frontier01"},
                "harvested": {
                    "user": {"username": "harvester", "hostname": "laptop-1"},
                    "timestamp": "2026-02-09T19:52:49Z",
                },
            }
        ],
    )
    run = _synthetic_run(tmp_path / "data", rollup)
    path = export(run, tmp_path / "out")
    text = path.read_text(encoding="utf-8")
    assert "frontier01" not in text and "laptop-1" not in text
    crate = _crate(path)
    graph = _graph(crate)
    harvest = _actions(crate)["#harvest-abcd1234"]
    assert graph[harvest["agent"]["@id"]]["name"] == "harvester"
    assert harvest["endTime"] == "2026-02-09T19:52:49Z"
    assert graph[_run_action(crate)["agent"]["@id"]]["name"] == "runner"


# R9 same input, same crate


@pytest.mark.parametrize("run", [FVM, HW, HARVESTED])
def test_r9_s1_export_twice_is_byte_identical(experiments, tmp_path, run):
    a = export(experiments / run, tmp_path / "a")
    b = export(experiments / run, tmp_path / "b")
    assert a.read_bytes() == b.read_bytes()
    assert a.read_bytes().endswith(b"}\n")


# R10 a tree of runs


def test_r10_s1_one_experiment_tree(experiments, tmp_path):
    root = experiments / TREE
    rollups = [
        p for p in root.rglob("q8020_metadata_*.json") if "metapatches" not in p.parts
    ]
    proc = _cli(root, "--tree", "--out", tmp_path)
    assert proc.returncode == 0, proc.stderr
    written = sorted(tmp_path.rglob(CRATE_FILE))
    assert len(written) == len(rollups) > 1
    assert f"exported {len(rollups)} run(s), 0 failed" in proc.stdout
    for p in rollups:
        assert (tmp_path / p.parent.relative_to(experiments) / CRATE_FILE).is_file()


def test_r10_s2_bad_rollup_named_others_exported(tmp_path):
    data = tmp_path / "data"
    (data / ".git").mkdir(parents=True)  # the data repo root
    good = [_synthetic_run(data, MINIMAL, name) for name in ("a", "c")]
    bad = _synthetic_run(data, MINIMAL, "b")
    (bad / "q8020_metadata_abcd1234.json").write_text("{not json")
    proc = _cli(data, "--tree", "--out", tmp_path / "out")
    assert proc.returncode == 1
    assert str(bad) in proc.stderr
    assert "exported 2 run(s), 1 failed" in proc.stdout
    for run in good:
        assert (tmp_path / "out" / run.name / CRATE_FILE).is_file()
    written, failed = export_tree(data, tmp_path / "out2")
    assert len(written) == 2
    assert [run for run, _ in failed] == [bad]


# R11 data packed inside the crate; R12 a checksum per file; R13 content
# that is not there is refused; R14 a ZIP for sharing


def _listed_files(crate: dict) -> dict:
    return {e["@id"]: e for e in crate["@graph"] if _types(e) == ["File"]}


def _payload(folder: Path) -> dict:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


LFS_POINTER = (
    "version https://git-lfs.github.com/spec/v1\n"
    "oid sha256:4d7a214614ab2935c943f9e0ff69d22eadbb8f32b1258daaa5e2ca24d17e2393\n"
    "size 12345\n"
)


def test_help_lists_with_data_and_zip():
    proc = _cli("--help")
    assert proc.returncode == 0
    assert "--with-data" in proc.stdout and "--zip" in proc.stdout


def test_r11_s1_packed_run_is_its_files_and_validates(experiments, tmp_path):
    proc = _cli(experiments / FVM, "--out", tmp_path, "--with-data")
    assert proc.returncode == 0, proc.stderr
    folder = tmp_path / FVM
    crate = _crate(folder / CRATE_FILE)
    listed = _listed_files(crate)
    payload = _payload(folder)
    assert set(payload) == set(listed) | {CRATE_FILE}
    for rel in listed:
        assert payload[rel] == (experiments / FVM / rel).read_bytes()
    # The same metadata as a crate written without the payload.
    plain = export(experiments / FVM, tmp_path / "plain")
    assert (folder / CRATE_FILE).read_bytes() == plain.read_bytes()
    assert _issues(folder / CRATE_FILE, payload=True) == []


def test_r11_s2_without_the_flag_only_the_metadata(experiments, tmp_path):
    proc = _cli(experiments / FVM, "--out", tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == [
        tmp_path / FVM / CRATE_FILE
    ]


@pytest.mark.parametrize("run", [FVM, HW, HARVESTED])
def test_r12_s1_digest_and_size_of_every_listed_file(experiments, tmp_path, run):
    crate = _crate(export(experiments / run, tmp_path))
    listed = _listed_files(crate)
    files = [
        p for p in (experiments / run).rglob("*") if p.is_file() and p.name[0] != "."
    ]
    assert len(listed) == len(files)
    for rel, entity in listed.items():
        data = (experiments / run / rel).read_bytes()
        assert re.fullmatch(r"[0-9a-f]{64}", entity["sha256"])
        assert entity["sha256"] == hashlib.sha256(data).hexdigest()
        assert entity["contentSize"] == str(len(data))


def test_r13_s1_lfs_pointer_refused_and_nothing_written(experiments, tmp_path):
    run = Path(shutil.copytree(experiments / FVM, tmp_path / "data" / "opt3"))
    (run / "solution.qpy").write_text(LFS_POINTER)
    (run / "metapatches" / "circuit.qpy").write_text(LFS_POINTER)
    out = tmp_path / "out"
    for extra in ((), ("--zip",)):
        proc = _cli(run, "--out", out, "--with-data", *extra)
        assert proc.returncode == 1
        assert "solution.qpy" in proc.stderr
        assert "metapatches/circuit.qpy" in proc.stderr
        assert "LFS" in proc.stderr
        assert not out.exists()
    with pytest.raises(ValueError, match="solution.qpy"):
        export(run, out, with_data=True)
    assert not out.exists()
    # Without --with-data the pointer is described as it is, with a warning.
    proc = _cli(run, "--out", out)
    assert proc.returncode == 0, proc.stderr
    assert "warning" in proc.stderr and "solution.qpy" in proc.stderr


def test_r13_missing_file_refused(tmp_path):
    run = _synthetic_run(tmp_path / "data", MINIMAL)
    (run / "gone.csv").symlink_to(run / "no_such_file.csv")
    out = tmp_path / "out"
    proc = _cli(run, "--out", out, "--with-data")
    assert proc.returncode == 1
    assert "gone.csv" in proc.stderr and "missing" in proc.stderr
    assert not out.exists()


def test_r14_s1_zip_unzips_to_the_folder(experiments, tmp_path):
    proc = _cli(experiments / FVM, "--out", tmp_path / "dir", "--with-data")
    assert proc.returncode == 0, proc.stderr
    proc = _cli(experiments / FVM, "--out", tmp_path / "zip", "--with-data", "--zip")
    assert proc.returncode == 0, proc.stderr
    archive = tmp_path / "zip" / (FVM + ".crate.zip")
    assert str(archive) in proc.stdout
    assert [p for p in (tmp_path / "zip").rglob("*") if p.is_file()] == [archive]
    with zipfile.ZipFile(archive) as zf:
        assert zf.namelist()[0] == CRATE_FILE
        assert zf.testzip() is None
        zf.extractall(tmp_path / "unzipped")
    assert _payload(tmp_path / "unzipped") == _payload(tmp_path / "dir" / FVM)
    assert (tmp_path / "unzipped" / "metapatches").is_dir()
    again = export(experiments / FVM, tmp_path / "zip2", with_data=True, as_zip=True)
    assert again.read_bytes() == archive.read_bytes()


def test_r14_existing_zip_kept_without_force(tmp_path):
    run = _synthetic_run(tmp_path / "data", MINIMAL)
    out = tmp_path / "out"
    archive = export(run, out, with_data=True, as_zip=True)
    assert archive == out / "case_a.crate.zip"
    archive.write_bytes(b"keep me")
    proc = _cli(run, "--out", out, "--with-data", "--zip")
    assert proc.returncode == 1 and str(archive) in proc.stderr
    assert archive.read_bytes() == b"keep me"
    assert export(run, out, with_data=True, as_zip=True, force=True) == archive
    assert zipfile.is_zipfile(archive)


@pytest.mark.parametrize(
    "extra",
    [("--zip",), ("--with-data", "--base-url", "https://example.org/run/")],
)
def test_packing_usage_errors(tmp_path, extra):
    run = _synthetic_run(tmp_path / "data", MINIMAL)
    proc = _cli(run, "--out", tmp_path / "out", *extra)
    assert proc.returncode == 2
    assert not (tmp_path / "out").exists()


def test_packed_tree(tmp_path):
    data = tmp_path / "data"
    (data / ".git").mkdir(parents=True)
    runs = [_synthetic_run(data, MINIMAL, name) for name in ("a", "b")]
    proc = _cli(data, "--tree", "--out", tmp_path / "out", "--with-data")
    assert proc.returncode == 0, proc.stderr
    assert "exported 2 run(s), 0 failed" in proc.stdout
    for run in runs:
        folder = tmp_path / "out" / run.name
        assert (folder / "solution.csv").read_bytes() == b"x,u\n0,1\n"
        assert (
            folder / "metapatches" / "20261201" / "q8020_patch_code_0.json"
        ).exists()


def test_r14_entry_over_zip32_limit_written_as_zip64(tmp_path):
    run = _synthetic_run(tmp_path / "data", MINIMAL)
    size = zipfile.ZIP64_LIMIT + 4096  # past ZIP32's 2 GiB, a sparse file
    with open(run / "big.bin", "wb") as fh:
        fh.truncate(size)
    out = tmp_path / "out"
    archive = export(run, out, with_data=True, as_zip=True)
    assert [p for p in out.rglob("*") if p.is_file()] == [archive]
    with zipfile.ZipFile(archive) as zf:
        assert zf.getinfo("big.bin").file_size == size
        with zf.open("big.bin") as fh:
            assert fh.read(4096) == bytes(4096)
        assert zf.read("solution.csv") == b"x,u\n0,1\n"
        crate = json.loads(zf.read(CRATE_FILE))
    assert _listed_files(crate)["big.bin"]["contentSize"] == str(size)


def test_zip_write_failure_is_the_runs_failure(tmp_path, monkeypatch, capsys):
    data = tmp_path / "data"
    (data / ".git").mkdir(parents=True)
    runs = [_synthetic_run(data, MINIMAL, name) for name in ("a", "b")]
    real_open = zipfile.ZipFile.open
    calls = []

    def failing_open(self, name, mode="r", *args, **kwargs):
        entry = getattr(name, "filename", name)
        if mode == "w" and entry == "solution.csv" and not calls:
            calls.append(entry)
            raise RuntimeError("File size too large, try using force_zip64")
        return real_open(self, name, mode, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "open", failing_open)
    out = tmp_path / "out"
    code = main([str(data), "--tree", "--out", str(out), "--with-data", "--zip"])
    captured = capsys.readouterr()
    assert code == 1
    assert "exported 1 run(s), 1 failed" in captured.out
    assert str(runs[0]) in captured.err and "force_zip64" in captured.err
    assert "Traceback" not in captured.err
    assert [p for p in out.rglob("*") if p.is_file()] == [out / "b.crate.zip"]


# Crate values named as the registry's card names them (check-cards-against-data
# R12): a 0.6 registry built here, and the Q8020-CFD registry of Q8020_RESULT_REG


DESCRIPTION = "A toy description that is long enough to pass the fifty-char floor."
FIELDS = "| field | meaning | unit | UCUM | type | where |\n|---|---|---|---|---|---|\n"
ENTRY_ROWS = [
    "| experiment_id | the run's id | none | | string | meta.json $.id |",
    "| qubits | logical circuit width | qubits | {qubit} | integer | meta.json $.q |",
    "| wall_s | wall time of the run | s | s | number | meta.json $.wall |",
    "| code_family | the method | none | | string | = hhl |",
    "| out_dir | where the run wrote | none | | string | meta.json $.out |",
    "| missing | never recorded | none | | string | meta.json $.nope |",
]
HW_ROWS = [
    "| experiment_id | the run's id | none | | string | meta.json $.id |",
    "| qubits | physical qubits used | qubits | {qubit} | integer | meta.json $.phys |",
    "| code_family | the method | none | | string | = hhl |",
    "| out_dir | where the run wrote | none | | string | meta.json $.out |",
]
DATA_URL = "https://example.org/data"


def _card(path: Path, data: dict, sections: list[str], rows: list[str]) -> None:
    import yaml  # the [registry] extra

    body = ["# Card", ""]
    for name in sections:
        body += [f"## {name}", "", f"Text of {name.lower()}.", ""]
    if rows:
        body += ["## Fields", "", FIELDS + "".join(f"{r}\n" for r in rows)]
    path.parent.mkdir(parents=True, exist_ok=True)
    head = yaml.safe_dump(data, sort_keys=False)
    path.write_text(f"---\n{head}---\n\n" + "\n".join(body), encoding="utf-8")


def _entry(entry_id: str, url: str = DATA_URL) -> dict:
    return {
        "id": entry_id,
        "kind": "data",
        "title": f"Toy data {entry_id}",
        "url": url,
        "access": "public",
        "license": "MIT",
        "description": DESCRIPTION,
        "runs": {
            "marker": "**/q8020_metadata_*.json",
            "exclude": ["**/metapatches/**"],
        },
    }


def _registry06(root: Path) -> Path:
    """A spec 0.6 registry: one data repo card, with a complete test-set card
    for its sim runs and one for its hw runs."""
    _card(
        root / "registry.md",
        {
            "registry": "0.6",
            "id": "toy",
            "title": "Toy registry",
            "url": "https://example.org/toy-reg",
            "license": "CC0-1.0",
            "contact": "https://example.org/toy-reg/issues",
            "description": DESCRIPTION,
        },
        ["Summary", "Membership", "License and reuse", "Access"],
        [],
    )
    sections = ["Summary", "Access", "License and reuse", "Provenance"]
    _card(root / "entries/data.md", _entry("data"), sections, [])
    for set_id, rows in (("sim", ENTRY_ROWS), ("hw", HW_ROWS)):
        _card(
            root / f"entries/data/{set_id}.md",
            {
                "test_set": "0.6",
                "id": set_id,
                "title": f"{set_id} runs",
                "scope": set_id,
            },
            ["Summary"],
            rows,
        )
    return root


def _git_repo(root: Path, remote: str | None = None) -> None:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    if remote:
        git = ["git", "-C", str(root), "remote", "add", "origin", remote]
        subprocess.run(git, check=True)


def _toy_data(root: Path, remote: str | None = DATA_URL + ".git") -> dict:
    """A data repo with a simulator run and a hw run, one per test-set card."""
    _git_repo(root, remote)
    runs = {
        "sim": {"id": "r1", "q": 3, "wall": 1.5, "out": "results/sim"},
        "hw": {"id": "r2", "q": 3, "phys": 5, "wall": 2.0, "out": "/home/someone/r2"},
    }
    out = {}
    for name, meta in runs.items():
        run = _synthetic_run(root / name, MINIMAL, "r")
        (run / "meta.json").write_text(json.dumps(meta))
        out[name] = run
    return out


def _measured(crate: dict) -> dict:
    """The root's variableMeasured, by name, each resolved to its entity."""
    graph = _graph(crate)
    names: dict = {}
    for ref in _ids(graph["./"].get("variableMeasured")):
        entity = graph[ref]
        assert entity["name"] not in names
        names[entity["name"]] = entity
    return names


def test_card_values_named_as_the_rows(tmp_path):
    registry = _registry06(tmp_path / "reg")
    runs = _toy_data(tmp_path / "data")
    crate = _crate(export(runs["sim"], tmp_path / "out", registry=registry))
    measured = _measured(crate)
    assert list(measured) == [
        "experiment_id",
        "qubits",
        "wall_s",
        "code_family",
        "out_dir",
    ]  # card order; `missing` has no value in the run
    assert measured["qubits"] == {
        "@id": "#field-qubits",
        "@type": "PropertyValue",
        "name": "qubits",
        "description": "logical circuit width",
        "value": 3,
        "unitText": "qubits",
        "unitCode": "{qubit}",
    }
    assert measured["wall_s"]["value"] == 1.5
    assert measured["wall_s"]["unitCode"] == "s"
    assert measured["experiment_id"]["value"] == "r1"
    assert measured["code_family"]["value"] == "hhl"
    assert measured["code_family"]["unitText"] == "none"
    assert "unitCode" not in measured["code_family"]  # the row gives no UCUM


def test_card_values_of_a_test_set_run(tmp_path):
    registry = _registry06(tmp_path / "reg")
    runs = _toy_data(tmp_path / "data")
    proc = _cli(runs["hw"], "--out", tmp_path / "out", "--registry", registry)
    assert proc.returncode == 0, proc.stderr
    crate = _crate(tmp_path / "out" / "hw" / "r" / CRATE_FILE)
    measured = _measured(crate)
    # The hw card's own rows: its qubits, and no wall_s.
    assert list(measured) == ["experiment_id", "qubits", "code_family"]
    assert measured["qubits"]["value"] == 5
    assert measured["qubits"]["description"] == "physical qubits used"
    # A value holding a local path never reaches the crate (its R8).
    assert "field out_dir left out: its value is a local detail" in proc.stderr
    assert "/home/someone" not in json.dumps(crate)


def test_card_values_only_with_a_registry(tmp_path):
    runs = _toy_data(tmp_path / "data")
    crate = _crate(export(runs["sim"], tmp_path / "out"))
    assert "variableMeasured" not in _graph(crate)["./"]
    assert not [e for e in crate["@graph"] if e["@id"].startswith("#field-")]


def test_card_values_export_is_byte_identical(tmp_path):
    registry = _registry06(tmp_path / "reg")
    runs = _toy_data(tmp_path / "data")
    a = export(runs["hw"], tmp_path / "a", registry=registry)
    b = export(runs["hw"], tmp_path / "b", registry=registry)
    assert a.read_bytes() == b.read_bytes()


def test_card_values_for_a_tree(tmp_path):
    registry = _registry06(tmp_path / "reg")
    runs = _toy_data(tmp_path / "data")
    out = tmp_path / "out"
    proc = _cli(tmp_path / "data", "--tree", "--out", out, "--registry", registry)
    assert proc.returncode == 0, proc.stderr
    assert "exported 2 run(s), 0 failed" in proc.stdout
    sim = _measured(_crate(out / "sim" / "r" / CRATE_FILE))
    hw = _measured(_crate(out / "hw" / "r" / CRATE_FILE))
    assert sim["qubits"]["value"] == 3 and hw["qubits"]["value"] == 5
    assert "wall_s" in sim and "wall_s" not in hw
    assert set(runs) == {"sim", "hw"}


def test_card_values_entry_chosen_by_the_data_repos_remote(tmp_path):
    registry = _registry06(tmp_path / "reg")
    other = "https://example.org/other"
    _card(
        registry / "entries/zeta.md",
        _entry("zeta", other),
        ["Summary"],
        [
            "| zeta_id | the run's id in zeta | none | | string | meta.json $.id |",
        ],
    )
    runs = _toy_data(tmp_path / "data", remote="git@example.org:other.git")
    measured = _measured(_crate(export(runs["sim"], tmp_path / "a", registry=registry)))
    assert list(measured) == ["zeta_id"]
    # With no remote both entries find the run: no values, and a warning.
    subprocess.run(
        ["git", "-C", str(tmp_path / "data"), "remote", "remove", "origin"], check=True
    )
    proc = _cli(runs["sim"], "--out", tmp_path / "b", "--registry", registry)
    assert proc.returncode == 0, proc.stderr
    assert "repo cards data and zeta both find the run; no values added" in proc.stderr
    crate = _crate(tmp_path / "b" / "sim" / "r" / CRATE_FILE)
    assert "variableMeasured" not in _graph(crate)["./"]


def test_card_values_run_no_card_finds_warns(tmp_path):
    registry = _registry06(tmp_path / "reg")
    data = tmp_path / "data"
    _git_repo(data)
    run = _synthetic_run(data / "sim", MINIMAL, "r")
    (registry / "entries/data.md").write_text(
        (registry / "entries/data.md")
        .read_text()
        .replace("q8020_metadata_*.json", "q8020_rollup_*.json")
    )
    proc = _cli(run, "--out", tmp_path / "out", "--registry", registry)
    assert proc.returncode == 0, proc.stderr
    assert "registry toy: no card finds the run; no values added" in proc.stderr
    crate = _crate(tmp_path / "out" / "sim" / "r" / CRATE_FILE)
    assert "variableMeasured" not in _graph(crate)["./"]


def test_card_values_card_error_fails_the_run(tmp_path):
    registry = _registry06(tmp_path / "reg")
    card = registry / "entries/data/sim.md"
    card.write_text(card.read_text().replace("meta.json $.q |", "meta.json $.q[ |"))
    runs = _toy_data(tmp_path / "data")
    out = tmp_path / "out"
    proc = _cli(runs["hw"], runs["sim"], "--out", out, "--registry", registry)
    assert proc.returncode == 1
    assert "registry toy: entries/data/sim.md: fields/qubits:" in proc.stderr
    # The broken row is the sim card's own, so only the sim run fails.
    assert f"error: {runs['sim']}: registry toy" in proc.stderr
    assert f"error: {runs['hw']}" not in proc.stderr
    assert "exported 1 run(s), 1 failed" in proc.stdout
    assert not (out / "sim").exists()


def test_card_values_registry_usage_errors(tmp_path):
    runs = _toy_data(tmp_path / "data")
    proc = _cli(runs["sim"], "--out", tmp_path / "out", "--registry", tmp_path / "no")
    assert proc.returncode == 2
    assert "registry" in proc.stderr
    assert not (tmp_path / "out").exists()
    assert "--registry" in _cli("--help").stdout


def test_card_values_of_the_ch_hardware_run(experiments, tmp_path):
    """The run of R12.S1 against the Q8020-CFD registry checkout, at any spec
    it is at: each value extract gives for the run's card, with its row's
    name, meaning, unit and UCUM code; the crate still valid."""
    from q8020_cfd_metautil.result_reg.cards import load_tree
    from q8020_cfd_metautil.result_reg.resolve import card_fields, extract

    root = os.environ.get("Q8020_RESULT_REG")
    if not root:
        pytest.fail("Q8020_RESULT_REG is not set: point it at the registry")
    tree = load_tree(Path(root))
    (card,) = [
        r["card"]
        for r in extract(tree, "q8020-cfd-experiments", experiments)
        if r["run"] == HW
    ]
    (row,) = [r for r in extract(tree, card, experiments) if r["run"] == HW]
    fields = {f.name: f for f in card_fields(tree, row["card"])}
    # NaN is no value: a crate's JSON cannot hold it.
    expected = {k: v for k, v in row["values"].items() if v is not None and v == v}
    assert len(expected) < len(row["values"])

    path = export(experiments / HW, tmp_path, registry=Path(root))
    measured = _measured(_crate(path))
    assert list(measured) == [n for n in fields if n in expected]
    for name, value in expected.items():
        prop, field = measured[name], fields[name]
        assert prop["value"] == value
        assert prop["description"] == field.meaning
        assert prop["unitText"] == field.unit
        assert prop.get("unitCode") == field.ucum
    assert _issues(path) == []
