# Running the sweeper

What `q8020-sweep` does when it runs, and what it leaves behind. The TOML it
reads is in [sweep-toml.md](sweep-toml.md).

## Where it is installed

`q8020-sweep` is a console script of this package and is usually not on
`PATH`. Call the copy in the checkout's venv,
`<checkout>/.venv/bin/q8020-sweep`, by its path. With an editable install it
runs whatever branch the checkout is on. Run the fvm sweeps from the
checkout's parent directory (the one that holds the solver, experiments and
metautil repos side by side), because their TOMLs use `./`-relative paths:

```bash
cd <parent>
./q8020-cfd-metautil/.venv/bin/q8020-sweep \
  q8020-cfd-experiments/aux/fvm_euler_1d_solver/fvm_cfl_sweeps.toml \
  --dry-run --set _postproc_venv=./q8020-cfd-metautil/.venv
```

## Dry runs

**`--dry-run`** prints every case's solver command and its pre/postproc
commands (sequential and parallel mode alike; in SLURM mode also the
venvs it would pack and the `#SBATCH` header) and writes nothing under
`_output_dir`.  With `_slurm_pack_venvs`, the commands are printed after
the NVMe venv rewrite (`/mnt/bb/$USER/venv_<i>`), i.e. as the compute
node runs them and as `--dry-run-materialize` writes them.  The
`Would launch: ... pipeline_args.json` lines name a file that a plain
dry run does not write; they are marked as such.  `_env_exports` are
listed too (`Env export:` lines locally, the sbatch `export` lines
under SLURM).

**`--dry-run-materialize`** (implies `--dry-run`) additionally writes
the run dir, the case dirs with `pipeline_args.json`, the
`q8020_sweep.sbatch` file (SLURM mode, with NVMe-rewritten commands)
and `q8020_sweep_invocation.json`, for inspecting what a real launch
would read; it still never runs the solver, a worker, `sbatch`, or packs
a venv.  (Behavior change 2026-10-15: before, a parallel or SLURM
`--dry-run` always wrote case dirs, `pipeline_args.json` and the sbatch
file.)

## Invocation record

Every sweep records how it was launched in
`<run_dir>/q8020_sweep_invocation.json` (written when the run dir is
created, so it survives a crash) and under the `invocation` key of
`q8020_sweep_meta<wf_id>.json`.  A multi-stage sweep writes it once,
in the base run dir, and embeds it once in the combined meta; each
stage's results carry an `invocation_ref` path instead.  Keys: `command_line`
(`sys.argv`, shell-quoted), `argv`, `python_executable`, `toml_path` (absolute) and
`toml_path_resolved` (symlinks resolved), `cwd`, `groups`, `overrides`
(the raw `--set` strings, before coercion), `start_time_utc` (ISO 8601),
`user` (username, hostname) and `metautil`: `version`, and `commit`,
`branch`, `dirty` with `commit_source: "git"` only when the running code
is the checkout itself (an editable install per `direct_url.json`, or
the module lives under the repo's `src/`).  A copy installed into
site-packages records `commit: null, commit_source: "installed"`, even
if its venv sits inside the repo; `"unavailable"` means editable but no
git.

## `_postproc_venv` check

If the TOML sets `_postproc_venv` (the
venv a `_case_postproc` command activates, e.g. `source
${_postproc_venv}/bin/activate && ...`) to a directory that does not
exist, a **real run stops before writing or launching anything**, with
an error naming the configured path, its absolute form and the remedy
(`--set _postproc_venv=<path>`).  A **dry run** only warns and shows the
commands with the running interpreter's environment (`sys.prefix`, the
venv `q8020-sweep` was started from) so the expansion can still be
inspected.  The fvm TOMLs set `_postproc_venv = "./.venv"`, a Frontier
umbrella venv that does not exist on the laptop; there, pass
`--set _postproc_venv=./q8020-cfd-metautil/.venv` (example above).

## Output details

The sweep meta `timestamp` field is UTC ISO 8601
(`2026-10-15T03:30:00Z`); before 2026-10-15 it was local time as
`%Y%m%d_%H%M%S`.

The `timestamp` field of each case's `q8020_params_<id>.json`, in every
mode, is UTC ISO 8601 with a `Z` suffix (`2026-12-21T20:52:07.123456Z`);
before 2026-12-21 it was naive local time with no offset.

Known issue (not fixed): the sweep meta file name is
`q8020_sweep_meta{workflow_id}.json` and the workflow id carries a
leading `_`, so on disk it is `q8020_sweep_meta_<8hex>.json` (e.g.
`q8020_sweep_meta_52d087d1.json`).  That name matches the fragment-file
pattern (`FRAGMENT_PATTERN` in `meta_fragment.py`) when the 8-hex id
happens to be all decimal digits (about 2.3 % of sweeps).  `metakeys` /
`q8020-harvest` directory walks then treat the run dir as a case dir
and do not descend into the real case dirs.
`q8020_sweep_invocation.json` has no id in its name, so it cannot match.

`<date>` is the sweep start date in **UTC** (`yyyy-mm-dd`).  Behavior
change 2026-10-15: earlier sweeps used the local date, so e.g. the
Frontier run submitted 2026-04-05T00:10Z landed under `2026-04-04/`.

When `_trials > 1`, trial directories are nested:

```
<experiment_id>/
    trial_0_<trial_exp_id>/
    trial_1_<trial_exp_id>/
    ...
```
