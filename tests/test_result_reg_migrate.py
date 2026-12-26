"""Tests for q8020-reg migrate: a 0.5 result registry made 0.6 in place (R4).

The toy tests write a small 0.5 registry under tmp_path as card texts, so
that what migrate must keep can be compared line by line. The real-data
test takes the Q8020-CFD registry at 26849d7 from Q8020_RESULT_REG with
`git archive`, and fails when that variable is unset.
"""

import io
import os
import re
import subprocess
import tarfile
from dataclasses import replace
from pathlib import Path

import pytest

from q8020_cfd_metautil.result_reg import migrate
from q8020_cfd_metautil.result_reg.cards import load_tree, split_card
from q8020_cfd_metautil.result_reg.check import check
from q8020_cfd_metautil.result_reg.cli import main
from q8020_cfd_metautil.result_reg.fields import parse_table
from q8020_cfd_metautil.result_reg.resolve import card_fields, runs_rule

LAST_05 = "26849d7"  # the Q8020-CFD registry's 0.5 commit
VOCAB_LINK_RE = re.compile(r"\]\((?:\.\./)*vocabulary\.md")
DESCRIPTION = "A toy description that is long enough to pass the fifty-char floor."

REGISTRY = f"""\
---
registry: "0.5"
id: toy
title: Toy registry
url: https://example.org/toy-reg
license: CC0-1.0
contact: https://example.org/toy-reg/issues
description: {DESCRIPTION}
# the shared vocabulary
terms:
  experiment_id:
    definition: the run's id
    unit: none
    datatype: string
  qubits:
    definition: logical circuit width,
      before transpilation
    unit: qubits
    datatype: integer
    ucum: "{{qubit}}"
  code_family:
    definition: the method
    unit: none
    datatype: string
  depth:
    definition: depth of the circuit
    unit: layers
    datatype: number
    ucum: "{{layer}}"
keywords: [toy, test]
---

# Toy registry

## Summary

The toy registry. Its vocabulary is above.

## Membership

Join by pull request.

## Vocabulary

The terms above hold for every card. [vocabulary.md](vocabulary.md) lists
them, and gives each card its field set.

## License and reuse

The cards' license is above.

## Access

Public.
"""

ENTRY = f"""\
---
id: data
kind: data
title: Toy data
url: https://example.org/data
access: public
license: MIT
description: {DESCRIPTION}
runs:
  marker: "**/meta.json"
terms:
  code_family: {{value: hhl}}
  experiment_id: {{from: [{{file: meta.json, path: $.id}}]}}
  qubits:
    from:
      - {{file: meta.json, path: $.q}}
  depth:
    from:
      - {{file: "stats_*.csv", column: " depth", where: {{target: heron}},
          reduce: max}}
  speed:
    definition: how fast | it ran
    unit: m/s
    datatype: number
    ucum: m/s
    from: [{{file: meta.json, path: "$.speed"}}]
listed: 2026-12-01
---

# Toy data

## Summary

The toy data set.

## Access

Clone it. Its terms are listed in
[vocabulary.md](../vocabulary.md#fields-of-data). Ask us for more.

## License and reuse

MIT.

## Provenance

Made for a test.

## Terms

The [field set of this card](../vocabulary.md#fields-of-data) lists the
terms it locates. `qubits` is the width before transpilation. See
[Access](#access).

## Related

Nothing.
"""

PART_A = """\
---
part: "0.5"
id: a
title: Part a
scope: a
terms:
  qubits:
    from:
      - {file: meta.json, path: $.width}
  code_family: {value: hhl}
absent: [experiment_id]
---

# Part a

## Summary

Part a overrides qubits, restates code_family and drops experiment_id.

## Terms

The [field set of this part](../../vocabulary.md#fields-of-data-a)
lists the terms it locates.

- `qubits` is read from `$.width`.
"""

PART_B = """\
---
part: "0.5"
id: b
title: Part b
scope: a/b
parent: a
---

# Part b

## Summary

Part b sits under part a and changes nothing.
"""

PART_C = """\
---
part: '0.5'
id: c
title: Part c
scope: c
terms:
  code_family: {value: sqls}
---

# Part c

## Summary

Part c fixes another method.

## Structure

Flat.

## Quality and known issues

None known.
"""

README = """\
# Toy

The toy registry.

- [registry.md](registry.md): the registry's card.
- [vocabulary.md](vocabulary.md): generated from the cards; every term,
  and each card's field set.
- [entries/](entries/): the cards.
"""

TOY = {
    "registry.md": REGISTRY,
    "entries/data.md": ENTRY,
    "entries/data/a.md": PART_A,
    "entries/data/b.md": PART_B,
    "entries/data/c.md": PART_C,
    "README.md": README,
}


def _env(name: str) -> Path:
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"{name} is not set: it names a local checkout this test reads")
    return Path(value)


def _run(capsys, *argv: object) -> tuple[int, str]:
    code = main([str(a) for a in argv])
    return code, capsys.readouterr().out


def _toy(tmp_path: Path, parts: bool = True, **edits: str) -> Path:
    """The toy 0.5 registry with its vocabulary.md written; it checks clean.

    Without `parts` the entry has no parts.
    """
    root = tmp_path / "reg"
    cards = {**TOY, **edits}
    if not parts:
        cards = {k: v for k, v in cards.items() if not k.startswith("entries/data/")}
    for rel, text in cards.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    assert main(["write", str(root)]) == 0
    report = check(root)
    assert (report.errors, report.warnings) == ([], [])
    return root


def _files(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _fields(root: Path) -> dict[str, list[tuple]]:
    """Every data card's fields as terms gives them, order aside."""
    tree = load_tree(root)
    out = {}
    for card in tree.cards()[1:]:
        if card.kind == "entry" and card.data.get("kind") not in ("data", "both"):
            continue
        rows = [
            (
                f.name,
                f.meaning,
                f.unit,
                f.ucum,
                f.type,
                f.where,
                f.located,
                f.value,
            )
            for f in card_fields(tree, card.key)
        ]
        out[card.key] = sorted(rows)
    return out


def _rows(path: Path) -> dict[str, tuple]:
    _, body = split_card(path.read_text(encoding="utf-8"))
    table = parse_table(body)
    assert table.found and not table.problems, table.problems
    return {r.name: (r.meaning, r.unit, r.ucum, r.type, r.where) for r in table.rows}


def _archive(repo: Path, commit: str, dest: Path) -> Path:
    blob = subprocess.run(
        ["git", "-C", str(repo), "archive", commit],
        check=True,
        capture_output=True,
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        tar.extractall(dest, filter="data")
    return dest


# R4: the registry holds no fields


def test_r4_registry_loses_terms_vocabulary_and_its_links(tmp_path, capsys):
    root = _toy(tmp_path)
    code, out = _run(capsys, "migrate", root)
    assert code == 0, out
    assert not (root / "vocabulary.md").exists()
    text = (root / "registry.md").read_text(encoding="utf-8")
    data, body = split_card(text)
    assert data["registry"] == "0.6"
    assert "terms" not in data
    assert "## Vocabulary" not in body
    assert "vocabulary.md" not in body
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "vocabulary.md" not in readme
    assert "- [registry.md](registry.md): the registry's card.\n" in readme
    assert "- [entries/](entries/): the cards.\n" in readme
    assert out.splitlines()[-1].startswith("OK: registry.md (spec 0.6)")
    assert out.splitlines()[-1].endswith("; 0 errors, 0 warnings")


def test_r4_other_content_is_unchanged(tmp_path, capsys):
    root = _toy(tmp_path)
    before = _files(root)
    assert _run(capsys, "migrate", root)[0] == 0
    after = _files(root)
    # The registry card: only its version line, terms and Vocabulary go.
    old = before["registry.md"]
    head = old[: old.index("terms:\n")].replace('"0.5"', '"0.6"')
    head = head.replace("# the shared vocabulary\n", "")
    tail = old[old.index("keywords:") :]
    vocab = tail[tail.index("## Vocabulary") : tail.index("## License")]
    assert after["registry.md"] == head + tail.replace(vocab, "")
    # A card's other front matter lines and other sections, as they were.
    new = after["entries/data.md"]
    for line in ENTRY.split("terms:\n")[0].splitlines():
        assert line + "\n" in new
    assert "listed: 2026-12-01\n---\n" in new
    assert "## Access\n\nClone it. Ask us for more.\n\n## License" in new
    for section in ("Summary", "License and reuse", "Provenance"):
        piece = ENTRY[ENTRY.index(f"## {section}") :].split("\n## ")[0]
        assert piece in new
    assert new.endswith("## Provenance\n\nMade for a test.\n\n## Related\n\nNothing.\n")
    # A repo card with test-set cards loses its Terms section whole; a test-set
    # card keeps its prose, less the sentence linking vocabulary.md.
    assert "## Terms" not in new and "## Fields" not in new
    assert "- `qubits` is read from `$.width`." in after["entries/data/a.md"]
    assert "lists the terms it locates" not in after["entries/data/a.md"]


def test_r4_terms_become_rows_with_the_vocabularys_meaning(tmp_path, capsys):
    root = _toy(tmp_path, parts=False)
    assert _run(capsys, "migrate", root)[0] == 0
    rows = _rows(root / "entries/data.md")
    assert list(rows) == ["experiment_id", "qubits", "code_family", "depth", "speed"]
    assert rows["qubits"] == (
        "logical circuit width, before transpilation",
        "qubits",
        "{qubit}",
        "integer",
        "meta.json $.q",
    )
    assert rows["code_family"] == ("the method", "none", "", "string", "= hhl")
    assert rows["depth"][4] == "stats_*.csv column depth where target=heron (max)"
    speed = ("how fast | it ran", "m/s", "m/s", "number", "meta.json $.speed")
    assert rows["speed"] == speed
    text = (root / "entries/data.md").read_text(encoding="utf-8")
    assert "\n## Fields\n\n| field | meaning | unit | UCUM | type | where |\n" in text
    assert "## Terms" not in text
    assert "how fast \\| it ran" in text
    assert text.index("## Provenance") < text.index("## Fields")
    assert text.index("## Fields") < text.index("## Related")


# R4: each part becomes a complete test-set card


def test_r4_each_part_becomes_a_complete_test_set_card(tmp_path, capsys):
    root = _toy(tmp_path)
    assert _run(capsys, "migrate", root)[0] == 0
    a = _rows(root / "entries/data/a.md")
    assert list(a) == ["qubits", "code_family", "depth", "speed"]
    assert a["qubits"] == (
        "logical circuit width, before transpilation",
        "qubits",
        "{qubit}",
        "integer",
        "meta.json $.width",
    )
    assert _rows(root / "entries/data/b.md") == a
    c = _rows(root / "entries/data/c.md")
    assert list(c) == ["experiment_id", "qubits", "code_family", "depth", "speed"]
    assert c["code_family"] == ("the method", "none", "", "string", "= sqls")
    assert c["qubits"][4] == "meta.json $.q"
    text = (root / "entries/data/c.md").read_text(encoding="utf-8")
    assert text.index("## Structure") < text.index("## Fields")
    assert text.index("## Fields") < text.index("## Quality and known issues")
    assert "absent" not in text
    for rel in ("entries/data/a.md", "entries/data/b.md", "entries/data/c.md"):
        text = (root / rel).read_text(encoding="utf-8")
        assert text.startswith('---\ntest_set: "0.6"\nid: ')
        data, _ = split_card(text)
        assert not {"part", "parent", "terms", "absent"} & set(data)


def test_r4_terms_gives_the_same_fields_before_and_after(tmp_path, capsys):
    root = _toy(tmp_path)
    before = _fields(root)
    assert _run(capsys, "migrate", root)[0] == 0
    # Each test-set card keeps its fields; the repo card with them has none.
    assert _fields(root) == {**before, "data": []}
    assert "experiment_id" not in [r[0] for r in before["data/a"]]


def test_r4_a_runs_rule_from_a_parent_part_is_written_on_the_card(tmp_path, capsys):
    part_a = PART_A.replace("scope: a\n", 'scope: a\nruns:\n  marker: "*/run.json"\n')
    part_b = PART_B.replace('part: "0.5"\nid: b\n', 'id: b\npart: "0.5"\n')
    root = _toy(tmp_path, **{"entries/data/a.md": part_a, "entries/data/b.md": part_b})
    before = runs_rule(load_tree(root).card("data/b"))
    assert before == {"marker": "*/run.json"}
    code, out = _run(capsys, "migrate", root)
    assert code == 0, out
    assert out.splitlines()[-1].endswith("; 0 errors, 0 warnings"), out
    text = (root / "entries/data/b.md").read_text(encoding="utf-8")
    assert text.startswith('---\ntest_set: "0.6"\nid: b\ntitle: Part b\n')
    assert runs_rule(load_tree(root).card("data/b")) == before
    assert runs_rule(load_tree(root).card("data/c")) == {"marker": "**/meta.json"}


@pytest.mark.parametrize("line", ["kind: data\nregistry_path: cards\n", "kind: both\n"])
def test_r4_kind_both_and_registry_path_are_refused(tmp_path, capsys, line):
    root = _toy(tmp_path, **{"entries/data.md": ENTRY.replace("kind: data\n", line)})
    before = _files(root)
    code, out = _run(capsys, "migrate", root)
    assert code == 1
    assert "ERROR entries/data.md: kind both and registry_path are gone" in out
    assert _files(root) == before


# What migrate will not do


def test_r4_a_06_registry_is_left_unchanged(tmp_path, capsys):
    root = _toy(tmp_path)
    assert _run(capsys, "migrate", root)[0] == 0
    before = _files(root)
    code, out = _run(capsys, "migrate", root)
    assert code == 0
    assert out.splitlines()[0] == "unchanged: registry.md is at spec 0.6"
    assert _files(root) == before


def test_r4_other_specs_are_refused(tmp_path, capsys):
    root = _toy(tmp_path)
    path = root / "registry.md"
    path.write_text(REGISTRY.replace('"0.5"', '"0.4"'), encoding="utf-8")
    before = _files(root)
    code, out = _run(capsys, "migrate", root)
    assert code == 1
    assert "ERROR registry.md: spec 0.4; migrate reads spec 0.5 only" in out
    assert _files(root) == before


def test_r4_a_05_registry_with_errors_is_refused(tmp_path, capsys):
    root = _toy(tmp_path)
    path = root / "entries/data/c.md"
    path.write_text(PART_C + "\n[gone](gone.md)\n", "utf-8")
    before = _files(root)
    code, out = _run(capsys, "migrate", root)
    assert code == 1
    assert "ERROR entries/data/c.md: link gone.md: no such file" in out
    assert "ERROR registry.md: the 0.5 registry has 1 error; fix it" in out
    assert _files(root) == before


def test_r4_a_migration_that_would_alter_a_field_writes_nothing(
    tmp_path, capsys, monkeypatch
):
    root = _toy(tmp_path)
    before = _files(root)
    real = migrate._row

    def wrong(f):
        row = real(f)
        return replace(row, unit="m") if f.name == "depth" else row

    monkeypatch.setattr(migrate, "_row", wrong)
    code, out = _run(capsys, "migrate", root)
    assert code == 1
    assert "ERROR entries/data/a.md: would change its fields depth; not migrated" in out
    assert _files(root) == before


def test_r4_a_data_cards_verified_and_stats_go(tmp_path, capsys):
    stated = "# counted by hand\nstats:\n  runs: 3\n  counted: 2026-12-01\n"
    entry = ENTRY.replace(
        "listed: 2026-12-01\n", f"{stated}verified: 2026-12-02\nlisted: 2026-12-01\n"
    )
    part = PART_C.replace("scope: c\n", "scope: c\nverified: 2026-12-02\n")
    other = f"""\
---
id: other
kind: registry
title: Another registry
url: https://example.org/other
access: public
license: CC0-1.0
description: {DESCRIPTION}
stats:
  experiments: 3
verified: 2026-12-02
---

# Another registry

## Summary

Another registry.

## Access

Public.

## License and reuse

CC0.

## Provenance

Its own.
"""
    root = _toy(
        tmp_path,
        **{
            "entries/data.md": entry,
            "entries/data/c.md": part,
            "entries/other.md": other,
        },
    )
    code, out = _run(capsys, "migrate", root)
    assert code == 0, out
    assert out.splitlines()[-1].endswith("; 0 errors, 0 warnings"), out
    text = (root / "entries/data.md").read_text(encoding="utf-8")
    data, _ = split_card(text)
    assert "stats" not in data and "verified" not in data
    assert "counted" not in text
    assert "url: https://example.org/data\n" in text
    assert "listed: 2026-12-01\n---\n" in text
    data, _ = split_card((root / "entries/data/c.md").read_text(encoding="utf-8"))
    assert "verified" not in data and data["scope"] == "c"
    data, _ = split_card((root / "entries/other.md").read_text(encoding="utf-8"))
    assert str(data["verified"]) == "2026-12-02"
    assert data["stats"] == {"experiments": 3}


def test_r4_a_registry_entry_loses_its_empty_terms_section(tmp_path, capsys):
    other = f"""\
---
id: other
kind: registry
title: Another registry
url: https://example.org/other
access: public
license: CC0-1.0
description: {DESCRIPTION}
---

# Another registry

## Summary

Another registry.

## Access

Public.

## License and reuse

CC0.

## Provenance

Its own.

## Terms

Its field set, [Fields of other](../vocabulary.md#fields-of-other), is
empty.
"""
    root = _toy(tmp_path, **{"entries/other.md": other})
    code, out = _run(capsys, "migrate", root)
    assert code == 0, out
    text = (root / "entries/other.md").read_text(encoding="utf-8")
    assert "## Terms" not in text and "## Fields" not in text
    assert text.endswith("## Provenance\n\nIts own.\n")


# R4.S1 on real data: the Q8020-CFD registry at 26849d7


def test_r4_s1_the_q8020_registry(tmp_path, capsys):
    root = _archive(_env("Q8020_RESULT_REG"), LAST_05, tmp_path / "reg")
    assert load_tree(root).registry.spec == "0.5"
    before = _fields(root)
    code, out = _run(capsys, "migrate", root)
    assert code == 0, out
    assert out.splitlines()[-1].endswith("; 0 errors, 0 warnings"), out
    assert _fields(root) == {**before, "q8020-cfd-experiments": []}
    assert len(before) == 17
    assert not (root / "vocabulary.md").exists()
    linked = [
        p.relative_to(root).as_posix()
        for p in sorted(root.rglob("*.md"))
        if VOCAB_LINK_RE.search(p.read_text(encoding="utf-8"))
    ]
    assert linked == []
    code, out = _run(capsys, "check", root)
    assert code == 0, out
    for entry in ("q8020-cfd-experiments", "qcfd-lab-qlbm-hardware"):
        data, _ = split_card((root / f"entries/{entry}.md").read_text(encoding="utf-8"))
        assert "verified" not in data and "stats" not in data, entry
    delft = _rows(root / "entries/qcfd-lab-qlbm-hardware.md")
    assert len(delft) == 10
    assert delft["result_kind"][4] == "= estimate"
    for path in sorted((root / "entries/q8020-cfd-experiments").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        assert text.startswith('---\ntest_set: "0.6"\n'), path.name
        assert all(r[4] != "absent" for r in _rows(path).values()), path.name
    _, body = split_card((root / "entries/q8020-cfd-experiments.md").read_text())
    assert "## Fields" not in body and "## Terms" not in body


def test_cli_usage_names_migrate(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "migrate" in capsys.readouterr().out
