"""Tests for spec 0.6: each data card's `## Fields` table, and its resolution.

Each test builds a small 0.6 registry, and where it needs one a data repo,
under tmp_path. The toy registry checks clean; a test breaks one thing in it.
"""

import json
from pathlib import Path

import pytest
import yaml

from q8020_cfd_metautil.result_reg import fields as fl
from q8020_cfd_metautil.result_reg import resolve
from q8020_cfd_metautil.result_reg.cards import load_tree
from q8020_cfd_metautil.result_reg.check import check
from q8020_cfd_metautil.result_reg.cli import main

DESCRIPTION = "A toy description that is long enough to pass the fifty-char floor."
HEADER = "| field | meaning | unit | UCUM | type | where |\n|---|---|---|---|---|---|\n"
ENTRY_ROWS = [
    "| experiment_id | the run's id | none | | string | meta.json $.id |",
    "| qubits | logical circuit width | qubits | {qubit} | integer | meta.json $.q |",
    "| code_family | the method | none | | string | = hhl |",
]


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


def _json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _cards() -> dict[str, list]:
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
        "url": "https://example.org/data",
        "access": "public",
        "license": "MIT",
        "description": DESCRIPTION,
        "runs": {"marker": "**/meta.json"},
    }
    sections = ["Summary", "Access", "License and reuse", "Provenance"]
    return {
        "registry.md": [
            registry,
            _body(["Summary", "Membership", "License and reuse", "Access"]),
        ],
        "entries/data.md": [entry, _body(sections, _table(ENTRY_ROWS))],
        "entries/data/a.md": [
            {"part": "0.6", "id": "a", "title": "Part a", "scope": "a"},
            _body(["Summary"]),
        ],
    }


def _toy(tmp_path: Path, edit=None) -> Path:
    """A 0.6 registry, edited by `edit(cards)` before it is written."""
    cards = _cards()
    if edit is not None:
        edit(cards)
    root = tmp_path / "reg"
    for rel, (data, body) in cards.items():
        _card(root / rel, data, body)
    (root / "README.md").write_text("# Toy\n\n[registry](registry.md)\n")
    return root


def _part_table(rows: list[str]):
    def edit(cards):
        cards["entries/data/a.md"][1] = _body(["Summary"], _table(rows))

    return edit


def _run(capsys, *argv: object) -> tuple[int, str, str]:
    code = main([str(a) for a in argv])
    out = capsys.readouterr()
    return code, out.out, out.err


# The table and the where grammar


def test_parse_table_reads_rows_and_escapes():
    body = _body(
        ["Summary"],
        "Prose before the table.\n\n"
        + _table(
            [
                "| `a_b` | a \\| b | none | | string | `f.json $.x[*].y` |",
                "| n | count | runs | `{run}` | integer | $.n (sum) |",
            ]
        )
        + "\nProse after it.\n",
    )
    table = fl.parse_table(body)
    assert table.found and table.problems == []
    a, n = table.rows
    assert (a.name, a.meaning, a.where) == ("a_b", "a | b", "f.json $.x[*].y")
    assert (n.ucum, n.type, n.where) == ("{run}", "integer", "$.n (sum)")


def test_parse_table_ignores_fenced_tables_and_other_sections():
    body = (
        "# Card\n\n## Summary\n\n"
        + _table(["| x | y | none | | string | $.x |"])
        + "\n## Fields\n\n```\n| not | a | table |\n```\n\n"
        + _table(["| q | width | qubits | {qubit} | integer | $.q |"])
    )
    table = fl.parse_table(body)
    assert [r.name for r in table.rows] == ["q"]


@pytest.mark.parametrize(
    "body, problem",
    [
        ("## Fields\n\nNone.\n", "no table"),
        ("## Fields\n\n| field | meaning | unit |\n|---|---|---|\n", "header"),
        (
            "## Fields\n\n" + _table(["| a | b | none | string | $.a |"]),
            "5 cells",
        ),
        (
            "## Fields\n\n" + _table([]) + "\ntext\n\n" + _table([]),
            "one table",
        ),
    ],
)
def test_parse_table_problems(body, problem):
    table = fl.parse_table("# Card\n\n" + body)
    assert any(problem in p for p in table.problems), table.problems


def test_no_fields_section():
    table = fl.parse_table(_body(["Summary"]))
    assert not table.found and table.rows == [] and table.problems == []


@pytest.mark.parametrize(
    "text, kind, locators",
    [
        ("$.a.b", "from", [{"path": "$.a.b"}]),
        (
            "q_*.json $.x[*].y (median); q.json $['a; b']",
            "from",
            [
                {"file": "q_*.json", "path": "$.x[*].y", "reduce": "median"},
                {"file": "q.json", "path": "$['a; b']"},
            ],
        ),
        (
            "runs.csv column depth where kind=hw,n=3 (max)",
            "from",
            [
                {
                    "file": "runs.csv",
                    "column": "depth",
                    "where": {"kind": "hw", "n": 3},
                    "reduce": "max",
                }
            ],
        ),
        ("column wall time", "from", [{"column": "wall time"}]),
        ("absent", "absent", []),
    ],
)
def test_parse_where(text, kind, locators):
    where = fl.parse_where(text)
    assert where.kind == kind
    assert [dict(loc) for loc in where.locators] == locators


def test_parse_where_value_and_round_trip():
    where = fl.parse_where("= estimate")
    assert (where.kind, where.value) == ("value", "estimate")
    for text in (
        "q_*.json $.x[*].y (median); q.json $['a; b']",
        "runs.csv column depth where kind=hw,n=3 (max)",
        "= 3",
        "absent",
    ):
        where = fl.parse_where(text)
        assert fl.render_where(where.kind, where.value, where.locators) == text


@pytest.mark.parametrize(
    "text, message",
    [
        ("", "empty"),
        ("meta.json", "no locator"),
        ("$.a (mean)", "reduce"),
        ("a.json b.json $.x", "locator"),
        ("x.json $.a[", "JSONPath"),
        ("$.a; ", "empty alternative"),
    ],
)
def test_parse_where_errors(text, message):
    with pytest.raises(ValueError, match=message):
        fl.parse_where(text)


@pytest.mark.parametrize(
    "text, kind, value",
    [
        ("3", "integer", 3),
        ("2.5", "number", 2.5),
        ("4", "number", 4),
        ("true", "boolean", True),
        ("3", "string", "3"),
        ("2026-12-25T00:00:00Z", "datetime", "2026-12-25T00:00:00Z"),
    ],
)
def test_typed_value(text, kind, value):
    got = fl.typed_value(text, kind)
    assert got == value and type(got) is type(value)


@pytest.mark.parametrize("text, kind", [("x", "integer"), ("yes", "boolean")])
def test_typed_value_errors(text, kind):
    with pytest.raises(ValueError):
        fl.typed_value(text, kind)


def test_render_table_round_trips():
    rows = [
        fl.Row("a", "a | b", "none", "", "string", "f_*.json $.a[*] (first)"),
        fl.Row("q", "width", "qubits", "{qubit}", "integer", "= 3"),
    ]
    table = fl.parse_table("# Card\n\n## Fields\n\n" + fl.render_table(rows))
    assert table.problems == []
    assert [(r.name, r.meaning, r.where) for r in table.rows] == [
        ("a", "a | b", "f_*.json $.a[*] (first)"),
        ("q", "width", "= 3"),
    ]
    assert fl.render_table(rows).splitlines()[0] == HEADER.splitlines()[0]


# R1 A card states its fields in one table


def test_toy_checks_clean(tmp_path, capsys):
    root = _toy(tmp_path)
    code, out, _ = _run(capsys, "check", root)
    assert code == 0, out
    assert out.splitlines()[-1].startswith("OK: registry.md (spec 0.6)")
    # The toy's one data entry has no check record (R11), its only warning.
    assert out.splitlines()[:-1] == ["WARN data: no check record"]
    assert out.splitlines()[-1].endswith("; 0 errors, 1 warnings")


def test_r1_fields_come_from_the_table(tmp_path, capsys):
    def edit(cards):
        cards["entries/data.md"][0]["terms"] = {"other": {"value": 1}}

    root = _toy(tmp_path, edit)
    fields = resolve.card_fields(load_tree(root), "data")
    assert [f.name for f in fields] == ["experiment_id", "qubits", "code_family"]
    q = fields[1]
    assert (q.meaning, q.unit, q.ucum, q.type, q.where, q.card) == (
        "logical circuit width",
        "qubits",
        "{qubit}",
        "integer",
        "meta.json $.q",
        "data",
    )
    assert fields[2].located == "value" and fields[2].value == "hhl"
    errors = check(root).errors
    assert any("entries/data.md: terms: retired in spec 0.6" in e for e in errors)


def test_r1_terms_command(tmp_path, capsys):
    root = _toy(tmp_path)
    code, out, _ = _run(capsys, "terms", "toy/data", "--registry", root)
    assert code == 0
    assert out.splitlines()[1].split("\t") == [
        "qubits",
        "logical circuit width",
        "qubits",
        "{qubit}",
        "integer",
        "meta.json $.q",
        "data",
    ]
    code, out, _ = _run(capsys, "terms", "data", "--registry", root, "--json")
    data = json.loads(out)
    assert list(data[0]) == [
        "field",
        "meaning",
        "unit",
        "ucum",
        "type",
        "where",
        "card",
    ]
    assert data[0]["ucum"] is None and data[2]["where"] == "= hhl"


def test_r1_s2_row_missing_its_meaning(tmp_path, capsys):
    rows = [ENTRY_ROWS[0].replace("the run's id", " "), *ENTRY_ROWS[1:]]

    def edit(cards):
        cards["entries/data.md"][1] = _body(
            ["Summary", "Access", "License and reuse", "Provenance"], _table(rows)
        )

    root = _toy(tmp_path, edit)
    code, out, _ = _run(capsys, "check", root)
    assert code == 1
    assert "ERROR entries/data.md: fields/experiment_id: meaning is empty" in out


@pytest.mark.parametrize(
    "row, message",
    [
        ("| Qubits | w | qubits | {qubit} | integer | $.q |", "a field name is"),
        ("| q | w | | {qubit} | integer | $.q |", "unit is empty"),
        ("| q | w | qubits | {qubit} | float | $.q |", "type float is not"),
        ("| q | w | qubits | | integer | $.q |", "needs a UCUM code"),
        ("| q | w | none | 1 | string | $.q |", "takes no UCUM code"),
        ("| q | w | s | | string | $.q |", "needs unit none"),
        ("| q | w | none | | string | |", "where is empty"),
        ("| q | w | none | | string | $.q (mean) |", "reduce"),
        ("| q | w | qubits | {qubit} | integer | = many |", "not an integer"),
        ("| q | w | none | | string | absent |", "absent is for a part"),
        ("| qubits | w | none | | string | $.q |", "given twice"),
    ],
)
def test_r1_row_rules(tmp_path, row, message):
    def edit(cards):
        cards["entries/data.md"][1] = _body(
            ["Summary", "Access", "License and reuse", "Provenance"],
            _table([*ENTRY_ROWS, row]),
        )

    errors = check(_toy(tmp_path, edit)).errors
    assert any(
        e.startswith("ERROR entries/data.md: fields/") and message in e for e in errors
    ), errors


def test_r1_a_data_entry_needs_its_table(tmp_path):
    def edit(cards):
        cards["entries/data.md"][1] = _body(
            ["Summary", "Access", "License and reuse", "Provenance"]
        )

    errors = check(_toy(tmp_path, edit)).errors
    assert "ERROR entries/data.md: missing section '## Fields'" in errors


def test_r1_a_bad_header_is_an_error(tmp_path):
    def edit(cards):
        cards["entries/data.md"][1] = _body(
            ["Summary", "Access", "License and reuse", "Provenance"],
            _table(ENTRY_ROWS).replace("| UCUM |", "| ucum |"),
        )

    errors = check(_toy(tmp_path, edit)).errors
    assert any("entries/data.md: ## Fields: the table's header" in e for e in errors)


# R2 A part states only what differs


def test_r2_s1_an_override(tmp_path, capsys):
    root = _toy(
        tmp_path,
        _part_table(
            [
                "| qubits | logical circuit width | qubits | {qubit} | integer "
                "| part.json $.width |"
            ]
        ),
    )
    fields = resolve.card_fields(load_tree(root), "data/a")
    by = {f.name: f for f in fields}
    assert [f.name for f in fields] == ["experiment_id", "qubits", "code_family"]
    assert (by["qubits"].where, by["qubits"].card) == ("part.json $.width", "data/a")
    assert (by["experiment_id"].where, by["experiment_id"].card) == (
        "meta.json $.id",
        "data",
    )
    assert check(root).errors == []
    data = tmp_path / "data"
    _json(data / "a/r1/meta.json", {"id": "r1", "q": 1})
    _json(data / "a/r1/part.json", {"width": 7})
    _json(data / "b/r2/meta.json", {"id": "r2", "q": 2})
    rows = {
        r["run"]: r["values"] for r in resolve.extract(load_tree(root), "data", data)
    }
    assert rows["a/r1"]["qubits"] == 7
    assert rows["b/r2"]["qubits"] == 2


def test_r2_s2_a_dropped_field(tmp_path, capsys):
    root = _toy(tmp_path, _part_table(["| experiment_id | | | | | absent |"]))
    names = [f.name for f in resolve.card_fields(load_tree(root), "data/a")]
    assert names == ["qubits", "code_family"]
    assert check(root).errors == []
    code, out, _ = _run(capsys, "terms", "data/a", "--registry", root)
    assert [line.split("\t")[0] for line in out.splitlines()] == names


def test_r2_nested_parts_and_new_fields(tmp_path):
    def edit(cards):
        _part_table(
            ["| esp | success probability | none | 1 | number | esp.json $.p |"]
        )(cards)
        cards["entries/data/c.md"] = [
            {
                "part": "0.6",
                "id": "c",
                "title": "Part c",
                "scope": "a/c",
                "parent": "a",
            },
            _body(
                ["Summary"],
                _table(
                    [
                        "| esp | | | | | absent |",
                        "| code_family | the method | none | | string | = sqls |",
                    ]
                ),
            ),
        ]

    root = _toy(tmp_path, edit)
    tree = load_tree(root)
    a = [f.name for f in resolve.card_fields(tree, "data/a")]
    assert a == ["experiment_id", "qubits", "code_family", "esp"]
    c = {f.name: f for f in resolve.card_fields(tree, "data/c")}
    assert list(c) == ["experiment_id", "qubits", "code_family"]
    assert c["code_family"].value == "sqls"
    assert check(root).errors == []


@pytest.mark.parametrize(
    "row, message",
    [
        ("| esp | | | | | absent |", "absent, but no card above gives it"),
        (ENTRY_ROWS[1], "the same row as data's"),
    ],
)
def test_r2_part_rules(tmp_path, row, message):
    errors = check(_toy(tmp_path, _part_table([row]))).errors
    assert any(
        e.startswith("ERROR entries/data/a.md: fields/") and message in e
        for e in errors
    ), errors


# R3 The registry holds no fields


def test_r3_s1_leftovers(tmp_path, capsys):
    def edit(cards):
        cards["registry.md"][0]["terms"] = {
            "qubits": {"definition": "w", "unit": "none", "datatype": "string"}
        }

    root = _toy(tmp_path, edit)
    (root / "vocabulary.md").write_text("# Vocabulary\n", encoding="utf-8")
    code, out, _ = _run(capsys, "check", root)
    assert code == 1
    assert "ERROR registry.md: terms: retired in spec 0.6" in out
    assert "ERROR vocabulary.md: a 0.6 registry has no vocabulary.md" in out


@pytest.mark.parametrize("kind", ["data", "both"])
def test_r3_verified_and_stats_retired_on_data_cards(tmp_path, kind):
    def edit(cards):
        entry = cards["entries/data.md"][0]
        entry["kind"] = kind
        entry["stats"] = {"runs": 2, "counted": "2026-12-25"}
        entry["verified"] = "2026-12-25"
        cards["entries/data/a.md"][0]["verified"] = "2026-12-25"

    errors = check(_toy(tmp_path, edit)).errors
    stats = "stats: retired in spec 0.6 on a data entry; its check record gives "
    verified = (
        "verified: retired in spec 0.6 on a data card; its entry's check record "
        "says when it was checked"
    )
    assert errors == [
        f"ERROR entries/data.md: {stats}its runs",
        f"ERROR entries/data.md: {verified}",
        f"ERROR entries/data/a.md: {verified}",
    ]


def test_r3_verified_stays_on_a_registry_entry(tmp_path):
    def edit(cards):
        other = {
            "id": "other",
            "kind": "registry",
            "title": "Another registry",
            "url": "https://example.org/other",
            "access": "public",
            "license": "CC0-1.0",
            "description": DESCRIPTION,
            "verified": "2026-12-25",
        }
        sections = ["Summary", "Access", "License and reuse", "Provenance"]
        cards["entries/other.md"] = [other, _body(sections)]

    assert check(_toy(tmp_path, edit)).errors == []


def test_r3_no_stats_warning_at_06(tmp_path):
    root = _toy(tmp_path)
    data = tmp_path / "data"
    _json(data / "b/r1/meta.json", {"id": "r1", "q": 1})
    text = (root / "entries/data.md").read_text(encoding="utf-8")
    (root / "entries/data.md").write_text(
        text.replace("runs:\n", "stats:\n  runs: 7\nruns:\n", 1), encoding="utf-8"
    )
    summary = resolve.summarize(load_tree(root), "data", data)
    assert summary.cards[0].runs == 1
    assert summary.warnings == []


def test_r3_parts_must_be_06(tmp_path):
    def edit(cards):
        cards["entries/data/a.md"][0]["part"] = "0.5"
        cards["entries/data/a.md"][0]["absent"] = ["qubits"]

    errors = check(_toy(tmp_path, edit)).errors
    assert any(e.startswith("ERROR entries/data/a.md: part:") for e in errors)
    assert any("entries/data/a.md: absent: retired in spec 0.6" in e for e in errors)


def test_r3_write_has_nothing_to_write(tmp_path, capsys):
    root = _toy(tmp_path)
    code, out, _ = _run(capsys, "write", root)
    assert code == 0
    assert out.splitlines()[0] == "unchanged: spec 0.6 generates no file"
    assert not (root / "vocabulary.md").exists()


# R5.S2 A draft is not a card yet


def test_r5_s2_draft_rows_are_errors(tmp_path, capsys):
    rows = [
        *ENTRY_ROWS,
        "| depth | TODO | TODO | | integer | report.json $.depth |",
        "| backend | TODO | none | | string | report.json $.hw |",
    ]

    def edit(cards):
        cards["entries/data.md"][1] = _body(
            ["Summary", "Access", "License and reuse", "Provenance"],
            _table(rows) + "\n<!-- runs: depth 164/164, backend 164/164 -->\n",
        )

    root = _toy(tmp_path, edit)
    code, out, _ = _run(capsys, "check", root)
    assert code == 1
    assert (
        "ERROR entries/data.md: fields/depth: still to complete "
        "(TODO in meaning, unit)" in out
    )
    assert (
        "ERROR entries/data.md: fields/backend: still to complete "
        "(TODO in meaning)" in out
    )
    assert "needs a UCUM code" not in out


# Values and coverage on 0.6 cards


def test_extract_and_summary_on_06(tmp_path, capsys):
    root = _toy(tmp_path, _part_table(["| experiment_id | | | | | absent |"]))
    data = tmp_path / "data"
    _json(data / "a/r1/meta.json", {"id": "r1", "q": 1})
    _json(data / "b/r2/meta.json", {"id": "r2", "q": 2})
    code, out, _ = _run(capsys, "extract", "data", "--registry", root, "--data", data)
    assert code == 0
    assert out.splitlines() == [
        "run,card,experiment_id,qubits,code_family",
        "a/r1,data/a,,1,hhl",
        "b/r2,data,r2,2,hhl",
    ]
    lines = resolve.summarize(load_tree(root), "data", data).lines()
    assert lines[:4] == [
        "CARD data runs=2",
        "  experiment_id 1/2",
        "  qubits 2/2",
        "  code_family 2/2",
    ]
    assert lines[4:] == ["CARD data/a runs=1", "  qubits 1/1", "  code_family 1/1"]


def test_a_broken_table_is_a_card_error_for_terms(tmp_path, capsys):
    root = _toy(tmp_path, _part_table(["| q | w | none | | string | $.q[ |"]))
    code, out, err = _run(capsys, "terms", "data/a", "--registry", root)
    assert code == 1 and out == ""
    assert "entries/data/a.md: fields/q:" in err
