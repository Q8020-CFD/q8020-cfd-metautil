"""Tests for spec 0.6: each data card's `## Fields` table, and its resolution.

Each test builds a small 0.6 registry, and where it needs one a data repo,
under tmp_path. The toy registry, one repo card with its own table, checks
clean; `_with_sets` gives it two complete test-set cards instead. A test
breaks one thing in it.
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
SET_ROWS = [
    "| experiment_id | the run's id | none | | string | meta.json $.id |",
    "| width | logical circuit width | qubits | {qubit} | integer | part.json $.w |",
]
SECTIONS = ["Summary", "Access", "License and reuse", "Provenance"]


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
    return {
        "registry.md": [
            registry,
            _body(["Summary", "Membership", "License and reuse", "Access"]),
        ],
        "entries/data.md": [entry, _body(SECTIONS, _table(ENTRY_ROWS))],
    }


def _set(set_id: str, scope: str, rows: list[str]) -> list:
    """A complete test-set card of the toy's repo card."""
    data = {"test_set": "0.6", "id": set_id, "title": f"Set {set_id}", "scope": scope}
    return [data, _body(["Summary"], _table(rows))]


def _with_sets(cards: dict) -> None:
    """The toy's repo card with test-set cards a (scope a) and c (scope a/c),
    each listing every field of its runs, and no table of its own."""
    cards["entries/data.md"][1] = _body(SECTIONS)
    cards["entries/data/a.md"] = _set("a", "a", SET_ROWS)
    cards["entries/data/c.md"] = _set("c", "a/c", ENTRY_ROWS)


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


def _set_table(rows: list[str]):
    def edit(cards):
        _with_sets(cards)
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
        ("absent", "where absent is gone"),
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
        ("| q | w | none | | string | absent |", "where absent is gone"),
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


# R2 One complete card per test set


def test_r2_s1_fields_are_a_cards_own(tmp_path, capsys):
    def edit(cards):
        _with_sets(cards)
        cards["entries/data.md"][1] = _body(SECTIONS, _table(ENTRY_ROWS))

    root = _toy(tmp_path, edit)
    code, out, _ = _run(capsys, "check", root)
    assert code == 1
    assert (
        "ERROR entries/data.md: ## Fields: a repo card with test-set cards has "
        "no Fields section; each test-set card lists every field of its runs"
    ) in out
    code, out, _ = _run(capsys, "terms", "data/a", "--registry", root)
    assert code == 0
    assert [line.split("\t")[0] for line in out.splitlines()] == [
        "experiment_id",
        "width",
    ]


def test_r2_a_test_set_card_inherits_no_field(tmp_path, capsys):
    root = _toy(tmp_path, _with_sets)
    tree = load_tree(root)
    a = resolve.card_fields(tree, "data/a")
    assert [(f.name, f.where, f.card) for f in a] == [
        ("experiment_id", "meta.json $.id", "data/a"),
        ("width", "part.json $.w", "data/a"),
    ]
    assert resolve.card_fields(tree, "data") == []
    code, out, _ = _run(capsys, "check", root)
    assert code == 0, out
    assert out.splitlines()[-1] == (
        "OK: registry.md (spec 0.6), 1 repo cards and 2 test-set cards checked; "
        "0 errors, 1 warnings"
    )


def test_r2_a_test_set_card_needs_its_table(tmp_path):
    def edit(cards):
        _with_sets(cards)
        cards["entries/data/a.md"][1] = _body(["Summary"])

    errors = check(_toy(tmp_path, edit)).errors
    assert errors == ["ERROR entries/data/a.md: missing section '## Fields'"]


def test_r2_s2_old_forms(tmp_path, capsys):
    def edit(cards):
        _set_table([*SET_ROWS, "| qubits | | | | | absent |"])(cards)
        data = cards["entries/data/c.md"][0]
        del data["test_set"]
        cards["entries/data/c.md"][0] = {"part": "0.6", **data, "parent": "a"}

    root = _toy(tmp_path, edit)
    code, out, _ = _run(capsys, "check", root)
    assert code == 1
    assert "ERROR entries/data/a.md: fields/qubits: where absent is gone" in out
    assert (
        "ERROR entries/data/c.md: part: gone in spec 0.6; a test-set card begins "
        'test_set: "0.6"'
    ) in out
    assert "ERROR entries/data/c.md: parent: gone in spec 0.6" in out
    assert "ERROR entries/data/c.md: (card): 'test_set' is a required property" in out


def test_r2_front_matter_begins_test_set(tmp_path):
    def edit(cards):
        _with_sets(cards)
        data = cards["entries/data/a.md"][0]
        data["test_set"] = data.pop("test_set")

    errors = check(_toy(tmp_path, edit)).errors
    assert errors == [
        'ERROR entries/data/a.md: test_set: the front matter begins test_set: "0.6"'
    ]


def test_r2_a_run_belongs_to_the_closest_scope(tmp_path):
    root = _toy(tmp_path, _with_sets)
    data = tmp_path / "data"
    _json(data / "a/r1/meta.json", {"id": "r1"})
    _json(data / "a/r1/part.json", {"w": 7})
    _json(data / "a/c/r2/meta.json", {"id": "r2", "q": 2})
    _json(data / "b/r3/meta.json", {"id": "r3", "q": 3})
    runs = resolve.find_runs(load_tree(root), "data", data)
    assert [(r.path, r.card) for r in runs] == [
        ("a/c/r2", "data/c"),
        ("a/r1", "data/a"),
        ("b/r3", "data"),
    ]
    rows = {r["run"]: r for r in resolve.extract(load_tree(root), "data/a", data)}
    assert list(rows) == ["a/r1"]
    assert rows["a/r1"]["values"] == {"experiment_id": "r1", "width": 7}


def test_r2_two_scopes_that_match_alike_are_an_error(tmp_path):
    def edit(cards):
        _with_sets(cards)
        cards["entries/data/c.md"][0]["scope"] = "a"

    root = _toy(tmp_path, edit)
    data = tmp_path / "data"
    _json(data / "a/r1/meta.json", {"id": "r1"})
    with pytest.raises(resolve.ResolveError, match="match it equally closely"):
        resolve.find_runs(load_tree(root), "data", data)


def test_r2_front_matter_facts_come_from_the_repo_card(tmp_path):
    def edit(cards):
        _with_sets(cards)
        cards["entries/data/c.md"][0]["license"] = "CC-BY-4.0"
        cards["entries/data/c.md"][0]["runs"] = {"files": "*.json"}

    tree = load_tree(_toy(tmp_path, edit))
    a, c = tree.card("data/a"), tree.card("data/c")
    assert (a.fact("license"), a.fact("url")) == ("MIT", "https://example.org/data")
    assert (c.fact("license"), c.fact("url")) == (
        "CC-BY-4.0",
        "https://example.org/data",
    )
    assert resolve.runs_rule(a) == {"marker": "**/meta.json"}
    assert resolve.runs_rule(c) == {"files": "*.json"}


@pytest.mark.parametrize(
    "key, value, message",
    [
        ("kind", "both", "kind: 'both' is not one of ['data', 'registry']"),
        (
            "registry_path",
            "cards",
            "registry_path: gone in spec 0.6; cards live only in a registry repo",
        ),
    ],
)
def test_r2_cards_live_only_in_a_registry(tmp_path, key, value, message):
    def edit(cards):
        cards["entries/data.md"][0][key] = value

    errors = check(_toy(tmp_path, edit)).errors
    assert f"ERROR entries/data.md: {message}" in errors, errors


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


def test_r3_verified_and_stats_retired_on_data_cards(tmp_path):
    def edit(cards):
        _with_sets(cards)
        entry = cards["entries/data.md"][0]
        entry["stats"] = {"runs": 2, "counted": "2026-12-25"}
        entry["verified"] = "2026-12-25"
        cards["entries/data/a.md"][0]["verified"] = "2026-12-25"

    errors = check(_toy(tmp_path, edit)).errors
    stats = "stats: retired in spec 0.6 on a data card; its check record gives "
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
    root = _toy(tmp_path, _set_table(SET_ROWS[1:]))
    data = tmp_path / "data"
    _json(data / "a/r1/meta.json", {"id": "r1", "q": 1})
    _json(data / "a/r1/part.json", {"w": 5})
    _json(data / "a/c/r2/meta.json", {"id": "r2", "q": 2})
    code, out, _ = _run(capsys, "extract", "data/c", "--registry", root, "--data", data)
    assert code == 0
    assert out.splitlines() == [
        "run,card,experiment_id,qubits,code_family",
        "a/c/r2,data/c,r2,2,hhl",
    ]
    # On the repo card, each run's values are its own card's, the columns
    # every test-set card's fields in card order.
    code, out, _ = _run(capsys, "extract", "data", "--registry", root, "--data", data)
    assert code == 0
    assert out.splitlines() == [
        "run,card,width,experiment_id,qubits,code_family",
        "a/c/r2,data/c,,r2,2,hhl",
        "a/r1,data/a,5,,,",
    ]
    lines = resolve.summarize(load_tree(root), "data", data).lines()
    assert lines == [
        "CARD data runs=2",
        "CARD data/a runs=1",
        "  width 1/1",
        "CARD data/c runs=1",
        "  experiment_id 1/1",
        "  qubits 1/1",
        "  code_family 1/1",
    ]


def test_a_broken_table_is_a_card_error_for_terms(tmp_path, capsys):
    root = _toy(tmp_path, _set_table(["| q | w | none | | string | $.q[ |"]))
    code, out, err = _run(capsys, "terms", "data/a", "--registry", root)
    assert code == 1 and out == ""
    assert "entries/data/a.md: fields/q:" in err
