"""Tests for q8020-reg new-card (R5) and extract --summary --unannounced (R6).

The toy tests build a data repo, and where they need one a 0.6 registry,
under tmp_path. The real-data tests read the Delft repo from QLBM_HARDWARE
and the Q8020-CFD registry at 26849d7 from Q8020_RESULT_REG, migrated to 0.6
in a temp copy, and fail when a variable is unset. One test clones the Delft
repo from GitHub, and is skipped when GitHub cannot be reached.
"""

import io
import json
import os
import re
import subprocess
import tarfile
from pathlib import Path

import pytest
import yaml

from q8020_cfd_metautil.result_reg import newcard as nc
from q8020_cfd_metautil.result_reg.cards import split_card
from q8020_cfd_metautil.result_reg.cli import main
from q8020_cfd_metautil.result_reg.fields import parse_table
from q8020_cfd_metautil.result_reg.migrate import migrate

DESCRIPTION = "A toy description that is long enough to pass the fifty-char floor."
HEADER = "| field | meaning | unit | UCUM | type | where |\n|---|---|---|---|---|---|\n"
DELFT_URL = "https://github.com/QCFD-Lab/qlbm-hardware"
DELFT_REF = "eabe6bb"
DELFT_SCOPE = "qlbm-hardware-output/resource-estimates/*/reports"
DELFT_EXCLUDE = "qlbm-hardware-output/resource-estimates/v2/**"
DELFT_ENTRY = "qcfd-lab-qlbm-hardware"
LAST_05 = "26849d7"  # the Q8020-CFD registry's 0.5 commit
COMMENT_RE = re.compile(r"<!--(.*?)-->", re.S)


def _run(capsys, *argv: object) -> tuple[int, str, str]:
    code = main([str(a) for a in argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def _env(name: str) -> Path:
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"{name} is not set")
    return Path(value)


def _json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _git(cwd: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.org",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.org",
    }
    proc = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    return proc.stdout.strip()


def _reports(root: Path) -> Path:
    """A data repo of report files: three in study a, two in b, one in old."""
    for study, n in (("a", 3), ("b", 2), ("old", 1)):
        for i in range(n):
            doc = {
                "label": f"{study}{i}",
                "hardware": {"id": "dev", "num_qubits": 5 + i},
                "logical": {"depth": 10 * i, "ratio": 0.5, "ok": True},
                "gates": ["cx", "rz"],
                "when": "2026-12-25T10:00:00Z",
                "timing": {"scheduled_s": None if i == 0 else 1.5},
            }
            if study == "a":
                doc["extra"] = {"note": "only in a"}
            _json(root / "out" / study / "reports" / f"r{i}.json", doc)
        (root / "out" / study / "summary.csv").write_text("x\n1\n")
    return root


def _rows(text: str) -> dict[str, dict]:
    _, body = split_card(text)
    table = parse_table(body)
    assert table.found and table.problems == []
    return {r.name: r.__dict__ for r in table.rows}


def _counts(text: str) -> dict[str, str]:
    """The run count the draft's comment gives each field."""
    (comment,) = COMMENT_RE.findall(text)
    out = {}
    for line in comment.splitlines():
        m = re.fullmatch(r"([a-z0-9_]+) (\S+)", line.strip())
        if m:
            out[m.group(1)] = m.group(2)
    return out


def _draft(capsys, tmp_path: Path, *argv: object) -> tuple[int, str, str, str]:
    out = tmp_path / "draft.md"
    code, so, se = _run(capsys, "new-card", *argv, "--out", out)
    return code, so, se, out.read_text(encoding="utf-8") if out.is_file() else ""


def _registry(root: Path, entry_rows: list[str]) -> Path:
    """A 0.6 registry with one data entry, `data`, holding entry_rows."""
    sections = "".join(
        f"## {n}\n\nText.\n\n" for n in ("Summary", "Membership", "License and reuse")
    )
    reg = {
        "registry": "0.6",
        "id": "toy",
        "title": "Toy registry",
        "url": "https://example.org/toy-reg",
        "license": "CC0-1.0",
        "contact": "https://example.org/toy-reg/issues",
        "description": DESCRIPTION,
    }
    entry = {
        "id": "data",
        "kind": "data",
        "title": "Toy data",
        "url": "https://example.org/data",
        "access": "public",
        "license": "MIT",
        "contact": "https://example.org/data/issues",
        "description": DESCRIPTION,
        "runs": {"files": "out/*/reports/*.json"},
    }
    root.mkdir(parents=True)
    head = yaml.safe_dump(reg, sort_keys=False)
    (root / "registry.md").write_text(
        f"---\n{head}---\n\n# Toy\n\n{sections}## Access\n\nOpen.\n"
    )
    entry_body = "".join(
        f"## {n}\n\nText.\n\n"
        for n in ("Summary", "Access", "License and reuse", "Provenance")
    )
    table = HEADER + "".join(f"{r}\n" for r in entry_rows)
    head = yaml.safe_dump(entry, sort_keys=False)
    (root / "entries").mkdir()
    (root / "entries" / "data.md").write_text(
        f"---\n{head}---\n\n# Toy data\n\n{entry_body}## Fields\n\n{table}"
    )
    return root


# R5: the draft


def test_r5_draft_gives_one_row_per_field_with_type_and_todo(tmp_path, capsys):
    data = _reports(tmp_path / "data")
    code, out, err, text = _draft(
        capsys, tmp_path, "--data", data, "--scope", "out/*/reports",
        "--exclude", "out/old/**", "--entry", "toy-draft",
    )  # fmt: skip
    assert code == 0, err
    assert "5 runs" in out
    fm, _ = split_card(text)
    assert fm["runs"] == {"files": "out/*/reports/*.json", "exclude": ["out/old/**"]}
    assert fm["id"] == "toy-draft" and fm["kind"] == "data"
    # Its check record will say when it was checked and its runs.
    assert not re.search(r"^#?\s*(verified|stats):", text, re.M)
    rows = _rows(text)
    wheres = {n: r["where"] for n, r in rows.items()}
    assert wheres == {
        "label": "$.label",
        "id": "$.hardware.id",
        "num_qubits": "$.hardware.num_qubits",
        "depth": "$.logical.depth",
        "ratio": "$.logical.ratio",
        "ok": "$.logical.ok",
        "gates_items": "$.gates[*]",
        "when": "$.when",
        "scheduled_s": "$.timing.scheduled_s",
        "note": "$.extra.note",
    }
    types = {n: r["type"] for n, r in rows.items()}
    assert types["num_qubits"] == "integer" and types["ratio"] == "number"
    assert types["ok"] == "boolean" and types["when"] == "datetime"
    assert types["gates_items"] == "string" and types["label"] == "string"
    for name, row in rows.items():
        assert row["meaning"] == "TODO" and row["unit"] == "TODO", name
        assert row["ucum"] == ("TODO" if row["type"] in ("integer", "number") else "")
    counts = _counts(text)
    assert counts["label"] == "5/5" and counts["note"] == "3/5"
    assert counts["scheduled_s"] == "3/5"  # null in the first report of each


def test_r5_where_cells_are_code_spans_and_names_are_unique(tmp_path, capsys):
    data = tmp_path / "data"
    for i in range(2):
        _json(
            data / "runs" / f"r{i}.json",
            {
                "a": {"depth": 1, "op_counts": {"cx": 1}},
                "b": {"depth": 2, "op_counts": {"cx": 2}},
                "odd key": 3,
                "t1": {"0": 1.0, "1": 2.0},
            },
        )
    code, _, err, text = _draft(
        capsys, tmp_path, "--data", data, "--scope", "runs", "--entry", "x"
    )
    assert code == 0, err
    rows = _rows(text)
    assert {n: r["where"] for n, r in rows.items()} == {
        "a_depth": "$.a.depth",
        "a_op_counts_cx": "$.a.op_counts.cx",
        "b_depth": "$.b.depth",
        "b_op_counts_cx": "$.b.op_counts.cx",
        "odd_key": "$['odd key']",
        "t1_items": "$.t1[*]",  # a map by number is one field
    }
    assert "| `$.a.depth` |" in text


def test_r5_a_metautil_run_reads_its_rollup_not_the_fragments(tmp_path, capsys):
    data = tmp_path / "data"
    for rid in ("1a2b3c4d", "5e6f7a8b"):
        run = data / "results" / "s" / rid
        _json(
            run / f"q8020_metadata_{rid}.json",
            {"case": [{"name": "c"}], "analysis": [{"err": 0.1}]},
        )
        _json(run / "q8020_case_0.json", {"name": "c"})
        _json(run / f"q8020_sweep_analysis_{rid}_0.json", {"err": 0.1})
        _json(run / "u.json", {"q": 4})
    code, out, err, text = _draft(
        capsys, tmp_path, "--data", data, "--scope", "results/s", "--entry", "x"
    )
    assert code == 0, err
    fm, _ = split_card(text)
    assert fm["runs"] == {"marker": "results/s/**/q8020_metadata_*.json"}
    assert "2 runs" in out
    rows = _rows(text)
    assert [r["where"] for r in rows.values()] == [
        "q8020_metadata_*.json $.case[*].name",
        "q8020_metadata_*.json $.analysis[*].err",
        "u.json $.q",
    ]
    assert set(_counts(text).values()) == {"2/2"}


def test_r5_runs_rule_can_be_given(tmp_path, capsys):
    data = _reports(tmp_path / "data")
    code, out, err, text = _draft(
        capsys, tmp_path, "--data", data, "--scope", "out/a",
        "--runs-files", "reports/r0.json", "--entry", "x",
    )  # fmt: skip
    assert code == 0, err
    assert split_card(text)[0]["runs"] == {"files": "out/a/reports/r0.json"}
    assert "1 runs" in out


def test_r5_csv_runs_give_columns(tmp_path, capsys):
    data = tmp_path / "data"
    (data / "t").mkdir(parents=True)
    (data / "t" / "a.csv").write_text("depth, name\n3,x\n4,y\n")
    code, _, err, text = _draft(
        capsys, tmp_path, "--data", data, "--scope", "t", "--entry", "x"
    )
    assert code == 0, err
    rows = _rows(text)
    assert {n: (r["where"], r["type"]) for n, r in rows.items()} == {
        "depth": ("column depth", "integer"),
        "name": ("column name", "string"),
    }


def test_r5_never_overwrites(tmp_path, capsys):
    data = _reports(tmp_path / "data")
    out = tmp_path / "x.md"
    out.write_text("a card\n")
    code, _, err = _run(
        capsys, "new-card", "--data", data, "--entry", "x", "--out", out
    )
    assert code == 1 and "never overwrites" in err
    assert out.read_text() == "a card\n"


def test_r5_errors_are_reported(tmp_path, capsys):
    data = _reports(tmp_path / "data")
    for argv, says in (
        (["--scope", "nowhere", "--entry", "x"], "matches no folder"),
        (["--entry", "Bad_Id"], "an id is"),
        (["--test-set", "data/p"], "a test-set card needs --scope"),
        (["--runs-marker", "none.json", "--entry", "x"], "finds no run"),
    ):
        code, _, err = _run(
            capsys, "new-card", "--data", data, *argv, "--out", tmp_path / "o.md"
        )
        assert code == 1 and says in err, (argv, err)
    assert not (tmp_path / "o.md").exists()


def test_r5_local_checkout_gives_url_and_ref(tmp_path, capsys):
    data = _reports(tmp_path / "data")
    _git(data, "init", "-q")
    _git(data, "add", "-A")
    _git(data, "commit", "-q", "-m", "data")
    _git(data, "remote", "add", "origin", "git@github.com:org/toy-data.git")
    head = _git(data, "rev-parse", "HEAD")
    before = _git(data, "status", "--porcelain")
    code, _, err, text = _draft(
        capsys, tmp_path, "--data", data, "--scope", "out/*/reports", "--entry", "x"
    )
    assert code == 0, err
    fm, _ = split_card(text)
    assert fm["url"] == "https://github.com/org/toy-data"
    assert fm["ref"] == head
    assert f"at {head[:7]}" in text
    assert _git(data, "status", "--porcelain") == before == ""
    code, _, err = _run(
        capsys, "new-card", "--data", data, "--ref", "0000000",
        "--entry", "y", "--out", tmp_path / "y.md",
    )  # fmt: skip
    assert code == 1 and "not the checkout's HEAD" in err


def test_r5_url_is_cloned_and_the_clone_removed(tmp_path, capsys, monkeypatch):
    data = _reports(tmp_path / "data")
    _git(data, "init", "-q")
    _git(data, "add", "-A")
    _git(data, "commit", "-q", "-m", "data")
    head = _git(data, "rev-parse", "HEAD")
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setenv("TMPDIR", str(temp))
    monkeypatch.setattr("tempfile.tempdir", None)
    url = (data / ".git").as_uri()
    for ref in (head, head[:7], None):
        out = tmp_path / f"{ref}.md"
        argv = ["--ref", ref] if ref else []
        code, _, err = _run(
            capsys, "new-card", "--data", url, *argv,
            "--scope", "out/*/reports", "--entry", "x", "--out", out,
        )  # fmt: skip
        assert code == 0, (ref, err)
        fm, _ = split_card(out.read_text())
        assert fm["ref"] == head and fm["url"] == url.removesuffix(".git")
        assert len(_rows(out.read_text())) == 10
        assert list(temp.iterdir()) == [], "the clone is left behind"


def test_card_url_drops_credentials_and_git_suffix():
    assert nc.card_url("git@github.com:o/r.git") == "https://github.com/o/r"
    assert nc.card_url("https://x:tok@github.com/o/r.git/") == "https://github.com/o/r"
    assert nc.card_url("ssh://git@github.com/o/r") == "https://github.com/o/r"


# R5 test-set cards: every field of their runs


def test_r5_a_test_set_draft_lists_every_field_of_its_runs(tmp_path, capsys):
    data = _reports(tmp_path / "data")
    reg = _registry(
        tmp_path / "reg", ["| label | the run | none | | string | `$.label` |"]
    )
    code, out, err = _run(
        capsys, "new-card", "--data", data, "--scope", "out/b",
        "--test-set", "data/b", "--registry", reg,
    )  # fmt: skip
    assert code == 0, err
    path = reg / "entries" / "data" / "b.md"
    assert str(path) in out and "2 runs" in out
    text = path.read_text()
    assert text.startswith('---\ntest_set: "0.6"\nid: b\nscope: ["out/b"]\n')
    fm, _ = split_card(text)
    assert "parent" not in fm and "part" not in fm
    rows = _rows(text)
    # label is on the repo card too, and is still listed: nothing is inherited.
    assert list(rows) == [
        "label",
        "id",
        "num_qubits",
        "depth",
        "ratio",
        "ok",
        "gates_items",
        "when",
        "scheduled_s",
    ]
    assert all(r["where"] != "absent" for r in rows.values())
    assert _counts(text)["label"] == "2/2"


def test_r5_a_test_set_draft_leaves_a_closer_cards_runs(tmp_path, capsys):
    data = _reports(tmp_path / "data")
    reg = _registry(tmp_path / "reg", [])
    head = 'test_set: "0.6"\nid: a\ntitle: Study a\nscope: out/a\n'
    table = HEADER + "| label | the run | none | | string | `$.label` |\n"
    (reg / "entries" / "data").mkdir()
    (reg / "entries" / "data" / "a.md").write_text(
        f"---\n{head}---\n\n# A\n\n## Summary\n\nA.\n\n## Fields\n\n{table}"
    )
    code, out, err = _run(
        capsys, "new-card", "--data", data, "--scope", "out",
        "--test-set", "data/rest", "--registry", reg,
    )  # fmt: skip
    assert code == 0, err
    text = (reg / "entries" / "data" / "rest.md").read_text()
    assert "3 runs" in out  # out/b's two and out/old's one; out/a's are a's
    assert "note" not in _rows(text)  # only a's runs carry it


def test_r5_s2_a_draft_fails_check_naming_each_row(tmp_path, capsys):
    data = _reports(tmp_path / "data")
    reg = _registry(
        tmp_path / "reg", ["| label | the run | none | | string | $.label |"]
    )
    code, _, err = _run(capsys, "check", reg)
    assert code == 0, err
    code, _, err = _run(
        capsys, "new-card", "--data", data, "--scope", "out/*/reports",
        "--entry", "drafted", "--registry", reg,
    )  # fmt: skip
    assert code == 0, err
    rows = _rows((reg / "entries" / "drafted.md").read_text())
    code, out, _ = _run(capsys, "check", reg)
    assert code == 1
    todo = [ln for ln in out.splitlines() if "still to complete" in ln]
    assert len(todo) == len(rows) == 10
    for name in rows:
        assert any(
            ln.startswith("ERROR entries/drafted.md: ") and f"fields/{name}:" in ln
            for ln in todo
        ), name


# R6: fields no row reads


def test_r6_unannounced_lists_unread_paths_with_runs(tmp_path, capsys):
    data = _reports(tmp_path / "data")
    reg = _registry(
        tmp_path / "reg",
        [
            "| label | the run | none | | string | `$.label` |",
            "| logical | logical stats | none | | string | `$.logical` |",
        ],
    )
    code, out, err = _run(
        capsys, "extract", "data", "--registry", reg, "--data", data,
        "--summary", "--unannounced",
    )  # fmt: skip
    assert code == 0, err
    lines = [ln for ln in out.splitlines() if ln.startswith("UNANNOUNCED")]
    assert lines == [
        "UNANNOUNCED data $.hardware.id 6/6",
        "UNANNOUNCED data $.hardware.num_qubits 6/6",
        "UNANNOUNCED data $.gates[*] 6/6",
        "UNANNOUNCED data $.when 6/6",
        "UNANNOUNCED data $.extra.note 3/6",  # first found before scheduled_s
        "UNANNOUNCED data $.timing.scheduled_s 3/6",
    ]
    assert out.splitlines()[0] == "CARD data runs=6"


def test_r6_unannounced_needs_summary(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["extract", "x", "--data", str(tmp_path), "--unannounced"])
    assert exc.value.code == 2
    assert "--unannounced needs --summary" in capsys.readouterr().err


# Real data


def _archive(repo: Path, commit: str, dest: Path) -> Path:
    tar = subprocess.run(
        ["git", "-C", str(repo), "archive", commit], capture_output=True, check=True
    ).stdout
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
        tf.extractall(dest, filter="data")
    return dest


def _delft_draft(capsys, tmp_path: Path, data: object, *ref: str) -> tuple[str, str]:
    out = tmp_path / "qlbm-draft.md"
    code, so, err = _run(
        capsys, "new-card", "--data", data, *ref, "--scope", DELFT_SCOPE,
        "--exclude", DELFT_EXCLUDE, "--entry", "qlbm-draft", "--out", out,
    )  # fmt: skip
    assert code == 0, err
    return so, out.read_text()


def test_r5_s1_delft_draft(tmp_path, capsys):
    data = _env("QLBM_HARDWARE")
    before = _git(data, "status", "--porcelain")
    out, text = _delft_draft(capsys, tmp_path, data)
    assert "164 runs" in out
    fm, _ = split_card(text)
    assert fm["url"] == DELFT_URL and fm["ref"].startswith(DELFT_REF)
    rows = _rows(text)
    assert len(rows) == 190
    counts = _counts(text)
    assert set(counts) == set(rows)
    assert counts["scheduled_duration_s"] == "139/164"
    assert (
        rows["scheduled_duration_s"]["where"]
        == "$.transpiled_time.scheduled_duration_s"
    )
    assert _git(data, "status", "--porcelain") == before


def test_r5_s1_delft_draft_from_github(tmp_path, capsys):
    probe = subprocess.run(
        ["git", "ls-remote", DELFT_URL, "HEAD"], capture_output=True, timeout=60
    )
    if probe.returncode != 0:
        pytest.skip(f"GitHub not reachable: {probe.stderr.decode().strip()}")
    local = _env("QLBM_HARDWARE")
    _, text = _delft_draft(capsys, tmp_path, DELFT_URL + ".git", "--ref", DELFT_REF)
    (tmp_path / "local").mkdir()
    _, from_local = _delft_draft(capsys, tmp_path / "local", local)
    assert text == from_local


def test_r6_s1_delft_rows_are_not_unannounced(tmp_path, capsys):
    reg = _archive(_env("Q8020_RESULT_REG"), LAST_05, tmp_path / "reg")
    migrate(reg)
    data = _env("QLBM_HARDWARE")
    code, out, err = _run(
        capsys, "extract", DELFT_ENTRY, "--registry", reg, "--data", data,
        "--summary", "--unannounced",
    )  # fmt: skip
    assert code == 0, err
    code, terms, _ = _run(capsys, "terms", DELFT_ENTRY, "--registry", reg, "--json")
    read = {f["where"] for f in json.loads(terms) if f["where"].startswith("$")}
    assert len(read) == 8
    listed = {}
    for line in out.splitlines():
        if line.startswith("UNANNOUNCED"):
            _, card, path, runs = line.split(" ")
            assert card == DELFT_ENTRY
            listed[path] = runs
    assert not read & set(listed)
    assert len(listed) == 190 - len(read)
    assert listed["$.transpiled_time.scheduled_duration_s"] == "139/164"
