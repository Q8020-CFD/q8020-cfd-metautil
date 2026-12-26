"""Tests for q8020-reg check --data and --record, and the check-in record
that check reads without --data (R7 to R11).

The toy tests build a 0.6 registry and a git data repo under tmp_path; a
card whose url is that repo's file:// URL is cloned from it. The real-data
test reads the Q8020-CFD registry at 26849d7 from Q8020_RESULT_REG,
migrated to 0.6 in a temp copy, and the experiments checkout from
Q8020_EXPERIMENTS, failing when one is unset; it clones the Delft repo from
GitHub, and is skipped when GitHub cannot be reached.
"""

import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

import pytest
import yaml

from q8020_cfd_metautil.result_reg.cards import load_tree
from q8020_cfd_metautil.result_reg.cli import main
from q8020_cfd_metautil.result_reg.migrate import migrate
from q8020_cfd_metautil.result_reg.resolve import summarize

DESCRIPTION = "A toy description that is long enough to pass the fifty-char floor."
HEADER = "| field | meaning | unit | UCUM | type | where |\n|---|---|---|---|---|---|\n"
ENTRY_ROWS = [
    "| experiment_id | the run's id | none | | string | meta.json $.id |",
    "| qubits | logical circuit width | qubits | {qubit} | integer | meta.json $.q |",
    "| code_family | the method | none | | string | = hhl |",
]
PART_ROWS = ["| wall_s | wall time of the run | s | s | number | meta.json $.t.wall |"]
NOWHERE = "| lost | a value no run holds | none | | string | meta.json $.nowhere |"
NOTE_RE = re.compile(
    r"^NOTE data: data not reachable \((.+)\); fields not checked against the data$"
)
DATA_RE = re.compile(r"^DATA (\S+): checked (\S+Z) at ([0-9a-f]{7}), (\d+) runs$")
UTC_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
TOY_URL = "https://example.org/data"
UNREACHABLE = "https://127.0.0.1:9/no-such-repo"  # refused at once, no network
LAST_05 = "26849d7"  # the Q8020-CFD registry's 0.5 commit
DELFT_URL = "https://github.com/QCFD-Lab/qlbm-hardware"
DELFT_ENTRY = "qcfd-lab-qlbm-hardware"
EXPERIMENTS_ENTRY = "q8020-cfd-experiments"


def _env(name: str) -> Path:
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"{name} is not set: it names a local checkout this test reads")
    return Path(value)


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


def _serve(monkeypatch, repo: Path) -> None:
    """Have git fetch the toy card's https url from a local repo."""
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.{repo.as_uri()}.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", TOY_URL)


def _json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _data(root: Path) -> Path:
    """A git data repo of three runs, two in a/ and one in b/; a/r1 alone
    records its wall time."""
    _json(root / "a" / "r1" / "meta.json", {"id": "r1", "q": 4, "t": {"wall": 2.5}})
    _json(root / "a" / "r2" / "meta.json", {"id": "r2", "q": 5})
    _json(root / "b" / "r3" / "meta.json", {"id": "r3", "q": 6})
    root.joinpath("README.md").write_text("Toy data.\n")
    _git(root.parent, "init", "-q", "-b", "main", root.name)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "three runs")
    return root


def _table(rows: list[str]) -> str:
    return HEADER + "".join(f"{r}\n" for r in rows)


def _body(sections: list[str], fields: str | None = None) -> str:
    out = ["# Card", ""]
    for name in sections:
        out += [f"## {name}", "", f"Text of {name.lower()}.", ""]
    if fields is not None:
        out += ["## Fields", "", fields]
    return "\n".join(out)


def _card(path: Path, data: dict, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    head = yaml.safe_dump(data, sort_keys=False)
    path.write_text(f"---\n{head}---\n\n{body}", encoding="utf-8")


def _toy(
    tmp_path: Path,
    url: str = TOY_URL,
    ref: str | None = None,
    part_rows: list[str] | None = None,
) -> Path:
    """A 0.6 registry: repo card `data` (marker meta.json) and its test-set
    cards `a` (scope a) and `b` (scope b), each listing every field of its
    runs; `part_rows` are a's rows beyond the repo's common ones."""
    root = tmp_path / "reg"
    registry = {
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
        "url": url,
        "access": "public",
        "license": "MIT",
        "description": DESCRIPTION,
        "runs": {"marker": "**/meta.json"},
    }
    if ref is not None:
        entry["ref"] = ref
    sections = ["Summary", "Access", "License and reuse", "Provenance"]
    reg_sections = ["Summary", "Membership", "License and reuse", "Access"]
    _card(root / "registry.md", registry, _body(reg_sections))
    _card(root / "entries" / "data.md", entry, _body(sections))
    rows = PART_ROWS if part_rows is None else part_rows
    _set(root, "a", [*ENTRY_ROWS, *rows])
    _set(root, "b", ENTRY_ROWS)
    (root / "README.md").write_text("# Toy\n\n[registry](registry.md)\n")
    return root


def _set(root: Path, set_id: str, rows: list[str]) -> None:
    _card(
        root / "entries" / "data" / f"{set_id}.md",
        {"test_set": "0.6", "id": set_id, "title": f"Set {set_id}", "scope": set_id},
        _body(["Summary"], _table(rows)),
    )


def _run(capsys, *argv: object) -> tuple[int, list[str]]:
    code = main([str(a) for a in argv])
    out = capsys.readouterr()
    return code, (out.out + out.err).splitlines()


def _sidecar(reg: Path, entry: str = "data") -> dict:
    return yaml.safe_load((reg / "checks" / f"{entry}.yaml").read_text())


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _matching(lines: list[str], pattern: re.Pattern) -> list[re.Match]:
    return [m for m in map(pattern.match, lines) if m]


# R7 A row no run gives a value for


def test_r7_s1_a_row_no_run_gives_a_value_for_is_an_error(tmp_path, capsys):
    data = _data(tmp_path / "data")
    reg = _toy(tmp_path, part_rows=[*PART_ROWS, NOWHERE])
    code, lines = _run(capsys, "check", reg, "--data", f"data={data}")
    assert code == 1, lines
    errors = [ln for ln in lines if ln.startswith("ERROR")]
    assert len(errors) == 1, lines
    assert "entries/data/a.md" in errors[0] and "fields/lost" in errors[0]
    assert "0/2 runs" in errors[0]


def test_r7_a_card_whose_rows_all_find_a_value_passes(tmp_path, capsys):
    data = _data(tmp_path / "data")
    reg = _toy(tmp_path)
    code, lines = _run(capsys, "check", reg, "--data", f"data={data}")
    assert code == 0, lines
    assert lines[-1].endswith("; 0 errors, 0 warnings"), lines
    assert not [ln for ln in lines if ln.startswith(("ERROR", "WARN"))]


def test_r7_a_row_is_judged_over_its_own_cards_runs(tmp_path, capsys):
    data = _data(tmp_path / "data")
    reg = _toy(tmp_path)
    card = reg / "entries" / "data" / "b.md"
    card.write_text(card.read_text().replace("meta.json $.q", "meta.json $.nope"))
    code, lines = _run(capsys, "check", reg, "--data", f"data={data}")
    assert code == 1
    errors = [ln for ln in lines if ln.startswith("ERROR")]
    assert errors == [
        "ERROR entries/data/b.md: fields/qubits: no run of data/b gives it a value "
        "(0/1 runs)"
    ], lines


def test_r7_a_card_error_stops_its_data_check(tmp_path, capsys):
    data = _data(tmp_path / "data")
    reg = _toy(tmp_path, part_rows=["| wall_s | wall | s | s | number | $.t[ |"])
    code, lines = _run(capsys, "check", reg, "--data", f"data={data}")
    assert code == 1
    assert any(ln.startswith("ERROR data: data not checked: ") for ln in lines), lines
    assert not _matching(lines, DATA_RE)


# R8 Data that cannot be reached


def test_r8_s1_data_not_reached_is_a_note(tmp_path, capsys):
    reg = _toy(tmp_path, url=UNREACHABLE)
    code, lines = _run(capsys, "check", reg, "--data")
    assert code == 0, lines
    (note,) = _matching(lines, NOTE_RE)
    assert note.group(1)
    assert not [ln for ln in lines if ln.startswith(("ERROR", "WARN"))], lines


def test_r8_a_named_folder_that_is_not_there_is_an_error(tmp_path, capsys):
    reg = _toy(tmp_path)
    code, lines = _run(capsys, "check", reg, "--data", f"data={tmp_path / 'nope'}")
    assert code == 1
    assert any(ln.startswith("ERROR data: --data ") for ln in lines), lines


# R9 Where the data comes from


def test_r9_a_named_checkout_is_read_and_left_as_it_was(tmp_path, capsys):
    data = _data(tmp_path / "data")
    head = _git(data, "rev-parse", "HEAD")
    reg = _toy(tmp_path, url=UNREACHABLE)
    code, lines = _run(capsys, "check", reg, "--data", f"data={data}", "--record")
    assert code == 0, lines
    (m,) = _matching(lines, DATA_RE)
    assert (m.group(1), m.group(3), m.group(4)) == ("data", head[:7], "3")
    assert _git(data, "status", "--porcelain", "--ignored") == ""
    assert _sidecar(reg)["data"]["commit"] == head


def test_r9_a_folder_with_no_git_is_checked_without_a_commit(tmp_path, capsys):
    data = _data(tmp_path / "data")
    plain = tmp_path / "plain"
    subprocess.run(["cp", "-R", str(data), str(plain)], check=True)
    subprocess.run(["rm", "-rf", str(plain / ".git")], check=True)
    reg = _toy(tmp_path)
    code, lines = _run(capsys, "check", reg, "--data", f"data={plain}", "--record")
    assert code == 0, lines
    assert "DATA data: checked " in "\n".join(lines)
    assert " at no git commit, 3 runs" in "\n".join(lines)
    assert _sidecar(reg)["data"]["commit"] is None


def test_r9_unnamed_data_is_cloned_at_its_ref_and_removed(
    tmp_path, capsys, monkeypatch
):
    data = _data(tmp_path / "data")
    first = _git(data, "rev-parse", "HEAD")
    _json(data / "b" / "r4" / "meta.json", {"id": "r4", "q": 7})
    _git(data, "add", "-A")
    _git(data, "commit", "-q", "-m", "a fourth run")
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    _serve(monkeypatch, data)
    reg = _toy(tmp_path, ref=first[:7])
    code, lines = _run(capsys, "check", reg, "--data", "--record")
    assert code == 0, lines
    (m,) = _matching(lines, DATA_RE)
    assert (m.group(3), m.group(4)) == (first[:7], "3")
    assert list(temp.iterdir()) == []
    rec = _sidecar(reg)["data"]
    assert rec == {
        "url": TOY_URL,
        "ref": first[:7],
        "commit": first,
        "reached": True,
    }


def test_r9_a_named_checkout_wins_over_the_url(tmp_path, capsys):
    data = _data(tmp_path / "data")
    reg = _toy(tmp_path, url=UNREACHABLE)
    code, lines = _run(capsys, "check", reg, "--data", f"data={data}")
    assert code == 0, lines
    assert _matching(lines, DATA_RE) and not _matching(lines, NOTE_RE)


def _archive(repo: Path, commit: str, dest: Path) -> Path:
    proc = subprocess.run(
        ["git", "-C", str(repo), "archive", commit], capture_output=True, check=True
    )
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(proc.stdout)) as tar:
        tar.extractall(dest, filter="data")
    return dest


def test_r9_s1_experiments_named_and_delft_cloned(tmp_path, capsys, monkeypatch):
    experiments = _env("Q8020_EXPERIMENTS")
    reg = _archive(_env("Q8020_RESULT_REG"), LAST_05, tmp_path / "reg")
    probe = subprocess.run(
        ["git", "ls-remote", DELFT_URL, "HEAD"], capture_output=True, timeout=60
    )
    if probe.returncode != 0:
        pytest.skip(f"GitHub not reachable: {probe.stderr.decode().strip()}")
    migrate(reg)
    status = _git(experiments, "status", "--porcelain")
    head = _git(experiments, "rev-parse", "HEAD")
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    code, lines = _run(
        capsys, "check", reg, "--data", f"{EXPERIMENTS_ENTRY}={experiments}"
    )
    # Migrated whole, the burgers and fvm-euler-1d-solver test-set cards keep
    # rows the 0.5 repo card gave them that none of their own runs carry: R7
    # errors, the cards' to fix. Nothing else is found.
    errors = [ln for ln in lines if ln.startswith("ERROR")]
    sets = {ln.split(": ")[0].removeprefix("ERROR ") for ln in errors}
    assert sets == {
        f"entries/{EXPERIMENTS_ENTRY}/burgers.md",
        f"entries/{EXPERIMENTS_ENTRY}/fvm-euler-1d-solver.md",
    }, lines
    assert all("gives it a value (0/" in ln for ln in errors), lines
    assert code == 1 and lines[-1].endswith(" errors, 0 warnings"), lines
    found = {m.group(1): m for m in _matching(lines, DATA_RE)}
    assert found[EXPERIMENTS_ENTRY].group(3) == head[:7]
    assert found[DELFT_ENTRY].group(3) == "eabe6bb"
    assert found[DELFT_ENTRY].group(4) == "164"
    assert _git(experiments, "status", "--porcelain") == status
    assert list(temp.iterdir()) == []


# R10 The check-in record


def test_r10_the_record_holds_the_check(tmp_path, capsys):
    data = _data(tmp_path / "data")
    head = _git(data, "rev-parse", "HEAD")
    reg = _toy(tmp_path, ref="main")
    code, lines = _run(capsys, "check", reg, "--data", f"data={data}", "--record")
    assert code == 0, lines
    path = reg / "checks" / "data.yaml"
    text = path.read_text(encoding="utf-8")
    assert "{" not in text and "[" not in text  # block style
    rec = yaml.safe_load(text)
    assert list(rec) == ["checked_utc", "data", "runs", "cards"]
    assert UTC_RE.fullmatch(str(rec["checked_utc"]))
    (m,) = _matching(lines, DATA_RE)
    assert m.group(2) == rec["checked_utc"]
    assert rec["data"] == {
        "url": TOY_URL,
        "ref": "main",
        "commit": head,
        "reached": True,
    }
    assert rec["runs"] == 3
    summary = summarize(load_tree(reg), "data", data)
    assert [c.key for c in summary.cards] == ["data", "data/a", "data/b"]
    assert rec["cards"] == {
        c.key: {"sha256": _sha(reg / "entries" / f"{c.key}.md")} for c in summary.cards
    }
    assert len(text.splitlines()) == 14


def test_r10_a_record_is_written_even_when_a_row_finds_nothing(tmp_path, capsys):
    data = _data(tmp_path / "data")
    reg = _toy(tmp_path, part_rows=[*PART_ROWS, NOWHERE])
    code, _ = _run(capsys, "check", reg, "--data", f"data={data}", "--record")
    assert code == 1
    rec = _sidecar(reg)
    assert rec["runs"] == 3
    assert rec["cards"]["data/a"] == {"sha256": _sha(reg / "entries/data/a.md")}


def test_r10_s2_not_reached_is_recorded_with_its_reason(tmp_path, capsys):
    reg = _toy(tmp_path, url=UNREACHABLE, ref="main")
    code, lines = _run(capsys, "check", reg, "--data", "--record")
    assert code == 0, lines
    (note,) = _matching(lines, NOTE_RE)
    rec = _sidecar(reg)
    assert list(rec) == ["checked_utc", "data", "cards"]
    assert rec["data"] == {
        "url": UNREACHABLE,
        "ref": "main",
        "reached": False,
        "reason": note.group(1),
    }
    assert rec["cards"] == {
        "data": {"sha256": _sha(reg / "entries" / "data.md")},
        "data/a": {"sha256": _sha(reg / "entries" / "data" / "a.md")},
        "data/b": {"sha256": _sha(reg / "entries" / "data" / "b.md")},
    }


def test_r10_no_record_without_record(tmp_path, capsys):
    data = _data(tmp_path / "data")
    reg = _toy(tmp_path)
    _run(capsys, "check", reg, "--data", f"data={data}")
    assert not (reg / "checks" / "data.yaml").exists()


# R11 CI reads the record


def test_r11_check_reports_the_record(tmp_path, capsys):
    data = _data(tmp_path / "data")
    reg = _toy(tmp_path)
    _run(capsys, "check", reg, "--data", f"data={data}", "--record")
    rec = _sidecar(reg)
    code, lines = _run(capsys, "check", reg)
    assert code == 0, lines
    (m,) = _matching(lines, DATA_RE)
    assert m.group(2) == rec["checked_utc"]
    assert (m.group(3), m.group(4)) == (rec["data"]["commit"][:7], "3")
    assert lines[-1].endswith("; 0 errors, 0 warnings"), lines


def test_r11_s1_a_card_edited_after_its_check_is_stale(tmp_path, capsys):
    data = _data(tmp_path / "data")
    reg = _toy(tmp_path)
    _run(capsys, "check", reg, "--data", f"data={data}", "--record")
    when = _sidecar(reg)["checked_utc"]
    part = reg / "entries" / "data" / "a.md"
    part.write_text(part.read_text() + "\nEdited.\n")
    code, lines = _run(capsys, "check", reg)
    assert code == 0, lines
    warns = [ln for ln in lines if ln.startswith("WARN")]
    assert warns == [f"WARN data/a: data check stale, card changed since {when}"]


def test_r11_a_card_added_after_the_check_is_stale(tmp_path, capsys):
    data = _data(tmp_path / "data")
    reg = _toy(tmp_path)
    _run(capsys, "check", reg, "--data", f"data={data}", "--record")
    when = _sidecar(reg)["checked_utc"]
    _card(
        reg / "entries" / "data" / "c.md",
        {"test_set": "0.6", "id": "c", "title": "Set c", "scope": "b"},
        _body(["Summary"], _table(["| x | an x | none | | string | = 1 |"])),
    )
    code, lines = _run(capsys, "check", reg)
    warns = [ln for ln in lines if ln.startswith("WARN")]
    assert warns == [f"WARN data/c: data check stale, card added since {when}"]


def test_r11_a_missing_record_is_warned(tmp_path, capsys):
    reg = _toy(tmp_path)
    code, lines = _run(capsys, "check", reg)
    assert code == 0
    assert [ln for ln in lines if ln.startswith("WARN")] == [
        "WARN data: no check record"
    ]


def test_r11_a_record_of_data_not_reached_is_reported(tmp_path, capsys):
    reg = _toy(tmp_path, url=UNREACHABLE)
    _run(capsys, "check", reg, "--data", "--record")
    rec = _sidecar(reg)
    code, lines = _run(capsys, "check", reg)
    assert code == 0, lines
    want = (
        f"DATA data: checked {rec['checked_utc']}, data not reachable "
        f"({rec['data']['reason']})"
    )
    assert want in lines, lines
    assert lines[-1].endswith("; 0 errors, 0 warnings"), lines


def test_r11_an_unreadable_record_is_an_error(tmp_path, capsys):
    reg = _toy(tmp_path)
    (reg / "checks").mkdir()
    (reg / "checks" / "data.yaml").write_text("cards: [\n")
    code, lines = _run(capsys, "check", reg)
    assert code == 1
    assert any(ln.startswith("ERROR checks/data.yaml: ") for ln in lines)


def test_r11_a_record_without_its_entry_is_warned(tmp_path, capsys):
    data = _data(tmp_path / "data")
    reg = _toy(tmp_path)
    _run(capsys, "check", reg, "--data", f"data={data}", "--record")
    side = reg / "checks" / "data.yaml"
    side.rename(reg / "checks" / "gone.yaml")
    code, lines = _run(capsys, "check", reg)
    warns = [ln for ln in lines if ln.startswith("WARN")]
    assert "WARN checks/gone.yaml: no data entry gone" in warns
    assert "WARN data: no check record" in warns


# The command line


def test_cli_record_needs_data(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["check", str(_toy(tmp_path)), "--record"])
    assert exc.value.code == 2


def test_cli_data_names_an_entry_that_is_not_there(tmp_path, capsys):
    reg = _toy(tmp_path)
    code, lines = _run(capsys, "check", reg, "--data", f"nope={tmp_path}")
    assert code == 2
    assert any("nope" in ln for ln in lines), lines


def test_cli_data_before_dir_reads_the_dir(tmp_path, capsys, monkeypatch):
    data = _data(tmp_path / "data")
    reg = _toy(tmp_path)
    code, lines = _run(capsys, "check", "--data", reg, "--data", f"data={data}")
    assert code == 0, lines
    assert _matching(lines, DATA_RE)


def test_cli_data_needs_a_06_registry(tmp_path, capsys):
    reg = _toy(tmp_path)
    head = reg / "registry.md"
    head.write_text(head.read_text().replace('registry: "0.6"', 'registry: "0.5"'))
    head.write_text(head.read_text().replace("registry: '0.6'", "registry: '0.5'"))
    code, lines = _run(capsys, "check", reg, "--data")
    assert code == 1
    assert any(
        ln.startswith("ERROR registry.md: check --data reads a 0.6 registry")
        for ln in lines
    ), lines


def test_r11_a_record_left_in_entries_is_warned(tmp_path, capsys):
    data = _data(tmp_path / "data")
    reg = _toy(tmp_path)
    _run(capsys, "check", reg, "--data", f"data={data}", "--record")
    (reg / "checks" / "data.yaml").rename(reg / "entries" / "data.check.yaml")
    code, lines = _run(capsys, "check", reg)
    warns = [ln for ln in lines if ln.startswith("WARN")]
    want = "WARN entries/data.check.yaml: a check record belongs in checks/data.yaml"
    assert want in warns, lines
    assert "WARN data: no check record" in warns
