# Sweep TOML

The input to `q8020-sweep`. A commented example of every directive is
[tests/examples/all_directives_reference.toml](../tests/examples/all_directives_reference.toml).

```
q8020-sweep <file.toml> [group ...] [--set KEY=VALUE ...] [--dry-run | --dry-run-materialize]
```

## Layout

```toml
[global]                  # or [_global]: defaults for every group
_script = "python solver.py"
_inject_outdir = "-outdir"
"-nelem" = 5

[ideal]                   # a group with no keys of its own: one case

[sweep]                   # a group: four cases, sweep_0 .. sweep_3
"-cfl" = [1, 5]
"-shots" = [1024, 8192]
```

Every top-level table other than `[global]`, `[_global]` and `[stage]` is a
group. With `[stage.<name>]` tables the sweep is multi-stage (below), and
top-level groups are ignored.

## Keys

| Key | Passed to the solver as |
|---|---|
| `_name` | never: a directive (below), or your own template variable |
| `"-name"` | `-name <value>` |
| `name` | `--name <value>`, with underscores turned into hyphens |

`true` passes the bare flag and `false` omits it. A list that is not
expanded (one in `[global]`) is passed whole: `-name v1 v2`. The solver
arguments are appended to `_script`, then the `_inject_*` flags.

## Cases

- A case takes each key from its group, else from `[global]`.
- Lists expand only in a group's own table. Each list-valued key gives one
  case per value, several give their cross product, and the cases are named
  `<group>_<n>`. This holds for `_` keys too: `_case_postproc = ["a", "b"]`
  in a group makes two cases. A list in `[global]` is never expanded.
- `_trials = N` in a group's table runs each of its cases N times, in
  `<case>/trial_<i>_<id>/`. In `[global]` it has no effect.

## Templates

- `${NAME}` in any string is replaced by the `[global]` value of `NAME`,
  after `--set` is applied. Values may hold further `${...}`, resolved in
  turn; a cycle is an error, and an unknown name is left as it is. Group
  keys cannot be referenced.
- Any `_` key you add to `[global]` is a variable:

  ```toml
  _solver_venv = "./fvm_euler_1d_solver/.venv"
  _script = "source ${_solver_venv}/bin/activate && python solver.py"
  ```

- In a multi-stage sweep, `{{stages.<name>.run_dir}}` and
  `{{stages.<name>.slurm_job_id}}` refer to an earlier stage. An unknown
  stage or property is an error.

## Command line

- **Groups.** The groups named after the TOML run. With none named, every
  group runs except those whose name starts with `_`. An unknown name is an
  error, and in a multi-stage sweep a named group must exist in every stage.
- **`--set KEY=VALUE`**, repeatable, sets a `[global]` key before templates
  are expanded, and wins over group and case values of that key. `true` and
  `false`, in any case, become booleans; otherwise int, then float, then
  string. A bare `KEY` replaces `--KEY`, else `-KEY`, when `[global]` has
  one. Otherwise it is set as `KEY`, so it is passed as `--KEY`, and any
  `-KEY` or `--KEY` in a group is dropped. To set a single-dash group key,
  write `--set=-KEY=VALUE`: argparse rejects `--set -KEY=VALUE`.
- **`--dry-run`** prints every command and writes nothing.
  **`--dry-run-materialize`** also writes the invocation record and, in
  parallel mode, each case dir with its `pipeline_args.json` and, under
  SLURM, the sbatch file. It still runs nothing.

## Directives

Scope **G**: read from `[global]` only, so a group value is ignored. Scope
**C**: per case, so a group value overrides `[global]`.

### Run

| Key | Default | Scope | Meaning |
|---|---|---|---|
| `_script` | none | C | The solver command. A group with none is skipped, with an error message. It runs under `bash -c` when it holds `&&`, `\|\|` or `\|`. |
| `_env` | none | C | A venv. `source <env>/bin/activate &&` is put before the solver command, and the venv's packages are recorded before and after each case. |
| `_env_exports` | none | G | A table of environment variables for the solver. Locally and with `_slurm_interactive` they are set in its environment, with `$VAR` expanded against the sweeper's and unknown names left as they are; in an sbatch job they are `export` lines. |
| `_output_dir` | `./sweep_results` | G | Each sweep writes `<_output_dir>/<UTC date>/<workflow id>/`. |
| `_run_mode` | `sequential` | G | `sequential`, or `parallel`: concurrent local workers, or SLURM. |
| `_poll_interval` | 2 s | G | How often a local parallel or an interactive SLURM run checks its workers. |
| `_case_timeout` | none | C | Seconds per case. |
| `_trials` | 1 | group | Runs per case; see Cases. |
| `_postproc_venv` | none | G | A template variable that is also checked. If the directory is missing, a real run stops before writing anything; a dry run warns and uses the running Python's prefix. |

### Sweep context for the solver

| Key | Scope | The sweeper appends |
|---|---|---|
| `_inject_outdir` | C | `<value> <case dir>` |
| `_inject_experiment_id` | C | `<value> <experiment id>` |
| `_inject_workflow_id` | C | `<value> <workflow id>` |

### Hooks

| Key | Scope | Runs |
|---|---|---|
| `_case_preproc` | C | before each case |
| `_case_postproc` | C | after each case |
| `_group_postproc` | C | after a group's cases |
| `_final_postproc` | G | after the sweep |

- Each is a command or a list of commands. Put a list in `[global]`: a list
  in a group's table expands into cases. For several commands in one group,
  join them into one string with `&&`.
- The path of a JSON context file is appended to each command, as its last
  argument.
- A command holding `&&`, `||`, `|`, `$(` or a backtick runs under
  `bash -c`; any other is split on whitespace.
- Hooks run in the sweeper's environment, not `_env`, with the directory of
  the `_script` file on `PYTHONPATH`, and a timeout of 3600 s each.
- With `_run_mode = "parallel"`, `_group_postproc` and `_final_postproc` do
  not run. Their commands are printed to run by hand, or, under SLURM with
  `_slurm_postproc_job = true`, they run as a dependent job.

### SLURM

These apply only with `_run_mode = "parallel"`; otherwise the cases run
locally, one at a time. All are scope G except the two marked C. The sbatch
header is `-J q8020_sweep -A <project> -t <walltime> -N <nodes> -C nvme
-p <partition>`.

| Key | Default | Meaning |
|---|---|---|
| `_slurm` | false | Submit the cases as one sbatch job. |
| `_slurm_interactive` | false | With `_slurm`, run them with `srun` inside the current allocation instead of submitting. |
| `_slurm_project` | `<PROJECT_ID>` | Account. |
| `_slurm_partition` | `batch` | Partition. |
| `_slurm_walltime` | `02:00:00` | Wall time. |
| `_slurm_poll_wait` | 5 s | How long to poll `sacct` after submitting. |
| `_slurm_cores_per_task` | 1 | CPUs per case. |
| `_slurm_cores_per_node` | 64 | Packs `cores_per_node // cores_per_task` cases per node. |
| `_slurm_exclusive_node` | false | One node per case; the two keys above are then ignored. |
| `_slurm_tasks_per_case` | 1 | MPI ranks per case. Above 1, the job is sized for one case, `ceil(tasks_per_case / tasks_per_node)` nodes, and the cases run one after another. |
| `_slurm_tasks_per_node` | 8 | Ranks per node for those cases. |
| `_slurm_launcher` | `auto` | C. For cases of more than one rank, put `srun -N <nodes> -n <tasks_per_case> --ntasks-per-node=<tasks_per_node> [--gpus-per-task=<g>] --exclusive` before `_script`: `auto` does so unless `_script` already holds `srun`, `mpirun` or `mpiexec`, `srun` always, `none` never. |
| `_slurm_gpus_per_task` | none | C. Adds `--gpus-per-task` to that `srun`. |
| `_slurm_pack_venvs` | `[]` | Venvs to tar (again only when `lib/` is newer than the tarball), `sbcast` to each node's NVMe and activate there; the solver and hook commands are rewritten to match. |
| `_slurm_conda_archive` | none | A conda-pack tarball to `sbcast` to NVMe and activate, when `_slurm_pack_venvs` is empty. |
| `_slurm_postproc_job` | false | Run the group and final hooks as a second job that waits on the first. |
| `_slurm_postproc_dependency_type` | `afterok` | `afterok`, or `afterany` to run them even after a failure. |
| `_slurm_postproc_walltime` | `00:30:00` | Wall time of that job. |

Set `_slurm_tasks_per_case` and `_slurm_tasks_per_node` in `[global]`. The
job size reads them from `[global]` and the `srun` line from the case, so a
value set only in a group gives an `srun` of N ranks in a job sized for
cases of one.

## Multi-stage

```toml
[global]
_run_mode = "parallel"
_slurm = true

[stage.solve]
_script = "python solver.py"
[stage.solve.case_a]
"-nelem" = 5

[stage.post]
_script = "python analyze.py --input {{stages.solve.run_dir}}"
[stage.post.case_a]
```

- Stages run in TOML order, each in `<run dir>/<stage>/`. Stage names are
  letters, digits and underscores.
- A stage's own keys override `[global]` for that stage, and each of its
  sub-tables is a group, so `_env_exports` belongs in `[global]`.
- A SLURM stage waits on the stage before it with
  `--dependency=afterok:<job id>`. A local stage after a SLURM stage is an
  error.
