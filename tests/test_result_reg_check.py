"""Tests for the registry validator, q8020-reg check and write, at spec 0.5.

Tests on real registries find their checkouts through Q8020_RESULT_REG and
QC4PDE_RESULT_REG, and fail when one is unset. The rest build a small 0.5
registry under tmp_path, which checks clean, and break one thing in it.
"""

import io
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest
import yaml

from q8020_cfd_metautil.result_reg import resolve
from q8020_cfd_metautil.result_reg.cards import load_tree
from q8020_cfd_metautil.result_reg.check import check
from q8020_cfd_metautil.result_reg.cli import main
from q8020_cfd_metautil.result_reg.vocab import GLOSSARY_END, GLOSSARY_START

LAST_03 = "ae7082b"  # the Q8020-CFD registry's last 0.3 commit
DESCRIPTION = "A toy description that is long enough to pass the fifty-char floor."
SECTIONS = {
    "registry": ["Summary", "Membership", "Vocabulary", "License and reuse", "Access"],
    "entry": ["Summary", "Access", "License and reuse", "Provenance"],
    "part": ["Summary"],
}


def _env(name: str) -> Path:
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"{name} is not set: it names a local checkout this test reads")
    return Path(value)


def _run(capsys, *argv: object) -> tuple[int, str]:
    code = main([str(a) for a in argv])
    return code, capsys.readouterr().out


def _body(kind: str, extra: str = "") -> str:
    parts = ["# Card", ""]
    for name in SECTIONS[kind]:
        parts += [f"## {name}", "", f"Text of {name.lower()}.", ""]
    return "\n".join(parts) + extra


def _card(path: Path, data: dict, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    head = yaml.safe_dump(data, sort_keys=False)
    path.write_text(f"---\n{head}---\n\n{body}", encoding="utf-8")


def _registry() -> dict:
    return {
        "registry": "0.5",
        "id": "toy",
        "title": "Toy registry",
        "url": "https://example.org/toy-reg",
        "license": "CC0-1.0",
        "contact": "https://example.org/toy-reg/issues",
        "description": DESCRIPTION,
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
            "esp": {
                "definition": "estimated success probability",
                "unit": "1",
                "datatype": "number",
                "ucum": "1",
            },
        },
    }


def _entry() -> dict:
    return {
        "id": "data",
        "kind": "data",
        "title": "Toy data",
        "url": "https://example.org/data",
        "access": "public",
        "license": "MIT",
        "description": DESCRIPTION,
        "runs": {"marker": "**/meta.json"},
        "terms": {
            "code_family": {"value": "hhl"},
            "qubits": {"from": [{"file": "meta.json", "path": "$.q"}]},
            "experiment_id": {"from": [{"file": "meta.json", "path": "$.id"}]},
        },
    }


def _part(pid: str, **more) -> dict:
    return {"part": "0.5", "id": pid, "title": f"Part {pid}", "scope": pid, **more}


def _toy(tmp_path: Path, edit=None) -> Path:
    """A 0.5 registry, edited by `edit(cards)` before it is written."""
    cards = {
        "registry.md": [_registry(), _body("registry")],
        "entries/data.md": [_entry(), _body("entry")],
        "entries/data/a.md": [_part("a"), _body("part")],
        "entries/data/b.md": [_part("b"), _body("part")],
    }
    if edit is not None:
        edit(cards)
    root = tmp_path / "reg"
    for rel, (data, body) in cards.items():
        _card(root / rel, data, body)
    (root / "README.md").write_text(
        "# Toy\n\n[registry.md](registry.md), [entries](entries/).\n",
        encoding="utf-8",
    )
    assert main(["write", str(root)]) in (0, 1)
    return root


def _lines(root: Path) -> tuple[list[str], list[str]]:
    report = check(root)
    return report.errors, report.warnings


def _archive(repo: Path, commit: str, dest: Path) -> Path:
    """Extract a commit of a git checkout into dest, reading only the repo."""
    blob = subprocess.run(
        ["git", "-C", str(repo), "archive", commit],
        check=True,
        capture_output=True,
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        tar.extractall(dest, filter="data")
    return dest


def _to_05(root: Path) -> None:
    """Move a 0.4 registry's version fields to 0.5 and drop retired fields."""
    for path in [root / "registry.md", *sorted((root / "entries").rglob("*.md"))]:
        text = path.read_text(encoding="utf-8")
        head, _, body = text[4:].partition("\n---\n")
        data = yaml.safe_load(head)
        for key in ("contents", "layout"):
            data.pop(key, None)
        if "registry" in data:
            data["registry"] = "0.5"
        if "part" in data:
            data["part"] = "0.5"
        _card(path, data, body.lstrip("\n"))


def test_toy_checks_clean(tmp_path, capsys):
    root = _toy(tmp_path)
    assert _lines(root) == ([], [])
    code, out = _run(capsys, "check", root)
    assert code == 0
    assert out.splitlines()[-1].startswith("OK: registry.md (spec 0.5)")


# R6 Retired fields


def test_r6_s1_contents_is_an_error_under_05(tmp_path, capsys):
    def edit(cards):
        cards["entries/data.md"][0]["contents"] = "What the repo holds."
        cards["entries/data/a.md"][0]["layout"] = {"runs": "one folder each"}

    root = _toy(tmp_path, edit)
    errors, _ = _lines(root)
    assert any(
        e.startswith("ERROR entries/data.md: contents") and "0.5" in e for e in errors
    )
    assert any(e.startswith("ERROR entries/data/a.md: layout") for e in errors)
    code, _ = _run(capsys, "check", root)
    assert code == 1


def test_r6_s2_contents_is_a_warning_under_04(tmp_path, capsys):
    def edit(cards):
        cards["registry.md"][0]["registry"] = "0.4"
        for rel in ("entries/data/a.md", "entries/data/b.md"):
            cards[rel][0]["part"] = "0.4"
        cards["entries/data.md"][0]["contents"] = "What the repo holds."
        cards["entries/data/a.md"][0]["contents"] = "What the part holds."

    root = _toy(tmp_path, edit)
    errors, warns = _lines(root)
    assert errors == []
    assert [w.split(":")[0] for w in warns] == [
        "WARN entries/data.md",
        "WARN entries/data/a.md",
    ]
    assert all("contents" in w for w in warns)
    code, _ = _run(capsys, "check", root)
    assert code == 0


def test_r6_older_part_under_05_registry(tmp_path):
    def edit(cards):
        cards["entries/data/a.md"][0]["part"] = "0.4"
        cards["entries/data/a.md"][0]["contents"] = "What the part holds."

    errors, warns = _lines(_toy(tmp_path, edit))
    assert any(e.startswith("ERROR entries/data/a.md: contents") for e in errors)
    assert any("part 0.4 under a 0.5 registry" in w for w in warns)


# R8 A wrong absent is rejected


def test_r8_absent_of_an_inherited_term_is_fine(tmp_path):
    def edit(cards):
        cards["entries/data/a.md"][0]["absent"] = ["experiment_id"]

    assert _lines(_toy(tmp_path, edit)) == ([], [])


def test_r8_s1_absent_not_inherited(tmp_path):
    def edit(cards):
        cards["entries/data/a.md"][0]["absent"] = ["no_such_term", "esp"]

    errors, _ = _lines(_toy(tmp_path, edit))
    mine = [e for e in errors if e.startswith("ERROR entries/data/a.md: absent")]
    assert any("no_such_term" in e for e in mine)
    # esp is defined above, but no card above locates it.
    assert any("esp" in e for e in mine)


def test_r8_s2_absent_and_located(tmp_path):
    def edit(cards):
        part = cards["entries/data/a.md"][0]
        part["absent"] = ["qubits"]
        part["terms"] = {"qubits": {"from": [{"file": "q.json", "path": "$.n"}]}}

    errors, _ = _lines(_toy(tmp_path, edit))
    assert any(
        e.startswith("ERROR entries/data/a.md: absent") and "qubits" in e
        for e in errors
    )


# R10 Body sections are enforced


def test_r10_s1_unknown_heading(tmp_path):
    def edit(cards):
        cards["entries/data/a.md"][1] += "\n## Notes\n\nA note.\n"

    errors, _ = _lines(_toy(tmp_path, edit))
    assert any(
        e.startswith("ERROR entries/data/a.md:") and "## Notes" in e for e in errors
    )


def test_r10_s2_out_of_order(tmp_path):
    def edit(cards):
        cards["entries/data.md"][1] = (
            "# Card\n\n## Access\n\nOpen.\n\n## Summary\n\nA card.\n\n"
            "## License and reuse\n\nAs stated.\n\n## Provenance\n\nOurs.\n"
        )

    errors, _ = _lines(_toy(tmp_path, edit))
    assert any(
        e.startswith("ERROR entries/data.md:") and "out of order" in e for e in errors
    )


def test_r10_s3_empty_required_section(tmp_path):
    def edit(cards):
        cards["entries/data.md"][1] = cards["entries/data.md"][1].replace(
            "Text of provenance.", ""
        )

    errors, _ = _lines(_toy(tmp_path, edit))
    assert any(
        e.startswith("ERROR entries/data.md:") and "Provenance" in e and "empty" in e
        for e in errors
    )


# R11 Term rules are enforced


def test_r11_s1_r25(tmp_path):
    def edit(cards):
        cards["entries/data/a.md"][0]["terms"] = {"esp": {"definition": "another"}}

    errors, _ = _lines(_toy(tmp_path, edit))
    assert any(
        e.startswith("ERROR entries/data/a.md: terms/esp") and "R25" in e
        for e in errors
    )


def test_r11_s2_integer_without_ucum(tmp_path):
    def edit(cards):
        cards["entries/data/a.md"][0]["terms"] = {
            "steps": {"definition": "time steps", "unit": "1", "datatype": "integer"}
        }

    errors, _ = _lines(_toy(tmp_path, edit))
    assert any("terms/steps" in e and "ucum" in e for e in errors)


def test_r11_other_term_rules(tmp_path):
    def edit(cards):
        cards["entries/data/a.md"][0]["terms"] = {
            "nounit": {"definition": "no unit or datatype"},
            "label": {
                "definition": "a name",
                "unit": "none",
                "datatype": "string",
                "ucum": "1",
            },
            "stranger": {"from": [{"file": "x.json", "path": "$.x"}]},
        }

    errors, _ = _lines(_toy(tmp_path, edit))
    joined = "\n".join(errors)
    assert re.search(r"terms/nounit: defined here without unit or datatype", joined)
    assert re.search(r"terms/label: datatype string takes no ucum", joined)
    assert re.search(r"terms/stranger: not defined on this card or above", joined)


def test_r11_s3_siblings_may_share_a_name(tmp_path):
    def edit(cards):
        for rel, text in (("entries/data/a.md", "one"), ("entries/data/b.md", "two")):
            cards[rel][0]["terms"] = {
                "cfl": {
                    "definition": f"Courant number, {text}",
                    "unit": "1",
                    "datatype": "number",
                    "ucum": "1",
                    "from": [{"file": "meta.json", "path": "$.cfl"}],
                }
            }

    assert _lines(_toy(tmp_path, edit)) == ([], [])


# R12 Field shapes are enforced


def test_r12_s1_short_description(tmp_path):
    def edit(cards):
        cards["entries/data.md"][0]["description"] = "x" * 49

    errors, _ = _lines(_toy(tmp_path, edit))
    assert any(e.startswith("ERROR entries/data.md: description") for e in errors)


def test_r12_long_description(tmp_path):
    def edit(cards):
        cards["entries/data.md"][0]["description"] = "x" * 5001

    errors, _ = _lines(_toy(tmp_path, edit))
    assert any(e.startswith("ERROR entries/data.md: description") for e in errors)


def test_r12_s2_lowercase_license_operator(tmp_path):
    def edit(cards):
        cards["entries/data.md"][0]["license"] = "MIT and Apache-2.0"

    errors, _ = _lines(_toy(tmp_path, edit))
    assert any(e.startswith("ERROR entries/data.md: license") for e in errors)


def test_r12_license_expressions_that_pass(tmp_path):
    def edit(cards):
        cards["entries/data.md"][0]["license"] = "(MIT OR Apache-2.0) AND CC-BY-4.0"

    assert _lines(_toy(tmp_path, edit))[0] == []


def test_r12_doi_with_prefix(tmp_path):
    def edit(cards):
        cards["entries/data.md"][0]["doi"] = "https://doi.org/10.1234/abc"

    errors, _ = _lines(_toy(tmp_path, edit))
    assert any(e.startswith("ERROR entries/data.md: doi") for e in errors)


def test_r12_s3_duplicate_key(tmp_path):
    root = _toy(tmp_path)
    path = root / "entries/data/a.md"
    path.write_text(
        "---\npart: '0.5'\nid: a\ntitle: Part a\nscope: a\nterms:\n"
        "  qubits: {from: [{file: q.json, path: $.n}]}\n"
        "  qubits: {from: [{file: q.json, path: $.m}]}\n---\n\n" + _body("part"),
        encoding="utf-8",
    )
    errors, _ = _lines(root)
    assert any(
        e.startswith("ERROR entries/data/a.md:")
        and "line 8" in e
        and "duplicate key 'qubits'" in e
        for e in errors
    )


# R13 The generated file is kept current


def test_r13_s1_hand_edited_vocabulary(tmp_path, capsys):
    root = _toy(tmp_path)
    vocab = root / "vocabulary.md"
    vocab.write_text(vocab.read_text(encoding="utf-8") + "\nA note.\n", "utf-8")
    errors, _ = _lines(root)
    assert any(e.startswith("ERROR vocabulary.md") for e in errors)
    code, _ = _run(capsys, "write", root)
    assert code == 0
    assert _lines(root) == ([], [])


def test_r13_s2_leftover_glossary_block(tmp_path, capsys):
    root = _toy(tmp_path)
    path = root / "registry.md"
    before = path.read_text(encoding="utf-8").rstrip("\n")
    after = "## Notes for nobody\n"
    block = f"{GLOSSARY_START}\n\n| term |\n|---|\n\n{GLOSSARY_END}"
    path.write_text(f"{before}\n\n{block}\n\n{after}", encoding="utf-8")
    errors, _ = _lines(root)
    assert any(e.startswith("ERROR registry.md") and "glossary" in e for e in errors)
    _run(capsys, "write", root)
    assert path.read_text(encoding="utf-8") == f"{before}\n\n{after}"
    assert not any("glossary" in e for e in _lines(root)[0])


# R14 Older registries still pass


def test_r14_s1_the_committed_03_state(tmp_path, capsys):
    root = _archive(_env("Q8020_RESULT_REG"), LAST_03, tmp_path / "reg")
    code, out = _run(capsys, "check", root)
    lines = out.splitlines()
    assert code == 0
    assert not any(line.startswith("ERROR") for line in lines)
    assert lines[-1].startswith("OK: registry.md (spec 0.3)")
    assert re.search(r"; 0 errors, [1-9]\d* warnings$", lines[-1])


# R15 Each card's field set, by links


def _fields(vocab: str, heading: str) -> list[str]:
    """The term lines of one `### Fields of ...` section."""
    m = re.search(rf"^### {re.escape(heading)}\n(.*?)(?=^##|\Z)", vocab, re.M | re.S)
    assert m, heading
    return [line for line in m.group(1).splitlines() if line.startswith("- ")]


def _mark(term: resolve.ResolvedTerm) -> str:
    if term.located == "value":
        return f"fixed value `{term.value}`"
    return "absent" if term.located == "absent" else "located"


def test_r15_toy_field_sets(tmp_path):
    def edit(cards):
        cards["entries/data/a.md"][0]["absent"] = ["experiment_id"]
        cards["entries/data/a.md"][0]["terms"] = {
            "cfl": {
                "definition": "Courant number",
                "unit": "1",
                "datatype": "number",
                "ucum": "1",
                "from": [{"file": "meta.json", "path": "$.cfl"}],
            }
        }

    root = _toy(tmp_path, edit)
    vocab = (root / "vocabulary.md").read_text(encoding="utf-8")
    assert "\n## Fields by card\n" in vocab
    assert "\nCard: [data](entries/data.md)\n" in vocab
    assert "\nCard: [data/a](entries/data/a.md)\n" in vocab
    assert _fields(vocab, "Fields of data") == [
        "- [`code_family`](#code_family): fixed value `hhl`",
        "- [`qubits`](#qubits): located",
        "- [`experiment_id`](#experiment_id): located",
    ]
    assert _fields(vocab, "Fields of data a") == [
        "- [`code_family`](#code_family): fixed value `hhl`",
        "- [`qubits`](#qubits): located",
        "- [`experiment_id`](#experiment_id): absent",
        "- [`cfl`](#data-a-cfl): located",
    ]
    assert "### data a: cfl" in vocab
    assert _lines(root) == ([], [])


def test_r15_field_sets_only_from_05(tmp_path):
    def edit(cards):
        cards["registry.md"][0]["registry"] = "0.4"
        for rel in ("entries/data/a.md", "entries/data/b.md"):
            cards[rel][0]["part"] = "0.4"

    root = _toy(tmp_path, edit)
    assert "Fields by card" not in (root / "vocabulary.md").read_text("utf-8")
    assert _lines(root) == ([], [])


@pytest.fixture
def reg05(tmp_path) -> Path:
    """The Q8020-CFD registry under test, moved to 0.5 and written."""
    src = _env("Q8020_RESULT_REG")
    root = tmp_path / "reg"
    shutil.copytree(src, root, ignore=shutil.ignore_patterns(".git"))
    if load_tree(root).registry.spec != "0.5":
        _to_05(root)
    assert main(["write", str(root)]) in (0, 1)
    return root


def test_r15_s1_delft(reg05):
    vocab = (reg05 / "vocabulary.md").read_text(encoding="utf-8")
    lines = _fields(vocab, "Fields of qcfd-lab-qlbm-hardware")
    names = [re.match(r"- \[`(\w+)`\]", line).group(1) for line in lines]
    assert sorted(names) == sorted(
        [
            "code_family",
            "case",
            "result_kind",
            "backend",
            "device_qubits",
            "qubits",
            "two_qubit_gates",
            "gate_target",
            "depth",
            "total_gates",
        ]
    )
    assert "- [`result_kind`](#result_kind): fixed value `estimate`" in lines


@pytest.mark.parametrize(
    "key",
    [
        "q8020-cfd-experiments/fvm-hhl-ibm-pubs",
        "q8020-cfd-experiments/burgers-hardware",
    ],
)
def test_r15_s2_parts_match_terms(reg05, key):
    tree = load_tree(reg05)
    vocab = (reg05 / "vocabulary.md").read_text(encoding="utf-8")
    lines = _fields(vocab, "Fields of " + key.replace("/", " "))
    terms = resolve.card_terms(tree, key)
    assert len(lines) == len(terms)
    for line, term in zip(lines, terms, strict=True):
        assert line.startswith(f"- [`{term.name}`](#")
        assert line.endswith(": " + _mark(term))
    # Every link in the field set resolves to a heading of vocabulary.md.
    assert not [e for e in check(reg05).errors if "vocabulary.md#" in e]


# R16 Links resolve


def test_r16_s1_broken_anchor(tmp_path):
    def edit(cards):
        cards["entries/data/a.md"][1] += (
            "\nSee [fields](../../vocabulary.md#fields-of-data-a) and "
            "[nothing](../../vocabulary.md#no-such-anchor).\n"
        )

    errors, _ = _lines(_toy(tmp_path, edit))
    mine = [e for e in errors if e.startswith("ERROR entries/data/a.md")]
    assert len(mine) == 1
    assert "../../vocabulary.md#no-such-anchor" in mine[0]


def test_r16_missing_file_and_code_spans(tmp_path):
    def edit(cards):
        cards["entries/data.md"][1] += (
            "\nSee [gone](data/gone.md), `[code](no.md)`, and\n\n"
            "```\n[fenced](no.md)\n```\n\nand [a\npart](data/a.md).\n"
        )

    errors, _ = _lines(_toy(tmp_path, edit))
    mine = [e for e in errors if e.startswith("ERROR entries/data.md")]
    assert len(mine) == 1
    assert "data/gone.md" in mine[0]


def test_r16_readme_and_vocabulary_links(tmp_path):
    root = _toy(tmp_path)
    (root / "README.md").write_text("[x](missing.md)\n", encoding="utf-8")
    errors, _ = _lines(root)
    assert any(e.startswith("ERROR README.md") and "missing.md" in e for e in errors)


def test_r16_s2_link_out_of_the_registry(tmp_path):
    def edit(cards):
        cards["entries/data.md"][1] += (
            "\nSee [GitHub](https://github.com/no/such#thing) and "
            "[mail](mailto:someone@example.org).\n"
        )

    assert _lines(_toy(tmp_path, edit)) == ([], [])


# R18 A card's body does not repeat its front matter


def test_r18_s1_restated_license(tmp_path):
    def edit(cards):
        cards["entries/data.md"][0]["license"] = "CC-BY-4.0"
        cards["entries/data.md"][1] = cards["entries/data.md"][1].replace(
            "Text of license and reuse.", "The data are CC-BY-4.0."
        )

    errors, warns = _lines(_toy(tmp_path, edit))
    assert errors == []
    assert warns == ["WARN entries/data.md: body restates license (License and reuse)"]


def test_r18_stats_numbers_dates_and_short_values(tmp_path):
    def edit(cards):
        entry = cards["entries/data.md"][0]
        entry["stats"] = {"runs": 2134, "experiments": 18, "counted": "2026-12-23"}
        entry["listed"] = "2026-12-24"
        cards["entries/data.md"][1] = (
            cards["entries/data.md"][1]
            .replace("Text of summary.", "It holds 2134 runs in 18 folders, not 21345.")
            .replace("Text of provenance.", "Listed on 2026-12-24.")
        )

    _, warns = _lines(_toy(tmp_path, edit))
    assert warns == [
        "WARN entries/data.md: body restates stats.runs (Summary)",
        "WARN entries/data.md: body restates listed (Provenance)",
    ]


def test_r18_ref_inside_a_url_is_not_restated(tmp_path):
    def edit(cards):
        entry = cards["entries/data.md"][0]
        entry["ref"] = "main"
        cards["entries/data.md"][1] = (
            cards["entries/data.md"][1]
            .replace(
                "Text of summary.",
                "See [the doc](https://example.com/docs/blob/main/doc.md) and\n"
                "https://example.com/docs/tree/main.",
            )
            .replace("Text of provenance.", "Read at `main`, its default branch.")
        )

    _, warns = _lines(_toy(tmp_path, edit))
    assert warns == ["WARN entries/data.md: body restates ref (Provenance)"]


def test_r18_url_inside_a_link_is_restated(tmp_path):
    def edit(cards):
        cards["entries/data.md"][1] = cards["entries/data.md"][1].replace(
            "Text of access.", "Open at [the repo](https://example.org/data)."
        )

    _, warns = _lines(_toy(tmp_path, edit))
    assert warns == ["WARN entries/data.md: body restates url (Access)"]


def test_r18_not_under_04(tmp_path):
    def edit(cards):
        cards["registry.md"][0]["registry"] = "0.4"
        for rel in ("entries/data/a.md", "entries/data/b.md"):
            cards[rel][0]["part"] = "0.4"
        cards["entries/data.md"][0]["license"] = "CC-BY-4.0"
        cards["entries/data.md"][1] = cards["entries/data.md"][1].replace(
            "Text of license and reuse.", "The data are CC-BY-4.0."
        )

    assert _lines(_toy(tmp_path, edit)) == ([], [])


# The registries this change must keep passing


def test_qc4pde_registry_checks_clean(capsys):
    code, out = _run(capsys, "check", _env("QC4PDE_RESULT_REG"))
    assert code == 0
    assert out.splitlines()[-1].endswith("; 0 errors, 0 warnings")


def test_q8020_registry_has_no_errors(capsys):
    code, out = _run(capsys, "check", _env("Q8020_RESULT_REG"))
    assert code == 0, out
