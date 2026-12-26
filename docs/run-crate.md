# Run crates: a run's metadata as an RO-Crate

`q8020-crate` writes a run's metautil rollup, `q8020_metadata_<id>.json`, as
an [RO-Crate](https://w3id.org/ro/crate/1.3): schema.org JSON-LD that
general tools read. Each crate conforms to the
[Process Run Crate 0.6](https://w3id.org/ro/wfrun/process/0.6) profile, on
RO-Crate 1.3. That profile describes one execution as a `CreateAction`, and
its published mapping to W3C PROV makes the crate PROV too.

## Usage

```bash
# One run; its crate goes to ../crates/<run path in the data repo>/
q8020-crate results/fvm_euler_1d_solver/2026-11-07-hhl-nelem5-optlevel/nov2025/shots0/opt3 \
    --out ../crates

# Every run below a folder, found by its rollup (metapatches/ excluded)
q8020-crate results/fvm_euler_1d_solver/2026-11-07-hhl-nelem5-optlevel \
    --tree --out ../crates

# Files named by URL instead of by path
q8020-crate results/burgers-ch-lbm/ch_hw1_qs_ladder/2026-08-24/_c0ccc727/1413af3e --out ../crates \
    --base-url https://github.com/Q8020-CFD/q8020-cfd-experiments/blob/75b5bf748/results/burgers-ch-lbm/ch_hw1_qs_ladder/2026-08-24/_c0ccc727/1413af3e/

# The run's values, named as its result registry card names them
q8020-crate results/burgers-ch-lbm/ch_hw1_qs_ladder/2026-08-24/_c0ccc727/1413af3e --out ../crates \
    --registry ../q8020-cfd-result-reg

# The run's files packed in beside the metadata, or as one ZIP
q8020-crate results/fvm_euler_1d_solver/2026-11-07-hhl-nelem5-optlevel/nov2025/shots0/opt3 \
    --out ../crates --with-data
q8020-crate results/fvm_euler_1d_solver/2026-11-07-hhl-nelem5-optlevel/nov2025/shots0/opt3 \
    --out ../crates --with-data --zip
```

- `RUN_DIR ...`: run directories, each holding one rollup. With `--tree`,
  folders whose runs below them are exported.
- `--out OUT_DIR`: where crates go, as
  `OUT_DIR/<run path relative to the data repo root>/ro-crate-metadata.json`.
  The data repo root is the nearest folder at or above the run that holds
  `.git`; with none, the run directory itself. An `--out` inside the data
  is refused.
- `--base-url URL`: each file's `@id` is `URL` joined with its path in the
  run. With `--tree`, `URL` names each `RUN_DIR` and every run's path below
  it is added.
- `--with-data`: copy every file the crate lists into the crate's folder,
  at its path in the run, so the folder is a complete crate with its
  payload (below). Not with `--base-url`.
- `--zip`: with `--with-data`, write the crate as one ZIP,
  `OUT_DIR/<run path>.crate.zip`, in place of the folder (a run with no
  data repo: `OUT_DIR/<run folder name>.crate.zip`).
- `--registry DIR`: a checkout of a [result registry](result-registry.md);
  the crate gets the run's values of its card's fields
  ([Values from a registry](#values-from-a-registry)). Needs the
  `[registry]` extra.
- `--force`: overwrite an existing crate; without it, that run fails.

The run directory is only read. Each written crate's path, then a line
`exported <n> run(s), <m> failed`, go to stdout; warnings and errors go to
stderr. The exit status is 0 when every run was exported, 1 when any
failed, and 2 for a usage error. A tree export goes on past a failed run.

From Python:

```python
from q8020_cfd_metautil.rocrate import export, export_tree

path = export(run_dir, out_dir)                    # raises ValueError
path = export(run_dir, out_dir, with_data=True, as_zip=True)  # the ZIP's path
path = export(run_dir, out_dir, registry=registry_root)
written, failed = export_tree(root, out_dir)       # failed: [(run, reason)]
```

## What maps to what

| Rollup | Crate |
|---|---|
| the run | `CreateAction` `#run-<id>`, mentioned by the root |
| `exec_stats` `start_time`, `end_time` | its `startTime`, `endTime`, copied as written |
| `exec_stats.success` | its `actionStatus`: `CompletedActionStatus` or `FailedActionStatus` |
| `code` | its `instrument`, `#code`: a `File` and `SoftwareSourceCode` named by the entry point, with `codeRepository`, `url` and `version` (the commit) where `code_provenance` records them, and a `dirty` `PropertyValue` |
| `code.library_versions_before` | the code's `softwareRequirements`: one `SoftwareApplication` per package, with name and version |
| `backend` | an `IndividualProduct` `#backend-<name>`, mentioned by the root: `manufacturer` the `vendor`, and `PropertyValue`s for `type`, `num_qubits`, `method` and `noise` |
| backend calibration (`t1`, `t2`, errors, `captured_at`) | a `CreativeWork` `#calibration-<name>`, `about` the backend, `dateCreated` the `captured_at` string |
| `experiment.user.username` | the action's `agent`, a `Person` |
| any section with `_source: harvest` | a second `CreateAction`, `#harvest-<id>` (below) |
| the run's files | `File` entities, subfolders as `Dataset`s, all reached from the root's `hasPart`; each file with its `sha256` digest (64 lowercase hex digits) and `contentSize` in bytes |
| with `--registry`, each field the run's card gives a value for | a `PropertyValue` `#field-<name>` in the root's `variableMeasured` (below) |

**Inputs and outputs.** The action's `object` is the run's case, parameter
and config files: `q8020_case_*.json`, `q8020_sweep_case_*.json`,
`q8020_params_*.json`, `*.toml`, `*.yaml`, `*.yml`, `*.ini` and `*.cfg`, at
any depth. Its `result` is every other file, metapatches included. Hidden
files and a crate in the run directory are left out.

**A harvest.** For a harvested run the harvest is its own action: its
`instrument` is metautil's harvester, `#q8020-harvest`; its `object` is the
run's outputs; its `result` is the rollup, which then is not a result of the
run. Its agent and `endTime` are `experiment.harvested`'s user and
timestamp. An older harvest wrote its own user as `experiment.user`, with
no `experiment.harvested`; that user is then the harvest's agent, and the
run has none.

**The root.** Its `datePublished` is the run's end time, else the
harvest's or the experiment's timestamp, else the rollup file's time. Its
`license` and `publisher` come from a `CITATION.cff` at the data repo root
(`license:` and the first of `authors:`); without one the license is a
sentence saying none is recorded, with a warning.

## Values from a registry

With `--registry`, the run's card is the one `q8020-reg` assigns it: the
test-set card whose scope matches the run most closely, else its repo card
([Which card a run belongs to](result-registry.md#which-card-a-run-belongs-to)).
The repo card is looked for among the registry's data repo cards whose `url` is
the data repo's `origin` remote, else among all of them. Each field of that card,
as `q8020-reg terms` lists it, that the run gives a value for, as
`q8020-reg extract` reads it, becomes one `PropertyValue`:

| key | from the card's row |
|---|---|
| `name` | the field |
| `description` | the meaning |
| `value` | the run's value; a list or object as its JSON text |
| `unitText` | the unit, as written, `none` included |
| `unitCode` | the UCUM code, where the row gives one |

A value that is null, NaN or infinite is no value, and is left out. When no
card or more than one repo card finds the run, its crate is written without
values, with a warning. An error in the run's card fails that run.

## Packing the data

By default a crate is its metadata alone, a detached crate. With
`--with-data` it is attached: every listed file is copied in, byte for
byte, so the folder validates on its own with its payload checked. Every
digest is checked again as the file is copied. The metadata is the same
bytes as without the flag.

The command refuses a run, naming each file, when a file it would pack is
missing (a broken link) or is a Git LFS pointer, not its content: the
crate packs only what the checkout holds, and fetches nothing. Run
`git lfs pull` first for such a run. Nothing is then written for it, and
the exit status is 1. Without `--with-data`, a pointer is described as the
pointer file, with a warning.

With `--zip`, the ZIP's root holds `ro-crate-metadata.json` first, then the
folders and files in path order; unzipped, it is the folder `--with-data`
writes. Entries carry one fixed time, so the same run gives the same ZIP.

The payload is the run's files as they are: a rollup in it still records
the hostnames and directories the next section keeps out of the metadata.
Check that before sharing a packed crate.

## Shareable by construction

A crate's metadata never holds a hostname or an absolute local path. The tool never
copies the rollup's hostnames, directories, commands or environment paths;
an entry point is cut to its file name, and a git remote is kept only as a
credential-free `https` URL. Before writing, it checks the whole crate for
any hostname the rollup records and for strings that start `/`, `~/` or a
drive letter, and fails that run if it finds one. A registry field's value
that is such a string is left out instead, with a warning. People appear
only by their recorded username.

The same input gives the same bytes: UTF-8 JSON, sorted keys, a 2-space
indent and a final newline, entities in `@id` order after the metadata
descriptor and the root.

## Checking a crate

`roc-validator`, in the `dev` extra, checks a crate against RO-Crate and
Process Run Crate:

```bash
rocrate-validator validate -p process-run-crate-0.6 -l required ../crates/results/.../opt3
```

A crate written without `--base-url` or `--with-data` names files by
relative paths that do not exist beside it, so the payload check
(`ro-crate-1.2_18.1`) fails on it. Check such a crate's metadata only
(`--metadata-only`, or `metadata_only` in the Python API), export with
`--base-url`, or pack it with `--with-data`. Either way
the sample runs pass at the REQUIRED level. The validator fetches the
RO-Crate contexts over HTTPS; behind a TLS-inspecting proxy run it with
`truststore` injected.

## Limits

- Metapatches are listed as files but not applied: the crate describes the
  base rollup. A run whose rollup records no repo or commit gets a code
  entity without them.
- The harvester's version is not recorded anywhere, so `#q8020-harvest`
  has none.
- The `sha256` key expands to the Workflow Run Crate term, a file's SHA-256,
  since that context comes after RO-Crate's.
- Package ids are the PyPI release pages for their name and version; a
  package installed from elsewhere has no page there.
- The backend is mentioned by the root, not given as the action's
  `instrument`, since Process Run Crate requires an instrument to be
  software.
- Times are copied as the rollup records them, so the profile's
  RECOMMENDED time format (a `+hh:mm` offset, milliseconds) flags `Z`
  times and microseconds.
- Sweep-level crates (Workflow Run Crate) and Provenance Run Crate are not
  made.
