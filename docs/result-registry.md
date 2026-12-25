# Result registries

A result registry (result-reg) is a git repo that points to data repos and to
other result registries. It holds no data, and it never alters the repos it
lists: results are results, and a registry may have no write access to them.
Spec version 0.3; 0.1 and 0.2 cards are still valid.

## Words

- **Data repo**: a git repo of runs, with each run's data and metadata kept
  together.
- **Run**: one directory or one file holding one run's metadata and outputs.
  A failed run may hold no results.
- **Result kind**: `hardware` (executed on a quantum device), `simulator`
  (executed on a simulator or emulator, ideal or noisy) or `estimate`
  (nothing executed, such as resource estimates and transpile statistics).
- **Experiment**: an optional directory that groups runs. The data repo
  decides whether to use one.
- **Registry**: a git repo of cards. A data repo may be a registry too.
- **Card**: a Markdown file, YAML front matter (structured) then a body (free
  text), as in Hugging Face dataset cards. There are three kinds, all kept in
  the registry: a registry's own card, an entry card, and a part card.
- **Term**: a named quantity a card defines, such as `qubits`. Cards carry
  their own terms; this spec defines none.

## Layout

```
registry.md         the registry's own card
entries/<id>.md     one card per data repo or registry
entries/<id>/*.md   part cards: scoped overrides for parts of that repo
schema/             JSON Schemas for the cards
tools/check.py      validates every card; CI runs it
```

A data repo that is also a registry has this layout at its root, or at the
path its entry gives as `registry_path`. Nothing is written into a data
repo.

## Registry card

| field | required | content |
|---|---|---|
| `registry` | yes | spec version, `"0.3"` |
| `id` | yes | lowercase letters, digits, hyphens |
| `title`, `url` | yes | name; the registry repo's URL |
| `license` | yes | SPDX id of the fallback license (see Rules) |
| `contact` | yes | an email or a URL |
| `terms` | no | terms for every card below this registry (see Terms) |
| `publisher`, `description`, `contents`, `keywords` | no | |

Its body carries a `## Glossary`: a table of its terms, then of the terms
its entries and parts add. `tools/check.py --write-glossary` writes it from
the cards, and the check fails when it is out of date.

## Entry card

| field | required | content |
|---|---|---|
| `id` | yes | as above, equal to the file name |
| `kind` | yes | `data`, `registry` or `both` |
| `title`, `url` | yes | name; the repo's URL |
| `access` | yes | `public`, `restricted` (ask `contact`) or `non-public` |
| `contact` | unless `public` | an email or a URL |
| `license` | no | SPDX id, copied from the data repo |
| `ref` | no | the branch, tag or commit described |
| `registry_path` | no | where a `registry` or `both` repo keeps its registry |
| `conforms_to` | no | the run metadata convention, as a URL or a name |
| `contents` | no | what the repo holds, in a few sentences |
| `result_kinds` | no | the result kinds the repo holds, each once |
| `runs`, `terms` | no | where runs are and what their values mean (see Terms) |
| `layout` | no | where experiments and runs are, for people |
| `stats` | no | `experiments`, `runs`, `size_bytes`, `counted` (date) |
| `verified` | no | date the card was last checked against the repo |
| `publisher`, `description`, `keywords` | no | |

## Part card

A repo with several kinds of experiments needs different terms for different
parts. A part card, `entries/<entry id>/<part id>.md`, gives them for the
paths its `scope` names; the registry holds sub-registries of the repo
without touching it.

| field | required | content |
|---|---|---|
| `part` | yes | spec version, `"0.3"` |
| `id` | yes | as above, equal to the file name, unique in its entry |
| `title` | yes | name |
| `scope` | yes | glob or list of globs, repo-relative, naming the directories the part covers |
| `parent` | no | another part of the same entry; otherwise the entry card |
| `contents`, `result_kinds`, `runs`, `terms`, `keywords` | no | as on an entry card |

`<registry id>/<entry id>/<part id>` names a part anywhere.

## Terms

`terms` maps a term name (lowercase, digits, `_`) to the fields below. For a
data repo that uses this repo's metadata categories
([experiment_metadata_schema.md](experiment_metadata_schema.md)), the
locators point into its `q8020_<section>` fragments, and its entry names
that schema in `conforms_to`.

| field | content |
|---|---|
| `definition` | what the term means |
| `unit` | its unit, or `none` |
| `value` | one value for every run in the card's scope, or |
| `from` | a list of locators, tried in order; the first that finds a value wins |

A locator says where a run's value is:

| field | content |
|---|---|
| `file` | glob, relative to the run directory; leave it out when the run is a file |
| `path` | for JSON, a JSONPath (RFC 9535); tools may support only `$`, `.name`, `['name']`, `[n]` and `[*]` |
| `column`, `where` | for CSV instead: a column, and optional `column: value` filters |
| `reduce` | `first` (default), `count`, `sum`, `min`, `max` or `median`, over every value found |

`runs` finds the runs:

| field | content |
|---|---|
| `marker` | glob or list of globs; each match marks a run, its parent directory |
| `files` | instead, glob or list of globs; each match is a run |
| `exclude` | globs to leave out |

An entry card's globs are relative to the repo root, and a part's to each
directory its `scope` matches. `**` matches any depth.

**Inheritance.** Terms flow down: registry card, then entry card, then each
part down its `parent` chain. A card may add terms, and for an inherited term
may give its `value` or `from`; any field a card sets replaces the inherited
one, and a `value` replaces an inherited `from` and the reverse. So the
registry card can define `definition` and `unit` once, and the cards nearer the
data say where each value lives. A part with no `runs` applies the nearest
ancestor's inside its own scope. A run found by several parts belongs to the
deepest of them in the `parent` chain and takes its terms; two unrelated parts
finding one run is an error.

**Normalization is the app's job.** The registry card defines the terms.
Entry and part cards override them for their repo or part: where each value
sits, or a local term. A data-handling app, such as a visualizer, reads the
cards, finds the runs and pulls each term with its locators. Neither the
registry nor the data repo carries conversion code.

## Rules

- **License.** A data repo's own license governs its data. Where it states
  none, the registry card's `license` applies, CC-BY-4.0 for Q8020-CFD, and
  the same license covers the registry's text.
- **Access.** A registry's visibility says nothing about its entries'. A
  public registry may list private data, and its card says how to ask for
  access.
- **Crawling.** Read `registry.md`, `entries/*.md` and each entry's parts in
  `entries/<id>/`, then follow each `registry` or `both` entry to its repo.
  Skip a registry id already seen. Report a child you cannot read, and go on.
- **References.** `<registry id>/<entry id>` names an entry anywhere.
- **Checking.** `tools/check.py` checks a registry's cards, parts included,
  and that its glossary is current. CI runs it on every push.

## Limits in 0.3

- A locator reads one field: it cannot add fields together, map one value
  to another (`sim` to `simulator`), or read a label that exists only in a
  directory name.
- A run gets one value per term, so a file with one row per variant gives
  one row, chosen by `where`.
- An inherited term cannot be unset; a part that cannot use it just finds
  nothing.
- Classical runs have no result kind of their own.

## Example

The Q8020-CFD result registry,
[q8020-cfd-result-reg](https://github.com/Q8020-CFD/q8020-cfd-result-reg),
defines its terms in `registry.md`, for example:

```yaml
terms:
  qubits:
    definition: logical circuit width, before transpilation
    unit: qubits
  two_qubit_gates:
    definition: two-qubit gates in one circuit after transpilation to
      gate_target; the median over a run's circuits when it has several
    unit: count
```

Its entry for TU Delft QCFD Lab's
[qlbm-hardware](https://github.com/QCFD-Lab/qlbm-hardware), whose runs are
single JSON reports, says where those values are:

```yaml
runs:
  files: qlbm-hardware-output/resource-estimates/*/reports/*.json
  exclude: [qlbm-hardware-output/resource-estimates/v2/**]
terms:
  result_kind: {value: estimate}
  qubits: {from: [{path: $.logical.num_qubits}]}
  two_qubit_gates: {from: [{path: $.transpiled.num_2q_ops}]}
```

Its own data repo, `q8020-cfd-experiments`, holds several kinds of
experiments, so eight part cards in `entries/q8020-cfd-experiments/` say where
each kind keeps its values, for example:

```yaml
part: "0.3"
id: burgers-hardware
parent: burgers
scope: ["results/burgers-ch-lbm/ch_hw*", results/burgers-ch-lbm/ch_smooth_movie_rerun]
terms:
  result_kind: {value: hardware}
  two_qubit_gates:
    from:
      - file: "q8020_analysis_*.json"
        path: "$.per_step_metrics[*].transpile.after.gate_counts.cz"
        reduce: median
```

The QC4PDE result registry,
[qc4pde-result-reg](https://github.com/qc4pde/qc4pde-result-reg), lists the
Q8020-CFD registry with `kind: registry` and
`url: https://github.com/Q8020-CFD/q8020-cfd-result-reg`.
