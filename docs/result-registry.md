# Result registries

A result registry (result-reg) is a git repo that points to data repos and to
other result registries. It holds no data, and it never alters the repos it
lists. Spec version 0.2; a 0.1 card is still valid.

## Terms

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
  text), as in Hugging Face dataset cards.

## Layout

```
registry.md         the registry's own card
entries/<id>.md     one card per data repo or registry
schema/             JSON Schemas for the two kinds of front matter
tools/check.py      validates every card; CI runs it
```

A data repo that is also a registry has this layout at its root, or at the
path its entry gives as `registry_path`.

## Registry card

| field | required | content |
|---|---|---|
| `registry` | yes | spec version, `"0.2"` (`"0.1"` still valid) |
| `id` | yes | lowercase letters, digits, hyphens |
| `title`, `url` | yes | name; the registry repo's URL |
| `license` | yes | SPDX id of the fallback license (see Rules) |
| `contact` | yes | an email or a URL |
| `publisher`, `description`, `keywords` | no | |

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
| `result_kinds` | no | the result kinds the repo holds, each once |
| `layout` | no | where experiments and runs are, and what marks a run |
| `stats` | no | `experiments`, `runs`, `size_bytes`, `counted` (date) |
| `verified` | no | date the card was last checked against the repo |
| `publisher`, `description`, `keywords` | no | |

Other keys are allowed, and tools that don't know them ignore them. Field
names follow W3C DCAT 3 where it has one. The `access` values are the EU
access-rights vocabulary that DCAT-AP uses.

## Rules

- **License.** A data repo's own license governs its data. Where it states
  none, the registry card's `license` applies, CC-BY-4.0 for Q8020-CFD, and
  the same license covers the registry's text.
- **Access.** A registry's visibility says nothing about its entries'. A
  public registry may list private data, and its card says how to ask for
  access.
- **Crawling.** Read `registry.md` and `entries/*.md`, then follow each
  `registry` or `both` entry to its repo. Skip a registry id already seen.
  Report a child you cannot read, and go on.
- **References.** `<registry id>/<entry id>` names an entry anywhere.

## Example

The Q8020-CFD result registry,
[q8020-cfd-result-reg](https://github.com/Q8020-CFD/q8020-cfd-result-reg),
lists its own data repo, `q8020-cfd-experiments`:

```yaml
---
id: q8020-cfd-experiments
kind: data
title: Q8020-CFD experiment results
url: https://github.com/Q8020-CFD/q8020-cfd-experiments
access: restricted
contact: https://github.com/Q8020-CFD/q8020-cfd-result-reg/issues
result_kinds: [hardware, simulator]
conforms_to: https://github.com/Q8020-CFD/q8020-cfd-metautil/blob/main/docs/experiment_metadata_schema.md
layout:
  experiments: results/<code>/<experiment>/
  runs: directories under an experiment holding q8020_metadata_<id>.json
---
Free text: what it holds, how to clone it, how to ask for access.
```

It also lists an external data repo, TU Delft QCFD Lab's
[qlbm-hardware](https://github.com/QCFD-Lab/qlbm-hardware): `access: public`,
`license: MPL-2.0`, `result_kinds: [estimate, simulator]`, `ref` pinned to a
commit, and one JSON file per run.

The QC4PDE result registry,
[qc4pde-result-reg](https://github.com/qc4pde/qc4pde-result-reg), lists the
Q8020-CFD registry with `kind: registry` and
`url: https://github.com/Q8020-CFD/q8020-cfd-result-reg`.
