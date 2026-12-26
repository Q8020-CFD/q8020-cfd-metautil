# q8020-cfd-metautil

Metadata capture, harvesting, and analysis for quantum CFD experiments. (Likely also useful for PDE experiments in general and perhaps other quantum use cases too.)

Here are helper methods to snap useful info from common objects, e.g. a quantum backend, a virtual environment, the running of a solver, an iteration therein.

## Contents

- [Metadata Harvesting with Open and Closed Box Codes](#metadata-harvesting-with-open-and-closed-box-codes)
  - [Open box](#open-box)
  - [Closed box](#closed-box)
- [Metadata Categories](#metadata-categories)
- [Modules](#modules)
- [Sweeper](#sweeper)
  - [TOML format](#toml-format)
  - [Output structure](#output-structure)
- [Other docs](#other-docs)
- [License](#license)

Console scripts installed by this package:

- `q8020-sweep` -- run a TOML-described sweep (see [Sweeper](#sweeper)).
- `q8020-sweeper` -- alias of `q8020-sweep`.
- `q8020-harvest` -- harvest metadata from a closed box solver's outputs
  (see [Closed box](#closed-box)).
- `q8020-reg` -- draft a repo card or a test-set card from its data, check
  a result registry's cards and check them against their data, migrate a 0.5
  registry, and list a card's fields and extract its runs' values (needs the
  `[registry]` extra;
  see [docs/result-registry.md](docs/result-registry.md)).
- `q8020-crate` -- write a run's metadata as an RO-Crate (see
  [docs/run-crate.md](docs/run-crate.md)).


## Metadata Harvesting with Open and Closed Box Codes

An **open box** code calls the capture helpers directly. A **closed box**
code runs on its own, and its metadata is **harvested** afterwards from its
outputs by a harvester written for that code. LLMs are good at writing a
harvester from a typical run's outputs and logs; the chattier, the better.

### Open box

```python
from q8020_backend_utils.ibm.backend_meta import make_backend_meta
from q8020_cfd_metautil.meta_fragment import (
    make_code_meta,
    write_artifacts,
    write_backend,
    write_code,
)

write_code(case_dir, make_code_meta("hhl", __file__, run_args=vars(args)))
write_artifacts(case_dir, {"transpile_passes": transpile_info})
write_backend(case_dir, make_backend_meta(backend, shots=1024))
```

Every builder takes `**extras` for algorithm- or backend-specific fields.
metautil defines the `BackendMeta` shape but extracts nothing from vendor
objects; extractors such as `make_backend_meta` live in
`q8020-backend-utils`, which keeps Qiskit out of metautil's dependencies.

### Closed box

```bash
q8020-harvest --source /data/runs/2025-11-11 \
    --harvester ./fvm_euler_1d_solver_harvester.py --dest /tmp/harvest-out
```

`q8020-harvest` finds case dirs under `--source`, calls the harvester's
`generate_metadata(outdir, experiment_id, write_dir)` on each, and rolls
the fragments up into `q8020_metadata_<experiment_id>.json`. Without
`--dest` it writes next to the source.

A harvest runs after the run, often on another machine, so it records its
own user, host and UTC time under `experiment.harvested` and never as the
run's. Say what it cannot see:

```bash
q8020-harvest --source /data/runs/2025-11-11 --harvester ./h.py \
    --run-host frontier --run-user someone --run-time 2025-11-11 \
    --code-dir ~/src/fvm_euler_1d_solver
```

- `--run-host`, `--run-user`: the run's `experiment.user.hostname` and
  `.username`. Without them `experiment.user` is null, with a warning.
- `--run-time`: the run's `experiment.timestamp`, an ISO 8601 date
  (`2025-11-11`) or date-time; a date-time is stored in UTC with a `Z`
  suffix, one with no offset taken as UTC. Without it the timestamp is
  null, with a warning; anything not ISO 8601 exits non-zero before any
  file is written. The three run options apply only with `--harvester`.
- `--code-dir`: the solver checkout. Its commit and dirty state go in each
  case's `code` section as `code_provenance`, with `captured_at_harvest:
  true`, since the checkout may have moved since the run; the full record
  is `q8020_code_provenance.json` at the harvest root. A missing path or
  one that is not a git checkout gets a null `commit` and an `error`, and
  the harvest goes on.

The rollup warns, naming the case dir, when a case has no backend section
or one with no `name`, `type` or `noise`. Values from the fragments, such
as a vendor's calibration time with its offset, are kept as written.

With no harvester it gets only the fragments the solver wrote, stdout JSON
(as `results`) and an artifact inventory. The required **experiment**,
**case** and **code** sections must come from a harvester or from an
orchestrator such as `q8020-sweep`. A harvester may also have to fetch what
the run never recorded, such as backend calibration. The categories below
are a guide, not a formal spec; an LLM can map between name spaces.


## Metadata Categories

Eight top-level categories:

| Section | Required fields | Content |
|---|---|---|
| **experiment** | `name` (ID, timestamp, user auto-generated) | Run identification |
| **case** | `name` + `**extras` | Problem definition (e.g. matrix, RHS, dimension) |
| **code** | `algorithm`, `entry_point` | Algorithm, environment, library versions |
| **backend** | (extracted from object) | Execution target -- simulator or hardware |
| **artifacts** | -- | Circuit details, transpilation, file inventory |
| **exec_stats** | -- | Timing, exit code, success flag |
| **results** | -- | Solution vectors, per-iteration data |
| **analysis** | -- | Fidelity, error norms, quality metrics |

The first four sections are expected for a complete record; the last
four are optional.  Within each section very few fields are
structurally required -- the schema and method signatures stay open to algorithm- and backend-specific data: cases, codes, and backends vary, and
records may come from closed boxes or older tool versions. "Record the raw
tracks, fix it in the mix."

Flattened keys follow the pattern `section.index.field`, e.g. when there is a metadata field per iteration as in `backend.0.name`, `results.0.fidelity`.



See [Other docs](#other-docs) for the full schema and more.



## Modules

All under `q8020_cfd_metautil`. `sweep_worker` and `sweep_postproc` are
internal entry points the sweeper launches; don't call them directly.

**`meta_fragment`** -- the schema and fragment I/O; the open box API.
- `make_experiment_meta(name, experiment_id=None, workflow_id=None,
  timestamp=None, user=None)` (timestamp and user default to now and this
  process; a harvester passes the run's),
  `make_case_meta(name, **extras)`,
  `make_axequalsb_case(name, matrix, rhs, dimension, condition_number, **extras)`,
  `make_code_meta(algorithm, entry_point, run_args=None, **extras)`:
  section dict builders.
- `write_<section>(outdir, data, index=0, experiment_id=None) -> Path`, one
  per section, and the generic `write_fragment(outdir, section, data, ...)`;
  `read_fragments(outdir)` reads them back.
- `BackendMeta`: the `TypedDict` a vendor extractor fills in (`name`,
  `vendor`, `type`, `noise` required; t1/t2 in microseconds).
- `generate_experiment_id()`, `generate_workflow_id()`, `make_user_meta()`,
  `make_library_meta()`; `VALID_SECTIONS`, `FRAGMENT_PATTERN`.

**`args`** -- shared argparse groups for solver scripts. Each takes a parser:
`add_id_args` (`--experiment-id`, `--workflow-id`), `add_output_args`
(`--outdir`), `add_noise_args` (`--t1`, `--t2`), `add_backend_args`
(`--backend`, `--coupling-map`, `--backend-type`), `add_execution_args`
(`--shots`, default 0 = statevector; `--seed`), or all of them plus
`--optimization-level` via `add_standard_quantum_args`.

**`harvest`** -- the closed box path; `q8020-harvest`.
- `harvest_metadata(outdir, read_only=False, label=None)`: roll a case
  dir's fragments up into one record, with its warnings.
- `run_solver_harvester(outdir, harvester_path, experiment_id=None,
  write_dir=None, run_host=None, run_user=None, run_time=None)`: run a
  `--harvester` module's `generate_metadata()`.
- `capture_harvest_code_provenance(code_dir, record_dir)`,
  `write_harvest_code_fragment(write_dir, data, experiment_id=None)`: the
  `--code-dir` capture.

**`sweep`** -- the sweeper; `q8020-sweep`. Usable as a library too:
`run_sweep(toml_path, script, dry_run=False, group_filter=None,
overrides=None, ...)`, `load_sweep_config(toml_path)`,
`expand_case_lists(case_id, case_params)`, and
`run_single(command, case_dir, experiment_id, workflow_id, ...)` to run
one command with full metadata capture.

**`code_provenance`** -- which solver code a sweep ran.
`capture_code_provenance(code_dir, run_dir, exclude=None)` writes
`q8020_code_provenance.json` (git commit, patch and untracked archive, or a
content hash); `load_for_case(case_dir)` finds it from a case;
`strip_url_credentials(url)` keeps tokens out of metadata.

**`compare`**, **`metakeys`** -- analysis, run with `python -m`.
`compare` tabulates which flattened keys differ across cases (`flatten`,
`compare`, `render_table`); `metakeys` reports per-key coverage across
cases (`collect_key_counts`).

**`rocrate`** -- `q8020-crate`. `export(run_dir, out_dir, base_url=None,
force=False, registry=None)` writes a run's `ro-crate-metadata.json`, with
its card's field values when `registry` names a result registry, and returns its
path;
`export_tree(root, out_dir, ...)` does every run below *root* and returns
the written paths and the `(run, reason)` failures. See
[docs/run-crate.md](docs/run-crate.md).

## Sweeper

`q8020-sweep` (alias `q8020-sweeper`) runs solver cases described in a
TOML file. List-valued parameters expand into one case per value. Each
case can have pre- and post-processing steps (e.g. a results plot) and
its own venv. The sweeper snapshots the environment before and after each
case, writes the experiment, case and code fragments, and times its own
overhead apart from the solver's.

```
q8020-sweep <config.toml> [group ...] [--dry-run | --dry-run-materialize] [--set KEY=VALUE ...]
```

```bash
q8020-sweep sweep.toml                         # all groups but _-prefixed ones
q8020-sweep sweep.toml ideal shots             # only these groups
q8020-sweep sweep.toml _smoke --dry-run        # print commands, write nothing
q8020-sweep sweep.toml --set _output_dir=/tmp/test
```

`q8020-sweep` is usually not on `PATH`; call
`<checkout>/.venv/bin/q8020-sweep` by its path.

Groups, `--set` and every TOML key are defined in
[docs/sweep-toml.md](docs/sweep-toml.md). Dry runs, the invocation
record, the `_postproc_venv` check and output details are in
[docs/sweeper.md](docs/sweeper.md).

### TOML format

[docs/sweep-toml.md](docs/sweep-toml.md) defines the sweep TOML: its
layout, how keys reach the solver, list expansion, `${VAR}` templates,
groups and `--set`, every `_` directive with its default and scope, and
multi-stage sweeps.
[tests/examples/all_directives_reference.toml](tests/examples/all_directives_reference.toml)
is a commented example of every directive.

```toml
[global]
_script = "python solver.py"
_inject_outdir = "-outdir"
"-nelem" = 5

[sweep]
"-cfl" = [1, 5, 10, 25]    # one case per value
```

### Output structure

```
<_output_dir>/<date>/<_workflow_id>/
    q8020_sweep_meta<wf_id>.json    # overall sweep metadata
    q8020_sweep_invocation.json     # command line, cwd, --set, commit
    q8020_code_provenance.json      # which solver code ran
    code/                           # only when needed: patch / source archive
    q8020_expanded_cases.json       # all parameter combinations
    q8020_<config>.toml             # copy of input TOML
    <experiment_id>/                # one per case
        q8020_params_<exp_id>.json
        q8020_stdout_<exp_id>.txt
        q8020_stderr_<exp_id>.txt
        q8020_metadata_<exp_id>.json
        ...solver artifacts...
```

`<date>` is the sweep's start date in UTC. With `_trials > 1`, each case
dir holds `trial_<n>_<trial_exp_id>/` subdirs. More in
[docs/sweeper.md](docs/sweeper.md#output-details).


## Other docs

| File | What it is | Feed to an LLM? |
|---|---|---|
| [docs/result-registry.md](docs/result-registry.md) | Result registries: repos of cards that point to data repos and other result registries; a guide, then the format reference | Yes, when drafting, writing or checking a repo card or a test-set card, or extracting a card's values |
| [docs/run-crate.md](docs/run-crate.md) | `q8020-crate`: a run's metadata as an RO-Crate, and how each section maps | Yes, when reading or checking a crate |
| [docs/experiment_metadata_schema.md](docs/experiment_metadata_schema.md) | Schema philosophy and the field-by-field schema | Yes, when writing a harvester or mapping another code's names onto the schema |
| [docs/llm-metadata-review.md](docs/llm-metadata-review.md) | Instructions for an LLM reviewing a case dir for completeness | Yes, as is: it is written as the prompt |
| [docs/metapatches.md](docs/metapatches.md) | Write-once grooming: patch layout, shape and merge order | Yes, when an LLM writes or applies patches, usually with the review doc |
| [docs/sweeper.md](docs/sweeper.md) | Running the sweeper: install, dry runs, invocation record, output details | Yes, when debugging a sweep or reading its run dir |
| [docs/sweep-toml.md](docs/sweep-toml.md) | The sweep TOML format and its directives | Yes, when asking for a sweep TOML; add [tests/examples/all_directives_reference.toml](tests/examples/all_directives_reference.toml) |

## License

Apache-2.0, Copyright 2026 Q8020-CFD. See [LICENSE](LICENSE) and
[NOTICE](NOTICE).
