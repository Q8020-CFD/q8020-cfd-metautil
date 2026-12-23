# Results catalogs

A catalog is a git repo that points to data repos and to other catalogs. It
holds no data, and it never alters the repos it lists. Spec version 0.1.

## Terms

- **Data repo**: a git repo of runs, with each run's data and metadata kept
  together.
- **Run**: one directory holding one execution's metadata and outputs. A failed
  run may hold no results.
- **Experiment**: an optional directory that groups runs. The data repo
  decides whether to use one.
- **Catalog**: a git repo of cards. A data repo may be a catalog too.
- **Card**: a Markdown file, YAML front matter (structured) then a body (free
  text), as in Hugging Face dataset cards.

## Layout

```
catalog.md          the catalog's own card
entries/<id>.md     one card per data repo or catalog
schema/             JSON Schemas for the two kinds of front matter
tools/check.py      validates every card; CI runs it
```

A data repo that is also a catalog has this layout at its root, or at the
path its entry gives as `catalog_path`.

## Catalog card

| field | required | content |
|---|---|---|
| `catalog` | yes | spec version, `"0.1"` |
| `id` | yes | lowercase letters, digits, hyphens |
| `title`, `url` | yes | name; the catalog repo's URL |
| `license` | yes | SPDX id of the fallback license (see Rules) |
| `contact` | yes | an email or a URL |
| `publisher`, `description`, `keywords` | no | |

## Entry card

| field | required | content |
|---|---|---|
| `id` | yes | as above, equal to the file name |
| `kind` | yes | `data`, `catalog` or `both` |
| `title`, `url` | yes | name; the repo's URL |
| `access` | yes | `public`, `restricted` (ask `contact`) or `non-public` |
| `contact` | unless `public` | an email or a URL |
| `license` | no | SPDX id, copied from the data repo |
| `ref` | no | the branch, tag or commit described |
| `catalog_path` | no | where a `catalog` or `both` repo keeps its catalog |
| `conforms_to` | no | the run metadata convention, as a URL or a name |
| `layout` | no | where experiments and runs are, and what marks a run |
| `stats` | no | `experiments`, `runs`, `size_bytes`, `counted` (date) |
| `verified` | no | date the card was last checked against the repo |
| `publisher`, `description`, `keywords` | no | |

Other keys are allowed, and tools that don't know them ignore them. Field
names follow W3C DCAT 3 where it has one. The `access` values are the EU
access-rights vocabulary that DCAT-AP uses.

## Rules

- **License.** A data repo's own license governs its data. Where it states
  none, the catalog card's `license` applies, CC-BY-4.0 for Q8020-CFD, and the
  same license covers the catalog's text.
- **Access.** A catalog's visibility says nothing about its entries'. A public
  catalog may list private data, and its card says how to ask for access.
- **Crawling.** Read `catalog.md` and `entries/*.md`, then follow each
  `catalog` or `both` entry to its repo. Skip a catalog id already seen. Report
  a child you cannot read, and go on.
- **References.** `<catalog id>/<entry id>` names an entry anywhere.

## Example

The Q8020-CFD catalog,
[q8020-cfd-catalog](https://github.com/Q8020-CFD/q8020-cfd-catalog), lists one
data repo, `q8020-cfd-experiments`:

```yaml
---
id: q8020-cfd-experiments
kind: data
title: Q8020-CFD experiment results
url: https://github.com/Q8020-CFD/q8020-cfd-experiments
access: restricted
contact: https://github.com/Q8020-CFD/q8020-cfd-catalog/issues
conforms_to: https://github.com/Q8020-CFD/q8020-cfd-metautil/blob/main/docs/experiment_metadata_schema.md
layout:
  experiments: results/<code>/<experiment>/
  runs: directories under an experiment holding q8020_metadata_<id>.json
---
Free text: what it holds, how to clone it, how to ask for access.
```

A catalog above it, such as QC4PDE's, lists it with `kind: catalog` and
`url: https://github.com/Q8020-CFD/q8020-cfd-catalog`.
