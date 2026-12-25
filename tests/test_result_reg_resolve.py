"""Tests for the registry resolver: field sets, runs, values and summaries.

Tests on real data find their checkouts through Q8020_RESULT_REG,
Q8020_EXPERIMENTS and QLBM_HARDWARE, and fail when one is unset. They read
the Q8020-CFD registry at its 0.5 commit, taken from Q8020_RESULT_REG with
`git archive`, whatever its checkout is at. The rest build a small registry
and data repo under tmp_path.
"""

import csv
import io
import json
import os
import subprocess
import tarfile
import warnings
from pathlib import Path

import pytest
import yaml

from q8020_cfd_metautil.result_reg import resolve
from q8020_cfd_metautil.result_reg.cards import load_tree, split_card
from q8020_cfd_metautil.result_reg.cli import main

LAST_05 = "26849d7"  # the Q8020-CFD registry's 0.5 commit
DELFT = "q8020-cfd/qcfd-lab-qlbm-hardware"
DELFT_ROW = (
    "qlbm-hardware-output/resource-estimates/abqlbm-depth-grid/reports/"
    "abqlbm_16x16__hypothetical_2d_nn_rz_sx_x_cx.json"
)
# R1.S1's ten terms, in vocabulary order: the registry card's order.
DELFT_TERMS = [
    "case",
    "code_family",
    "result_kind",
    "backend",
    "device_qubits",
    "qubits",
    "two_qubit_gates",
    "gate_target",
    "depth",
    "total_gates",
]


def _env(name: str) -> Path:
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"{name} is not set: it names a local checkout this test reads")
    return Path(value)


@pytest.fixture(scope="module")
def reg(tmp_path_factory) -> Path:
    """The Q8020-CFD registry at its 0.5 commit, read only from its checkout."""
    blob = subprocess.run(
        ["git", "-C", str(_env("Q8020_RESULT_REG")), "archive", LAST_05],
        check=True,
        capture_output=True,
    ).stdout
    dest = tmp_path_factory.mktemp("reg-05")
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        tar.extractall(dest, filter="data")
    return dest


@pytest.fixture
def delft() -> Path:
    return _env("QLBM_HARDWARE")


@pytest.fixture
def experiments() -> Path:
    return _env("Q8020_EXPERIMENTS")


def _run(capsys, *argv: str) -> tuple[int, str, str]:
    code = main([str(a) for a in argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def _card(path: Path, data: dict, body: str = "# Card\n\n## Summary\n\nA card.\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    head = yaml.safe_dump(data, sort_keys=False)
    path.write_text(f"---\n{head}---\n\n{body}", encoding="utf-8")


def _json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


REGISTRY = {
    "registry": "0.4",
    "id": "toy",
    "title": "Toy registry",
    "url": "https://example.org/toy-reg",
    "terms": {
        "code_family": {
            "definition": "the method",
            "unit": "none",
            "datatype": "string",
        },
        "qubits": {
            "definition": "logical width",
            "unit": "qubits",
            "datatype": "integer",
            "ucum": "{qubit}",
        },
        "experiment_id": {
            "definition": "the run's id",
            "unit": "none",
            "datatype": "string",
        },
    },
}


def _toy(tmp_path: Path, entry_terms: dict, parts: dict | None = None) -> Path:
    root = tmp_path / "reg"
    _card(root / "registry.md", REGISTRY)
    _card(
        root / "entries" / "data.md",
        {
            "id": "data",
            "kind": "data",
            "title": "Toy data",
            "url": "https://example.org/data",
            "runs": {"marker": "**/meta.json"},
            "terms": entry_terms,
        },
    )
    for pid, pdata in (parts or {}).items():
        _card(
            root / "entries" / "data" / f"{pid}.md", {"part": "0.4", "id": pid, **pdata}
        )
    return root


# R1 A card's field set


def test_r1_s1_delft_terms(reg, capsys):
    tree = load_tree(reg)
    terms = resolve.card_terms(tree, DELFT)
    assert [t.name for t in terms] == DELFT_TERMS
    by = {t.name: t for t in terms}
    assert by["result_kind"].located == "value"
    assert by["result_kind"].value == "estimate"
    q = by["qubits"]
    assert (q.unit, q.ucum, q.datatype, q.defined_in) == (
        "qubits",
        "{qubit}",
        "integer",
        "q8020-cfd",
    )
    assert q.uri == (
        "https://github.com/Q8020-CFD/q8020-cfd-result-reg/blob/main/"
        "vocabulary.md#qubits"
    )
    code, out, err = _run(capsys, "terms", DELFT, "--registry", reg)
    assert code == 0
    lines = out.splitlines()
    assert len(lines) == 10
    rows = {line.split("\t")[0]: line.split("\t") for line in lines}
    assert list(rows) == DELFT_TERMS
    assert all(len(r) == 7 for r in rows.values())
    assert rows["result_kind"][5] == "= estimate"
    assert rows["qubits"][1:7] == [
        q.definition,
        "qubits",
        "{qubit}",
        "integer",
        "$.logical.num_qubits",
        "qcfd-lab-qlbm-hardware",
    ]


def test_r1_s2_part_inherits_nearest_locator(reg):
    tree = load_tree(reg)
    key = "q8020-cfd-experiments/burgers-hardware"
    by = {t.name: t for t in resolve.card_terms(tree, f"q8020-cfd/{key}")}
    assert (by["experiment_id"].located, by["experiment_id"].located_by) == (
        "from",
        "q8020-cfd-experiments",
    )
    assert (by["two_qubit_gates"].located, by["two_qubit_gates"].located_by) == (
        "from",
        key,
    )
    part = tree.card(key)
    assert list(by["two_qubit_gates"].locators) == part.terms["two_qubit_gates"]["from"]
    # Local terms of its parent part are inherited too.
    assert by["q"].defined_in == "q8020-cfd-experiments/burgers"


def test_r1_s3_unknown_card(reg, capsys):
    code, out, err = _run(capsys, "terms", "q8020-cfd/no-such-card", "--registry", reg)
    assert code == 1
    assert out == ""
    assert "q8020-cfd/no-such-card" in err
    with pytest.raises(resolve.ResolveError, match="no-such-card"):
        resolve.card_terms(load_tree(reg), "q8020-cfd/no-such-card")


def test_r1_s4_terms_json(reg, capsys):
    code, out, err = _run(capsys, "terms", DELFT, "--registry", reg, "--json")
    assert code == 0
    data = json.loads(out)
    assert isinstance(data, list) and len(data) == 10
    keys = ["field", "meaning", "unit", "ucum", "type", "where", "card"]
    assert all(list(obj) == keys for obj in data)
    assert data[2]["where"] == "= estimate"


def test_r1_terms_without_registry_id(tmp_path):
    root = _toy(tmp_path, {"qubits": {"from": [{"file": "meta.json", "path": "$.q"}]}})
    tree = load_tree(root)
    assert [t.name for t in resolve.card_terms(tree, "data")] == ["qubits"]
    assert [t.name for t in resolve.card_terms(tree, "toy/data")] == ["qubits"]


# R2 A card's runs


def test_r2_deepest_part_takes_the_run(tmp_path):
    root = _toy(
        tmp_path,
        {"qubits": {"from": [{"file": "meta.json", "path": "$.q"}]}},
        {
            "outer": {"title": "Outer", "scope": "results/a"},
            "inner": {"title": "Inner", "parent": "outer", "scope": "results/a/x*"},
        },
    )
    data = tmp_path / "data"
    for rel in ("results/a/x1", "results/a/y1", "results/b/z1", "results/a/x2/sub"):
        _json(data / rel / "meta.json", {"q": 1})
    runs = resolve.find_runs(load_tree(root), "data", data)
    assert [(r.path, r.card, r.is_file) for r in runs] == [
        ("results/a/x1", "data/inner", False),
        ("results/a/x2/sub", "data/inner", False),
        ("results/a/y1", "data/outer", False),
        ("results/b/z1", "data", False),
    ]
    outer = resolve.find_runs(load_tree(root), "data/outer", data)
    assert [r.path for r in outer] == [
        "results/a/x1",
        "results/a/x2/sub",
        "results/a/y1",
    ]


def test_r2_exclude_and_file_runs(tmp_path):
    root = tmp_path / "reg"
    _card(root / "registry.md", REGISTRY)
    _card(
        root / "entries" / "files.md",
        {
            "id": "files",
            "kind": "data",
            "title": "Files",
            "url": "https://example.org/files",
            "runs": {"files": "out/*/reports/*.json", "exclude": ["out/v2/**"]},
            "terms": {"qubits": {"from": [{"path": "$.q"}]}},
        },
    )
    data = tmp_path / "data"
    for rel in ("out/a/reports/r1.json", "out/v2/reports/r2.json", "out/a/r3.json"):
        _json(data / rel, {"q": 2})
    runs = resolve.find_runs(load_tree(root), "files", data)
    assert [(r.path, r.is_file) for r in runs] == [("out/a/reports/r1.json", True)]


def test_r2_s3_two_unrelated_parts(tmp_path, capsys):
    root = _toy(
        tmp_path,
        {"qubits": {"from": [{"file": "meta.json", "path": "$.q"}]}},
        {
            "left": {"title": "Left", "scope": "results/a"},
            "right": {"title": "Right", "scope": "results/*"},
        },
    )
    data = tmp_path / "data"
    _json(data / "results/a/r1/meta.json", {"q": 1})
    with pytest.raises(resolve.ResolveError) as exc:
        resolve.find_runs(load_tree(root), "data", data)
    msg = str(exc.value)
    assert "data/left" in msg and "data/right" in msg and "results/a/r1" in msg
    code, out, err = _run(capsys, "extract", "data", "--registry", root, "--data", data)
    assert code == 1
    assert "data/left" in err and "results/a/r1" in err


def test_r2_s4_checkout_at_another_commit(tmp_path, capsys):
    root = _toy(tmp_path, {"qubits": {"from": [{"file": "meta.json", "path": "$.q"}]}})
    card = root / "entries" / "data.md"
    data_, body = split_card(card.read_text(encoding="utf-8"))
    data_["ref"] = "a" * 40
    _card(card, data_, body)
    data = tmp_path / "data"
    _json(data / "r1/meta.json", {"q": 1})
    (data / ".git").mkdir()
    (data / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    (data / ".git" / "refs" / "heads").mkdir(parents=True)
    (data / ".git" / "refs" / "heads" / "main").write_text("b" * 40 + "\n")
    with pytest.warns(resolve.ResolveWarning) as rec:
        runs = resolve.find_runs(load_tree(root), "data", data)
    assert [r.path for r in runs] == ["r1"]
    msg = str(rec[0].message)
    assert "a" * 40 in msg and "b" * 40 in msg
    code, out, err = _run(capsys, "extract", "data", "--registry", root, "--data", data)
    assert code == 0
    assert "b" * 40 in err and len(out.splitlines()) == 2


def test_r2_same_commit_no_warning(tmp_path):
    root = _toy(tmp_path, {"qubits": {"from": [{"file": "meta.json", "path": "$.q"}]}})
    card = root / "entries" / "data.md"
    data_, body = split_card(card.read_text(encoding="utf-8"))
    data_["ref"] = "c" * 12
    _card(card, data_, body)
    data = tmp_path / "data"
    _json(data / "r1/meta.json", {"q": 1})
    (data / ".git").mkdir(parents=True)
    (data / ".git" / "HEAD").write_text("c" * 40 + "\n")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert len(resolve.find_runs(load_tree(root), "data", data)) == 1


# R3 The runs' values


def test_r3_s1_delft_row(reg, delft):
    rows = {r["run"]: r for r in resolve.extract(load_tree(reg), DELFT, delft)}
    assert len(rows) == 164
    row = rows[DELFT_ROW]
    assert row["card"] == "qcfd-lab-qlbm-hardware"
    want = {
        "code_family": "ABQLBM",
        "case": "abqlbm_16x16_d2q9_t1_no_obstacles",
        "result_kind": "estimate",
        "device_qubits": 64,
        "qubits": 13,
        "two_qubit_gates": 4838,
        "depth": 6525,
        "total_gates": 8666,
    }
    assert {k: row["values"][k] for k in want} == want


@pytest.mark.parametrize(
    ("reduce", "want"),
    [
        ("median", 6.5),
        ("first", 3),
        ("count", 4),
        ("sum", 26),
        ("min", 3),
        ("max", 10),
    ],
)
def test_r3_s2_reductions(tmp_path, reduce, want):
    root = _toy(
        tmp_path,
        {
            "qubits": {
                "from": [{"file": "meta.json", "path": "$.v[*]", "reduce": reduce}]
            }
        },
    )
    data = tmp_path / "data"
    _json(data / "r1/meta.json", {"v": [3, 9, 4, 10]})
    (row,) = resolve.extract(load_tree(root), "data", data)
    assert row["values"]["qubits"] == want
    assert type(row["values"]["qubits"]) is type(want)


def test_r3_median_odd_and_over_files(tmp_path):
    root = _toy(
        tmp_path,
        {"qubits": {"from": [{"file": "s*.json", "path": "$.v", "reduce": "median"}]}},
    )
    data = tmp_path / "data"
    _json(data / "r1/meta.json", {})
    for i, v in enumerate((5, 1, 7)):
        _json(data / f"r1/s{i}.json", {"v": v})
    (row,) = resolve.extract(load_tree(root), "data", data)
    assert row["values"]["qubits"] == 5


def test_r3_s3_first_locator_wins(tmp_path):
    root = _toy(
        tmp_path,
        {
            "code_family": {
                "from": [
                    {
                        "file": "metapatches/*/patch_code_*.json",
                        "path": "$.patches.code.algorithm",
                    },
                    {"file": "meta.json", "path": "$.code[*].algorithm"},
                ]
            }
        },
    )
    data = tmp_path / "data"
    _json(data / "r1/meta.json", {"code": [{"algorithm": "HHL"}]})
    _json(
        data / "r1/metapatches/p1/patch_code_1.json",
        {"patches": {"code": {"algorithm": "SQLS"}}},
    )
    _json(data / "r2/meta.json", {"code": [{"algorithm": "HHL"}]})
    rows = list(resolve.extract(load_tree(root), "data", data))
    assert [r["values"]["code_family"] for r in rows] == ["SQLS", "HHL"]


def test_r3_s4_nothing_found(tmp_path, capsys):
    root = _toy(
        tmp_path,
        {
            "qubits": {"from": [{"file": "meta.json", "path": "$.missing"}]},
            "code_family": {"from": [{"file": "nope.json", "path": "$.x"}]},
            "experiment_id": {"from": [{"file": "meta.json", "path": "$.id"}]},
        },
    )
    data = tmp_path / "data"
    _json(data / "r1/meta.json", {"id": "e1", "missing": None})
    (row,) = resolve.extract(load_tree(root), "data", data)
    assert row["values"] == {"code_family": None, "qubits": None, "experiment_id": "e1"}
    code, out, _ = _run(capsys, "extract", "data", "--registry", root, "--data", data)
    assert code == 0
    assert out.splitlines()[1] == "r1,data,,,e1"
    code, out, _ = _run(
        capsys, "extract", "data", "--registry", root, "--data", data, "--json"
    )
    assert json.loads(out)["values"]["qubits"] is None


def test_r3_s5_file_that_does_not_parse(tmp_path, capsys):
    root = _toy(
        tmp_path,
        {
            "qubits": {
                "from": [
                    {"file": "meta.json", "path": "$.q"},
                    {"file": "other.json", "path": "$.q"},
                ]
            },
            "experiment_id": {"from": [{"file": "id.json", "path": "$.id"}]},
        },
    )
    data = tmp_path / "data"
    (data / "r1").mkdir(parents=True)
    (data / "r1/meta.json").write_text("{not json", encoding="utf-8")
    _json(data / "r1/other.json", {"q": 4})
    _json(data / "r1/id.json", {"id": "e1"})
    _json(data / "r2/meta.json", {"q": 5})
    with pytest.warns(resolve.ResolveWarning, match="r1/meta.json"):
        rows = list(resolve.extract(load_tree(root), "data", data))
    assert [r["values"]["qubits"] for r in rows] == [4, 5]
    assert rows[0]["values"]["experiment_id"] == "e1"
    code, out, err = _run(capsys, "extract", "data", "--registry", root, "--data", data)
    assert code == 0
    assert "WARN" in err and "r1/meta.json" in err


def test_r3_csv_locator(tmp_path):
    root = _toy(
        tmp_path,
        {
            "qubits": {
                "from": [
                    {
                        "file": "qc_*.csv",
                        "column": " width",
                        "where": {"step": 1},
                        "reduce": "max",
                    }
                ]
            }
        },
    )
    data = tmp_path / "data"
    _json(data / "r1/meta.json", {})
    (data / "r1/qc_a.csv").write_text("step, width\n0, 9\n1, 4\n1, 6\n")
    (row,) = resolve.extract(load_tree(root), "data", data)
    assert row["values"]["qubits"] == 6


def test_r3_jsonpath_forms(tmp_path):
    root = _toy(
        tmp_path,
        {
            "qubits": {"from": [{"file": "meta.json", "path": "$['a-b'][1].n"}]},
            "code_family": {"from": [{"file": "meta.json", "path": "$.m[*]"}]},
        },
    )
    data = tmp_path / "data"
    _json(data / "r1/meta.json", {"a-b": [{"n": 1}, {"n": 2}], "m": {"k": "v"}})
    (row,) = resolve.extract(load_tree(root), "data", data)
    assert row["values"]["qubits"] == 2
    assert row["values"]["code_family"] == "v"


def test_r3_s6_output_format(tmp_path, capsys):
    root = _toy(
        tmp_path,
        {
            "code_family": {"from": [{"file": "meta.json", "path": "$.c"}]},
            "qubits": {"from": [{"file": "meta.json", "path": "$.q"}]},
        },
    )
    data = tmp_path / "data"
    _json(data / "b/meta.json", {"c": 'say "hi", ok', "q": 2.5})
    _json(data / "a/meta.json", {"c": "π", "q": 3})
    code, out, _ = _run(
        capsys, "extract", "toy/data", "--registry", root, "--data", data
    )
    assert code == 0
    assert out.startswith("run,card,code_family,qubits\r\n")
    rows = list(csv.reader(io.StringIO(out)))
    assert rows == [
        ["run", "card", "code_family", "qubits"],
        ["a", "data", "π", "3"],
        ["b", "data", 'say "hi", ok', "2.5"],
    ]
    assert '"say ""hi"", ok"' in out
    code, out, _ = _run(
        capsys, "extract", "data", "--registry", root, "--data", data, "--json"
    )
    objs = [json.loads(line) for line in out.splitlines()]
    assert objs[0] == {
        "run": "a",
        "card": "data",
        "values": {"code_family": "π", "qubits": 3},
    }
    assert objs[1]["values"]["qubits"] == 2.5


# R4 A coverage summary, R5 stats.runs


def test_r4_s1_experiments_empty_folders(reg, experiments, capsys):
    code, out, err = _run(
        capsys,
        "extract",
        "q8020-cfd/q8020-cfd-experiments",
        "--registry",
        reg,
        "--data",
        experiments,
        "--summary",
    )
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == "CARD q8020-cfd-experiments runs=2134"
    empty = [line for line in lines if line.startswith("EMPTY ")]
    assert (
        "EMPTY results/fvm_euler_1d_solver/2026-11-18-step0-systems-nelem1-5" in empty
    )
    assert "EMPTY results/fvm_euler_1d_solver/2026-11-19-hhl-csd-branch-check" in empty


def test_r4_s2_delft_summary(reg, delft, capsys):
    code, out, err = _run(
        capsys, "extract", DELFT, "--registry", reg, "--data", delft, "--summary"
    )
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == "CARD qcfd-lab-qlbm-hardware runs=164"
    assert lines[1:11] == [f"  {t} 164/164" for t in DELFT_TERMS]
    summary = resolve.summarize(load_tree(reg), DELFT, delft)
    (card,) = summary.cards
    assert card.runs == 164
    assert card.terms == {t: 164 for t in DELFT_TERMS}


def test_r4_delft_extract_lines(reg, delft, capsys):
    code, out, err = _run(
        capsys, "extract", "qcfd-lab-qlbm-hardware", "--registry", reg, "--data", delft
    )
    assert code == 0
    lines = out.splitlines()
    assert len(lines) == 165
    assert lines[0] == "run,card," + ",".join(DELFT_TERMS)


def test_r4_toy_summary(tmp_path):
    root = _toy(
        tmp_path,
        {
            "qubits": {"from": [{"file": "meta.json", "path": "$.q"}]},
            "experiment_id": {"from": [{"file": "meta.json", "path": "$.id"}]},
        },
        {"part": {"title": "Part", "scope": "results/*"}},
    )
    data = tmp_path / "data"
    _json(data / "results/a/r1/meta.json", {"q": 1})
    _json(data / "results/a/r2/meta.json", {"q": 2, "id": "x"})
    (data / "results/a/empty/sub").mkdir(parents=True)
    (data / "results/b/notes").mkdir(parents=True)
    _json(data / "other/r3/meta.json", {"q": 3})
    lines = resolve.summarize(load_tree(root), "data", data).lines()
    assert lines == [
        "CARD data runs=3",
        "  qubits 3/3",
        "  experiment_id 1/3",
        "CARD data/part runs=2",
        "  qubits 2/2",
        "  experiment_id 1/2",
        "EMPTY results/a/empty",
        "EMPTY results/b/notes",
    ]


def test_r5_s1_stats_warning(reg, delft, tmp_path, capsys):
    root = tmp_path / "reg"
    (root / "entries").mkdir(parents=True)
    (root / "registry.md").write_text(
        (reg / "registry.md").read_text(encoding="utf-8"), encoding="utf-8"
    )
    src = (reg / "entries" / "qcfd-lab-qlbm-hardware.md").read_text(encoding="utf-8")
    data, body = split_card(src)
    data.setdefault("stats", {})["runs"] = 196
    _card(root / "entries" / "qcfd-lab-qlbm-hardware.md", data, body)
    code, out, err = _run(
        capsys, "extract", DELFT, "--registry", root, "--data", delft, "--summary"
    )
    assert code == 0
    assert (
        "WARN qcfd-lab-qlbm-hardware: stats.runs 196 != 164 found" in out.splitlines()
    )
    data["stats"]["runs"] = 164
    _card(root / "entries" / "qcfd-lab-qlbm-hardware.md", data, body)
    code, out, err = _run(
        capsys, "extract", DELFT, "--registry", root, "--data", delft, "--summary"
    )
    assert not [line for line in out.splitlines() if line.startswith("WARN")]


# R7 Declared absence


def test_r7_absent(tmp_path, capsys):
    root = _toy(
        tmp_path,
        {
            "qubits": {"from": [{"file": "meta.json", "path": "$.q"}]},
            "experiment_id": {"from": [{"file": "meta.json", "path": "$.id"}]},
        },
        {"part": {"title": "Part", "scope": "results", "absent": ["experiment_id"]}},
    )
    data = tmp_path / "data"
    _json(data / "results/r1/meta.json", {"q": 1, "id": "hidden"})
    tree = load_tree(root)
    by = {t.name: t for t in resolve.card_terms(tree, "data/part")}
    assert (by["experiment_id"].located, by["experiment_id"].located_by) == (
        "absent",
        "data/part",
    )
    (row,) = resolve.extract(tree, "data/part", data)
    assert row["values"] == {"qubits": 1, "experiment_id": None}
    lines = resolve.summarize(tree, "data/part", data).lines()
    assert "  experiment_id absent" in lines
    code, out, _ = _run(capsys, "terms", "data/part", "--registry", root)
    assert [line.split("\t")[0] for line in out.splitlines()] == ["qubits"]
    code, out, _ = _run(
        capsys, "extract", "data/part", "--registry", root, "--data", data
    )
    assert out.splitlines() == [
        "run,card,qubits,experiment_id",
        "results/r1,data/part,1,",
    ]


def test_usage_errors(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["extract", "data"])
    assert exc.value.code == 2
    root = _toy(tmp_path, {})
    code, out, err = _run(
        capsys, "extract", "toy", "--registry", root, "--data", tmp_path
    )
    assert code == 1 and out == ""
