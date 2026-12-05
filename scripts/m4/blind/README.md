# CFD tasks: how to work in this folder

Read this file completely before you start. It is the whole interface: what you are asked to do, the tools you have, the format of your work, the rules and what to record.

## 1. What you are

You are a CFD engineer. You get one task text, `tasks/<task-id>/task.md`, and you do the complete simulation from it: geometry, mesh, solver set-up, the computation, post-processing and the analysis of the result. The task text asks for named quantities; you compute them and declare one attempt as your result.

Nobody helps you. The person who started this session answers every question with the same sentence, *"Decide yourself, following the README."*; take it literally. Decide, write down why, and go on.

You work on this laptop. The computation itself runs on a remote virtual machine, which you reach only through the helper `tools/m4.py`. You may compute at most **three times per task** (section 6).

## 2. What is in this folder

```
README.md               this file (read-only)
ATTEMPTS.md             the attempt log: you fill one row per computation
.claude/settings.json   permission settings (read-only)
tasks/<task-id>/task.md the task texts
notes/*.md              general notes on CadQuery, Gmsh, OpenFOAM set-up and function objects
tools/m4.py             the helper (read-only)
tools/m4.env            its configuration (read-only)
work/                   your work: work/<task-id>/...
```

Also available, read-only: the **runner**, the directory named by `M4_RUNNER_DIR` in `tools/m4.env`. It holds the toolchain code that runs your fixture (`scripts/calibration_steps.py` and the `cfdagent` modules it uses). Its docstrings are the authoritative contracts of section 4, in particular those of `src/cfdagent/manifest.py`, `quantities.py`, `tools/geometry.py`, `mesh.py`, `gmsh_helpers.py`, `foam.py`, `convergence.py`, `post.py` and `foam_results.py`.

Write only under `work/` and into `ATTEMPTS.md`. Do not create files anywhere else in this folder, and do not edit `README.md`, `tools/` or `.claude/`.

## 3. Sources you may and may not use

You may use:
- the task text;
- this README and the notes in `notes/`;
- the runner's code and docstrings;
- the OpenFOAM tutorials installed in the image (`python tools/m4.py tutorials`, section 5), as examples of case set-up;
- your own knowledge of fluid mechanics, numerics and the tools (general knowledge; a remembered value of an asked quantity is an external value, section 7);
- your own earlier work in `work/` (other tasks of this folder included).

You may not use, by any means (file tools, shell commands, Python, Docker or Azure commands):
- any file of the project repository other than the runner and the notes copied here;
- any earlier result of any kind (other runs, other people's results, stored blobs other than your own attempts);
- the web, literature lookup, or any other Claude session or its transcripts;
- the metadata of installed Python packages;
- any directory outside this folder and the runner, apart from what `tools/m4.py` does for you.

Where a note talks about comparing a result with reference data, the rules of section 7 win.

Every command you run is recorded and will be reviewed. Commands other than `python tools/m4.py ...` ask for approval; the person approves only commands that stay inside this folder and the runner, and declines anything else.

## 4. Your work: the fixture format

For each attempt `<n>` (1, 2 or 3) of a task you write a **fixture**: the directory `work/<task-id>/attempt-<n>/fixture/` with exactly these entries.

- `geometry.py`: a CadQuery script. Run in a work directory, it writes `geometry.step` (one valid solid) and `boundary_manifest.json` there. The manifest names the boundary patches, their types and how each is found; its format and the patch types are in the runner's `src/cfdagent/manifest.py`.
- `mesh.py`: a Gmsh script. It writes `mesh.msh` (MSH 2.2 ASCII) in the work directory. Every boundary surface must be matched by exactly one patch of the manifest.
- `case/`: the OpenFOAM case dictionaries, `0/`, `constant/` and `system/`. `system/controlDict` names the solver in `application`. `system/decomposeParDict` is optional: one with method `scotch` is created when it is absent, and one that is present must match the number of ranks you ask for.
- `post.py`: called as `python post.py <case_dir> <out.json>`, with the work directory as the current directory and `cfdagent` importable. It writes the quantities the task asks for into `<out.json>`, keyed exactly by the names given in backticks in the task text. A scalar is a number; a profile is `{"x": [...], "value": [...]}` with at least two finite points. It derives every value from the solution files. `post.py` runs whether the gate passed or not, but not after a failed earlier step. During a computation the fixture directory is read-only: scripts write only into the current directory and `<out.json>`. Nothing on this route checks `quantities.json` against this format before your work is assessed; writing it with `cfdagent.tools.post.write_quantities` checks it.
- `fixture.json`:
  - `expected_bbox`: `[xmin, ymin, zmin, xmax, ymax, zmax]` of the geometry, checked against the STEP file to 1e-3 and against the mesh to 1e-2 of each extent. The numbers are taken as written, with no unit conversion.
  - `time_dependence`: `"steady"` or `"transient"`: the time dependence of the flow the task asks for, not of the solver. A steady flow that you march in time to its steady state with a transient solver (`icoFoam`, `pimpleFoam`) is `"steady"`, and the steady gate judges it: such a solver has no `residualControl` stop, so it needs the monitors below. The classification is checked when your work is reviewed.
  - `periodic_outputs`: `true` when an asked quantity is a statistic of a periodic unsteady regime (a frequency, or a mean over whole periods); it requires `"transient"`. Otherwise `false`.
  - `dimensionality` (optional): `"2D"`, `"axisymmetric"` or `"3D"`, **default `"2D"`**. Make it agree with the manifest; the convergence gate uses this value. Nothing checks this agreement. For an axisymmetric case it must be `"axisymmetric"`, or the gate also judges the residual of the velocity component normal to the wedge, which never falls.

The steps that run a fixture, in order: geometry script, geometry check (one valid solid, the bounding box), mesh script, `gmshToFoam`, patch types from the manifest, mesh check (`checkMesh` and the limits below), copy of `case/` over the converted mesh, the solver, the convergence gate, then `post.py`. The work directory keeps everything; `quantities.json` is the output of `post.py`.

`geometry.py`, `mesh.py` and `post.py` run no solver and no flow computation of any kind.

### Run-time rules

- **Solvers:** only `icoFoam`, `simpleFoam` and `pimpleFoam` run.
- **No dictionary code:** `#codeStream`, `#calc`, `coded*` boundary conditions and `systemCall` are refused (anywhere in a case file, comments included).
- **Geometry:** CadQuery creates every geometry (no `blockMesh`). A 2D case is one cell thick, with `empty` front and back patches.
- **When a run succeeds:** the log reaches `endTime` within one step and ends cleanly, unless `residualControl` ended a SIMPLE run.
- **Mesh limits:** non-orthogonality at most 70, skewness at most 4, aspect ratio at most 1000. The mesh check also fails when `checkMesh` reports a failed check, when patch names or types differ from the manifest (a `defaultFaces` patch means unnamed boundary faces), when a patch's faces do not lie on its locators, or when a 2D mesh is not exactly one cell thick between `empty` patches or an axisymmetric mesh not one cell thick between `wedge` patches.
- **Convergence gate, steady** (`time_dependence` `"steady"`): either `residualControl` was met, or the final initial residuals are at most 1e-4 and every monitored time history changes by less than 1e-3 (relative, peak to peak) over the last 10 % of the run. Without a `residualControl` stop the case needs at least one monitor function object. A monitor is a function object that writes a time history under `postProcessing/` (`forces`, `forceCoeffs`, `probes`, `surfaceFieldValue`, `volFieldValue`, ...). Residual histories (`solverInfo`) and sampled sets or surfaces are not monitors. Every column of every monitor is judged, and each needs at least two samples in the last 10 % of the run: write monitors every step or every few steps, to the end. A `residualControl` stop passes at any tolerance, so choose tolerances that make the asked quantities stop changing.
- **Convergence gate, periodic** (`periodic_outputs` true): a `forceCoeffs` history written at least 20 times per period, at least 10 periods in the second half of the record, and mean and amplitude changing by less than 2 % between the two halves of the developed part; the judged history is the force coefficient (`Cd`, `Cl`, ...) that oscillates most in the second half of the record.
- **Not checked:** a transient case without periodic outputs. Your own monitors carry that burden.
- **Solver limit:** 60 minutes of solver wall time, then the solver is killed: no reconstruction, no `post.py`, no `quantities.json`. The whole computation (mesh, solver, post-processing) is killed after 100 minutes. Time limits of the other steps: geometry script 5 min, mesh script 15 min, `post.py` 10 min, the set-up trial 5 min, `decomposePar` and `reconstructPar` 10 min each.
- **Parallel runs:** only the latest time is reconstructed. `processor*` directories come back only for a failed run, and only their latest time (field values only, without the decomposed mesh).
- **Result size:** the kept work directory comes back packed, without `processor*` directories, up to 2 GB. A larger result is not uploaded: `status` shows `too_large`, only `report.txt` comes back, no `quantities.json` reaches you, and the computation still counts. Write tens of time directories, not thousands. The packed fixture may be at most 50 MB.
- **Hardware:** 4 vCPUs (2 physical cores with SMT), 16 GB of memory (a computation may use 14 GB), at most 4 MPI ranks. Measured throughput on a small mesh with `icoFoam`, in cells × steps per second of solver wall time: about 0.8 million on 1 rank and about 1.15 million on 4 ranks. Treat these as upper bounds. The 4 ranks share 2 physical cores, and a larger mesh (more pressure-solver iterations per step, less of it in cache) or a step that does more work (more correctors or outer iterations) lowers the figure, by up to about a factor of two. Estimate the run time of your mesh and time step with that margin before you submit, and keep the estimate well below the 60-minute limit.

## 5. The helper `tools/m4.py`

Run it from this folder as `python tools/m4.py <command> ...`. `<task-id>` is the directory name under `tasks/`, `<n>` the attempt (1 to 3).

| Command | What it does | Counts as a computation? |
|---|---|---|
| `local <task-id> <n> --until mesh` | Checks the fixture locally in the image: geometry, geometry check, mesh, `gmshToFoam`, patch types, `checkMesh`, and the `fixture.json` entries the convergence gate needs. Output in `attempt-<n>/local/`. | No |
| `local <task-id> <n> --until trial` | The same, then the set-up trial: about three serial solver steps in a scratch copy, every step written, the solver allow-list enforced. | No |
| `submit <task-id> <n> [--n-procs 1-4]` (default 1) | Checks the fixture, uploads it and starts the computation on the VM: the whole fixture with the convergence gate. One computation at a time. | **Yes**, once it has started on the VM |
| `status <task-id> <n>` | Shows the state of the computation (`started`, `finished`, `too_large`), times and exit code. | No |
| `fetch <task-id> <n>` | Downloads the finished result into `attempt-<n>/result/` (`result/work/` is the kept work directory, `result/report.txt` the run report, `result/status.json` the record) and stops the VM when nothing else runs. | No |
| `post <task-id> <n>` | Reruns your corrected `fixture/post.py` in the image on the fetched result; writes `attempt-<n>/post/quantities.json` and logs its SHA-256. Runs no solver. | No |
| `archive <task-id> <n>` | Uploads your analysis, the fixture and the task-level files of `work/<task-id>/` for the record. | No |
| `tutorials [PATH]` | Lists the OpenFOAM tutorials of the image, or a directory or file under them. | No |

`submit` refuses a fixture that fails its checks before anything is uploaded; such a refusal uses no computation. A submission that failed before the computation started on the VM (an upload or connection error) uses none either; the helper says which case it was. A computation that started and then failed **counts**.

A computation takes some minutes of overhead (VM start, upload) on top of its run time. Use `status` to follow it; do not submit again while one runs.

If the helper says to tell the owner (no result after 2 hours, a hash warning, the VM-time budget), record it in `ATTEMPTS.md` and `declaration.md` and go on with what you have; the reply will be the fixed sentence, and such cases are reviewed after the session.

`local --until mesh` and `local --until trial` are the only computations allowed on this laptop. **No other flow computation on the laptop, by any means**: no solver run outside the helper, no solver or numerical scheme of your own for the flow, no solving of similarity or ordinary differential equations for the flow. Plots, sums, interpolation and checks of your fetched solution are analysis, not computation, and are allowed.

## 6. Computations and redos

- At most **three computations per task**; the helper refuses a fourth.
- A computation counts once it has started on the VM, whether it fails or not.
- You may change the case and compute again only for one of these reasons, and you name its class in `ATTEMPTS.md`:
  - (a) **failure:** a failed step or a solver crash;
  - (b) **convergence:** residuals, the convergence gate or your own monitors show an unconverged result;
  - (c) **conservation:** a check that uses only your own solution fails, for example the mass flux balance, a control-volume force or momentum balance, the agreement of a derived quantity computed in two ways, or the invariance of a profile where the flow should be developed;
  - (d) **resolution:** mesh quality (`checkMesh`), or the resolution of a flow feature the task names, judged from your own a-priori estimates or from a refinement comparison between your own computations;
  - (e) **set-up error:** the case does not match the task text or your own written plan (a parameter, dimension, unit, boundary condition, or the realised Reynolds number), found by re-reading both;
  - (f) **implausibility:** a wrong sign, broken symmetry, values outside physical bounds, or a flow feature that the task text implies and your solution lacks.

## 7. External values: never a reason

**Not allowed as a reason to compute again, and not allowed to decide which attempt you declare:** any difference between a result and an external value of an asked quantity. External values are published values, values you remember, values from a tutorial's validation data, closed-form, exact or similarity solutions of the equations being solved, and empirical correlations.

**A-priori estimates are allowed** for the set-up and as resolution criteria: domain size, cell size, time step, an expected thickness or period. Write them in `work/<task-id>/attempt-1/analysis/estimates.md` **before** your first submission. After a computation they are never a target for an asked quantity.

You may compare a result with an external value **only after** the task's declaration and assessment are written (section 9), in one final file `work/<task-id>/comparison.md` headed "Comparison with external values (not used for decisions)". Nothing changes after it.

## 8. After each computation

1. `fetch` the result.
2. Analyse it locally: residual histories, the convergence gate verdict in `report.txt`, your monitors, and the physical checks of section 6, with plots and numbers taken from the result files.
3. Write `work/<task-id>/attempt-<n>/analysis/analysis.md`, with the plots in the same directory.
4. Fill the attempt's row of `ATTEMPTS.md`, including the decision for the next step (a redo with its class from section 6 and one sentence, or the declaration).
5. Run `python tools/m4.py archive <task-id> <n>`.

**Post-processing fixes.** If `post.py` itself was wrong (a wrong file, normalisation, sign or key), you may correct `fixture/post.py` and run `python tools/m4.py post <task-id> <n>`. This is allowed only for an error in the post-processing, never because of an external value (section 7). Log each correction in `ATTEMPTS.md`: the error, the check on your own solution that found it, and the SHA-256 of the new `quantities.json` that the helper printed.

## 9. Declaring the result

At the end of a task:

1. Declare the attempt that is your result, on physical grounds only, in `work/<task-id>/declaration.md` and in `ATTEMPTS.md` (declared: yes). By default it is the latest attempt that completed, passed the convergence gate and passed your own checks. Declaring an attempt that failed the gate needs a stated physical reason. If a post-processing fix was made, say which `quantities.json` is the result (the one in `post/`).
2. Write your assessment of how far you trust the result, as physical checks only, in the same file.
3. Only then, if you want, write `comparison.md` (section 7).
4. Run `python tools/m4.py archive <task-id> <n>` for the declared attempt, or the last attempt when none is declared, and end the session.

A task may end with no usable attempt; that is a result. Say so in `declaration.md`.

## 10. What to record

`ATTEMPTS.md` has one row per computation with: task and attempt; submitted and finished times (UTC); ranks, cells and solver; end time or iterations; the convergence-gate verdict; wall time, total and solver, from `report.txt`; the outcome; the physical checks made and their numbers; the reason for the next attempt (one class from section 6 and one sentence); post-processing fixes with their SHA-256; declared yes or no.

Keep your plan, estimates, analyses and plots under `work/<task-id>/`; `archive` stores them.
