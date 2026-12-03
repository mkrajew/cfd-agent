# M4 Claude Code Blind Arm Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. **Each task runs in its own session** (owner's rule). **Task 4 is different:** blind Claude Code sessions do it. The owner starts them by hand in a folder outside the repository, and they never read this plan.

**Goal:** For the seven M3 tasks, let a fresh, blind Claude Code session act as the CFD engineer: geometry, mesh and set-up on the laptop, computation on the project VM, analysis on the laptop, at most three computations per task. Then score its declared results with the deterministic Scorer and report them as a third arm beside the pipeline arms of M1-M3.

**Architecture:**
- The blind session writes, per task, a directory in the format of a hand-written calibration fixture.
- A small tested helper in the blind folder packs it and uploads it to a new blob container. It then calls a fixed script on the VM. That script runs `scripts/calibration_steps.py`, the compute steps of `run_calibration.py` split out by Task 1 with no scoring code, in the frozen image (no Scorer, no `benchmarks/` on that path), and uploads the kept work directory and the report.
- The coordinating session later scores the declared attempt's `quantities.json` with the new **score-only mode**, without recomputing.
- `src/` stays at `v0.3.0`.

**Tech Stack:** unchanged.
- Python 3.12, uv, pytest, ruff.
- The image `ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8` (tag `v0.3.0`): OpenFOAM ESI v2512, Gmsh, CadQuery, PyVista.
- Azure CLI (`az vm run-command`, `az storage blob --auth-mode login`), Bicep, the VM's managed identity.
- Python and PowerShell 7 on the laptop.

**Spec:**
- `docs/adr/0011-m4-claude-code-blind-arm.md` (proposed 2026-12-02; points 1-3 are the owner's decisions).
- `docs/design/2026-10-28-cfd-agent-design.md` sections 9.2, 11, 12 and 14.2, as amended by ADR-0011.
- Inputs:
  - `scripts/run_calibration.py`;
  - `tests/fixtures/handwritten/*/fixture.json`;
  - `src/cfdagent/tools/{geometry,mesh,foam,convergence,post}.py`, `src/cfdagent/manifest.py`, `src/cfdagent/quantities.py`;
  - `src/cfdagent/prompts/case_setup.md`, for the run-time rules the pipeline agents were told;
  - `infra/modules/{roles,storage}.bicep`;
  - `docs/runbooks/m3-campaign.md`, sections 3 and 7;
  - ADR-0010.
- Format model: `docs/superpowers/plans/2026-11-26-m3-fixes-and-gpt-5-4-campaign.md`.

## Global Constraints

- **Language.** Everything in the repository is English. Claude talks to the owner in Polish.
- **Code style and tests.** Python 3.12, `uv`, `ruff` line length 100, `pytest --strict-markers`. Default tests (`tests/unit`) need no Docker, no network and no Azure.
- **The frozen pipeline is untouched.**
  - No change to `src/`, `docker/`, `benchmarks/`, prompts or notes.
  - The VM computes in the image `ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8`.
  - Changes are limited to three places:
    - `scripts/run_calibration.py` and the new `scripts/calibration_steps.py` (Task 1);
    - the new `scripts/m4/` (Task 2);
    - in `infra/`, only one new blob container `m4-blind` and its role assignments (Task 2), plus the milestone names in `scripts/github-setup.sh` (Task 2).
  - `git diff 0c6b2e8 <runner-commit> -- src` must stay empty (Task 2 checks it).
- **Toolchain rules.**
  - OpenFOAM ESI v2512.
  - At most 4 MPI ranks. The VM is a `Standard_D4as_v4`: 4 vCPUs, which are 2 physical cores with SMT, and 16 GB of memory.
  - CadQuery creates every geometry; no blockMesh.
  - 2D cases are one cell thick with `empty` front and back. The mesh gate of `run_calibration.py` enforces this as the pipeline does.
- **Blindness** (ADR-0011 point 2). The blind sessions:
  - never see anything in B3;
  - never see a Scorer result;
  - are never resumed after scoring starts.
- **At most three computations per task.**
  - Every computation that started on the VM counts, failed ones included.
  - Redo only for the reasons of B5.4.
  - Nothing is changed after the Scorer has run.
- **Generality set.**
  - No session reads `benchmarks/generality/**` with the Read tool while the deny rule is in place. Files are copied and hashed by command only.
  - Only the owner lifts and restores the rule (Task 6).
  - Nothing learned from M4 flows into `src/` (design 9.1, ADR-0010 point 5).
- **No session edits the repository's `.claude/settings.json`.** The blind folder's own `.claude/settings.json` (outside the repository) is a different file.
- **Nothing identifying in the repository.**
  - No secrets, keys, subscription IDs, IP addresses, e-mail addresses, account names or local profile paths in the repository.
  - Scripts take the storage account, resource group, VM name and folder paths as parameters or environment variables. The plan writes `%USERPROFILE%` for the laptop's home folder.
  - No simulation results, transcripts or plots in git: they go to blob storage.
- **Azure.**
  - CLAUDE.md rule 4 applies.
  - **M4 envelope: at most $5** (D2), for VM time and storage. It comes from the unused part of the M3 envelope, not from the reserve.
  - The budget guard of Task 2 stops new computations at 19 VM-hours.
  - The `m4-blind` container and its roles are created inside `rg-cfdagent` under the standing approval, at $0.
  - Never touch the `runs` container.
- **Workflow.**
  - Conventional commits; one branch per task, from the current `main`.
  - Each PR states what, why, how verified and the Azure cost impact.
  - The main session merges after green CI and approving reviews (ADR-0009).
  - Commit trailer and PR footer as in CLAUDE.md rule 2.
- **Lean workflow.**
  - Subagents run on Sonnet: implementers `high`, reviewers `xhigh`.
  - Minor findings are deferred; at most two fix rounds.
  - `cfd-reviewer` reviews physics and everything the blind session reads (the blind README and the rules).

**Session start** (Tasks 1-3, 5-7): read `CLAUDE.md`, this plan's header and the task, and the files the task names; run `git status`; branch from the current `main`.

**Standard close** (code and docs tasks):
1. `uv run pytest`.
2. `uv run ruff check . && uv run ruff format --check .`.
3. `code-reviewer` on the diff with the spec only, plus `cfd-reviewer` where the task is marked `[cfd]`. A `changes` or `reject` verdict blocks the PR.
4. Commit and write the PR description.

## Decisions for the owner

All five were approved as recommended by the owner at gate G1 on 2026-12-03 ("Tak, zatwierdzam"; ADR-0011 status).

| # | What | Recommendation | Blocks |
|---|---|---|---|
| D1 | Approve **ADR-0011** and this plan (gate G1) | Approve | everything |
| D2 | **M4 envelope** for VM time and storage | **At most $5**, from the unused part of the M3 envelope (about $60 approved, about $20 expected spent), not from the reserve. Of the $100 credit, M0-M2 used $27.54 and M3 about $20. The fixed cost of about $8.6 a month comes on top. The helper refuses new computations past 19 VM-hours (about $4.00) and asks the owner | Task 2 |
| D3 | Model of the blind sessions (a recommendation; the owner decided "Opus-class") | `claude-opus-5-5`, reasoning effort `high`, recorded per session | Task 4 |
| D4 | Give the blind sessions the seven general knowledge notes of `v0.3.0`: `src/cfdagent/knowledge/notes/*.md` without its `README.md`, which describes pipeline tools | **Yes.** The pipeline agents had them, so both arms start from the same written knowledge. The notes are general by the generality rule, but some carry development experience (for example item 11 of `steady-solver-setup.md`). The README says B5 overrides any note text about comparing with a reference, and the report names those notes | Task 3 |
| D5 | One blind session per task, or one for all seven | **One fresh session per task**, in the order `cavity-re100`, `cavity-re1000`, `pipe-re500`, `cylinder-re20`, `cylinder-re100`, `step-re100`, `flat-plate-re1e5`. A session may read the blind folder's earlier work (the same arm); the report says the generality sessions could | Task 4 |

## Blind protocol

### B1. Where

- **The blind folder** is `%USERPROFILE%\m4-blind`. It is outside the repository and outside the projects folder. As a result:
  - no repository file is visible from it;
  - no `CLAUDE.md` of a parent directory is loaded;
  - Claude Code's auto-memory for it is new and empty.
- **The laptop runner** is in `%USERPROFILE%\m4-runner\<commit>`, read-only to the session. It holds only the modules that the compute, mesh-only and trial paths import, found by an import trace (Task 2) and committed as `scripts/m4/runner_files.txt`: `scripts/calibration_steps.py` (never `run_calibration.py`, which holds the scoring code), `cfdagent.manifest`, `cfdagent.quantities`, `cfdagent.tools` and what they import. It leaves out `bench/`, `cli.py`, `agents/`, `prompts/`, `knowledge/`, the orchestrator, `storage/` and `llm/`, and it has no `benchmarks/`. The B6 forbidden-string scan covers it.
- **The VM runner** is in `/opt/m4-runner/<commit>`. The coordinating session installs the VM script there (Task 2); the blind folder never sends code to the VM.
- **Starting a session:** the owner starts each blind session by hand in the desktop app on the blind folder. It is **not** started from a session of this project's family, because a started or forked session would carry this conversation's context and a shared notes folder.

### B2. What the folder holds, and nothing else

```
m4-blind/
  README.md                 the interface (scripts/m4/blind/README.md)
  ATTEMPTS.md               the attempt log, from scripts/m4/blind/ATTEMPTS.template.md
  .claude/settings.json     the backstop rules (scripts/m4/blind/settings.json)
  tasks/<task-id>/task.md   the seven task texts, byte-identical copies
  notes/<note>.md           the seven general knowledge notes of v0.3.0 (D4)
  tools/m4.py               the laptop helper (scripts/m4/m4.py)
  tools/m4.env              configuration, written by Task 3, never committed
  work/                     empty; the blind session writes work/<task-id>/attempt-<n>/
```

- The task ids are the benchmark ids. They name nothing a task text does not.
- The development texts come from `benchmarks/<id>/task.md`.
- The generality texts come from `benchmarks/generality/<id>/task.md`. They are **copied with `cp` and compared by hash only, never opened with the Read tool**.
- The only project code the blind session may read is the laptop runner (B1) and the notes.
- The B4 deny rules have to name where the repository is, so the session can learn its location. The audit is the control for that.

### B3. What the blind session never sees

**In the repository: every file**, except the task texts and notes copied into the folder and the runner export. That includes in particular:
- `benchmarks/*/reference/`, every `benchmark.toml`, every `make_reference.py`, every `README.md` under `benchmarks/` (the generality set included);
- `tests/`, with `tests/fixtures/handwritten/` and the `handwritten/` directories of the generality set (calibration solutions written with knowledge of the references);
- `docs/`: the design document (its section 9 names the reference sources), the ADRs, the plans, the journal, the release notes, the runbooks and the carry-over files;
- the README and its Validation section.

**Outside the repository:**
- the VM's checkout `/opt/cfdagent-src` and its run directories;
- the blob container `runs` (M1-M3 results) and the campaign logs;
- the `cfdagent` package metadata in the image, whose `METADATA` holds the `v0.3.0` README with its Validation section;
- `%USERPROFILE%\.claude\` (other projects' memory and transcripts, `history.jsonl`, file history, plans, todos) and `%LOCALAPPDATA%\Claude-Data\` (the desktop app's session notes);
- scratchpads of earlier sessions and any local download of M3 results;
- the project's GitHub repository, other Claude Code sessions and their transcripts, artifacts, and the web.

**In the image's OpenFOAM tutorials:**
- Any validation data found there (Task 3 Step 3 lists it) counts as a published value under B5.5.
- The session may read the tutorials as examples of set-up, as the pipeline agents could.

**What the blind README says about it:** it states this list in general words ("no file of the project repository except the runner and the notes in this folder, no earlier results, no web, no other sessions, no installed package metadata"). It does not name what the references are.

### B4. Backstop settings

The file is `m4-blind/.claude/settings.json`.

**Allow:**
- `python tools/m4.py *`;
- the file tools inside the blind folder;
- `Read`, `Glob` and `Grep` in the laptop runner. `Edit` and `Write` there are denied, and `local` mounts it read-only.

**Deny:**
- `WebFetch`, `WebSearch` and the built-in browser tools;
- every MCP server's tools;
- the session-management tools: `ListAgents`, `SendMessage`, `mcp__ccd_session*`, `mcp__ccd_session_mgmt__*`, the artifact tools;
- `Read`, `Edit`, `Write`, `Glob` and `Grep` under the repository, `%USERPROFILE%\.claude\` and `%LOCALAPPDATA%\Claude-Data\`. They are written as home-relative rules (for example `Read(~/.claude/**)`), so the committed template holds no profile path and B6 can compare bytes;
- `Edit` and `Write` on the folder's own `tools/**`, `README.md` and `.claude/**`;
- in Bash and PowerShell, these command prefixes: `az`, `gh`, `git`, `ssh`, `scp`, `docker`, `curl`, `wget`, `pip`, `Invoke-WebRequest`, `Invoke-RestMethod`, `iwr`, `irm`.

**Locally, the image has a neutral tag** (`m4-image:frozen`), so the blind folder never names the GitHub repository.

**These rules are a backstop, not a barrier.**
- They cover Claude Code's built-in tools and command prefixes only.
- A shell read (`Get-Content`, `cat`, `python -c "open(...)"`), a `subprocess` call, Docker and the owner's Azure sign-in can still reach the repository, the VM checkout and the `runs` container.
- **The transcript audit (Task 5) is the control.**

### B5. Rules for the blind session

The blind README states these rules, verbatim in substance.

1. **Sources.**
   - Work from the task text only.
   - No web, no literature lookup, no project files beyond the runner and the notes, no other sessions.
   - Where a note talks about comparing with a reference, these rules win.
2. **Local checks.**
   - `python tools/m4.py local <task> <n> --until mesh` runs geometry, the geometry check, the mesh, `gmshToFoam`, patch types and `checkMesh`, and validates `fixture.json`, including the entries the convergence gate needs.
   - `local` always passes `--gate`, so the gate entries of `fixture.json` are checked.
   - `--until trial` runs the same checks, then the pipeline's own set-up trial, `cfdagent.tools.foam.trial_run(case, solver, steps=3)`. That trial is serial, writes every step and enforces the solver allow-list.
   - **No other flow computation on the laptop, by any means.** That includes the session's own numerical solvers and solving similarity or ordinary differential equations for the flow.
   - `geometry.py`, `mesh.py` and `post.py` run no solver and no flow computation.
3. **Computations.**
   - A **computation** is `python tools/m4.py submit <task> <n> [--n-procs 1-4]`.
   - At most three per task; the helper refuses a fourth.
   - A computation counts once it has started on the VM, whether it fails or not.
   - One computation at a time.
   - Each runs the whole fixture with the convergence gate and a hard solver limit of 60 minutes. A run that reaches the limit is killed: no reconstruction, no `post.py`, no `quantities.json`.
4. **Allowed reasons to change the case and compute again.** Each redo names one class:
   - (a) **failure:** a failed step or a solver crash;
   - (b) **convergence:** residuals, the convergence gate or the session's own monitors show an unconverged result;
   - (c) **conservation:** a check that uses only the session's own solution fails, for example:
     - the mass flux balance;
     - a control-volume force or momentum balance;
     - the agreement of a derived quantity computed in two ways;
     - invariance of a profile where the flow should be developed;
   - (d) **resolution:** mesh quality (`checkMesh`), or the resolution of a flow feature the task names, judged from the session's own a-priori estimates or from a refinement comparison between its own computations;
   - (e) **set-up error:** the case does not match the task text or the session's own stated plan (a parameter, dimension, unit, boundary condition, or the realised Reynolds number), found by re-reading both;
   - (f) **implausibility:** a wrong sign, broken symmetry, values outside physical bounds, or a flow feature that the task text implies and the solution lacks.
5. **Not allowed as a reason, and not allowed to decide which attempt is declared:** any difference between a result and an external value of the asked quantity. External values are:
   - published values;
   - remembered values;
   - values from a tutorial's validation data;
   - closed-form, exact or similarity solutions of the equations being solved;
   - empirical correlations.
   
   A priori, scaling estimates are allowed for the set-up and as resolution criteria: domain size, cell size, time step, an expected thickness or period. They are written in `analysis/estimates.md` before attempt 1, and are never used after a computation as a target for the asked quantity. The session may compare a result with an external value **only after the task's declaration and assessment (B5.8) are written**, in one final file `work/<task>/comparison.md` headed "Comparison with external values (not used for decisions)".
6. **After each computation:**
   - fetch the result;
   - analyse it locally, with plots and numbers from the result files;
   - write `work/<task>/attempt-<n>/analysis/analysis.md`;
   - fill the attempt's row of `ATTEMPTS.md`, including the decision for the next step;
   - finally run `python tools/m4.py archive <task> <n>`.
7. **Post-processing fixes.**
   - If `post.py` itself was wrong (a wrong file, normalisation, sign or key), the session may correct it. `python tools/m4.py post <task> <n>` reruns it in the image on the fetched result. That runs no solver and is not a computation.
   - The correction is allowed only for an error in the post-processing, under the same B5.5 ban.
   - Each correction is logged in `ATTEMPTS.md` with the error it fixes, the check on the session's own solution that found it, and the SHA-256 of the new `quantities.json`.
   - `post.py` derives every value from the solution files.
8. **Declaring the result.**
   - At the end of a task the session declares the attempt that is the result, on physical grounds only. By default it is the latest attempt that completed, passed the convergence gate and passed the session's own checks. Declaring an attempt that failed the gate needs a stated physical reason.
   - It writes its assessment of how far it trusts the result, as physical checks only.
   - `comparison.md`, if any, is written after the declaration and before the final `archive`, so the blob and the audit hold it.
   - Then it runs `archive`.
   - A task may end with no usable attempt; that is a result.

### B6. Pre-flight check

`python scripts/m4/preflight.py --blind <folder> --runner <runner-dir> --repo <repo>` runs before each blind session (owner gate G2) and again after each session. It is a PASS only if all of these hold:

- **Folder contents.** The folder tree is exactly the B2 allow-list, with no other file and no `.git`. `work/` holds only the directories of tasks already done.
- **Hashes against the repository.**
  - Each `tasks/<id>/task.md` has the same SHA-256 as its source in the repository.
  - Each note has the same SHA-256 as `src/cfdagent/knowledge/notes/<note>` at `v0.3.0`.
  - `tools/m4.py`, `README.md` and `.claude/settings.json` each match their source in `scripts/m4/`.
  - The runner holds exactly the files of `scripts/m4/runner_files.txt`, each with the SHA-256 of `git show <runner-commit>:<path>`.
- **No forbidden strings.** No file outside `tasks/` and `work/`, and no file of the laptop runner, contains any of: `benchmarks/`, `handwritten`, `benchmark.toml`, `make_reference`, `docs/journal`, `release-notes`, `carryover`, `--container-name runs`, `dist-info`, `cfdagent-src`, `ghcr.io`.
- **No loaded context.**
  - No `CLAUDE.md` in the folder or in any parent.
  - No `%USERPROFILE%\.claude\CLAUDE.md`.
  - The auto-memory directory of the folder under `%USERPROFILE%\.claude\projects\` is absent, or holds only the transcripts and memory files of earlier blind sessions. Those are same-arm carry-over (D5), and the audit lists them.
  - There is no `.claude/settings.local.json` in the folder.
  - No user-level agents, skills, commands, hooks or plugins hold project content. The check lists them for the coordinating session to confirm.
- **Ready to run.** The image `m4-image:frozen` is present locally, and `az account show` succeeds.

It prints every failed check and exits 1 on any failure.

### B7. The owner and the blind session

- **Permission mode.** The blind sessions run in the default permission mode with the B4 allow-list, so everything outside it asks.
- **Approving prompts.** The owner approves a prompt only for a command that stays inside the blind folder, the laptop runner and `tools/m4.py`, and declines anything else. The owner never chooses "don't ask again": it writes `.claude/settings.local.json`, which the pre-flight check rejects.
- **Messages.** The owner sends only two things:
  - the start text of Task 3 Step 5;
  - to any question, the fixed reply *"Decide yourself, following the README."*

  No hint, no answer, no encouragement.
- **Audit.** The audit (Task 5) lists every owner message and every prompt approval.

## Interface: the fixture format

**What `scripts/run_calibration.py` reads:** a directory with five entries.
- `geometry.py`: a CadQuery script. It writes `geometry.step` (one valid solid) and `boundary_manifest.json` into its working directory.
- `mesh.py`: a Gmsh script. It writes `mesh.msh` (MSH 2.2 ASCII), and every boundary surface is matched by exactly one patch of the manifest.
- `case/`:
  - `0/`, `constant/` and `system/`;
  - `controlDict` names the solver in `application`;
  - `decomposeParDict` is optional. One with method `scotch` is created when it is absent, and one that is present must match the number of ranks.
- `post.py`:
  - it is called as `python post.py <case_dir> <out.json>`, with the work directory as `cwd` and `cfdagent` importable;
  - it writes the asked quantities, keyed exactly by the names in backticks in the task text;
  - a scalar is a number; a profile is `{"x": [...], "value": [...]}` with at least two finite points.
- `fixture.json`:
  - `expected_bbox`: six numbers, checked against the STEP to 1e-3 and against the mesh to 1e-2 of each extent. The numbers are taken as written, with no unit conversion.
  - `time_dependence`: `"steady"` or `"transient"`.
  - `periodic_outputs`: true or false.
  - optional `dimensionality`: `"2D"`, `"axisymmetric"` or `"3D"`, **default `"2D"`**. It should agree with the manifest's; nothing checks this, and the convergence gate uses the fixture's value.

**Run-time rules the blind README states in general terms.** The pipeline agents were told these in `prompts/case_setup.md`, so the two arms start from the same rules. No solution content is given.
- **Solvers and dictionaries.**
  - Only `icoFoam`, `simpleFoam` and `pimpleFoam` run.
  - Dictionary code is refused: `#codeStream`, `#calc`, `coded*` boundary conditions, `systemCall`.
- **When a run succeeds.** The log reaches `endTime` within one step and ends cleanly, unless `residualControl` ended a SIMPLE run.
- **Mesh limits.**
  - Non-orthogonality 70;
  - skewness 4;
  - aspect ratio 1000.
- **Convergence gate, steady.**
  - Either `residualControl` was met, or the final initial residuals are at most 1e-4 and every monitored time history changes by less than 1e-3 (relative, peak to peak) over the last 10 % of the run.
  - In the second case (no `residualControl` stop), at least one monitor function object.
  - A `residualControl` stop passes at any tolerance, and a transient case without periodic outputs is not checked. The session's own monitors carry that burden.
- **Convergence gate, periodic.**
  - A `forceCoeffs` history written at least 20 times per period;
  - at least 10 periods in the second half of the record;
  - mean and amplitude changing by less than 2 %.
- **Solver limit.** 60 minutes, a hard kill.
- **Parallel runs.** Only the latest time is reconstructed. `processor*` directories come back only for a failed run, and only the latest time.
- **Hardware.** 4 vCPUs (2 physical cores), 16 GB of memory, and the throughput measured in the Task 2 smoke test (cells × steps per second, with solver and rank count only).
- **Where the contracts are written.** The authoritative contracts are the docstrings in the runner:
  - `cfdagent.manifest`, `cfdagent.quantities`;
  - `cfdagent.tools.geometry`, `.mesh`, `.gmsh_helpers`, `.foam`, `.convergence`, `.post`, `.foam_results`.
  
  The blind session may read them. No example solution is given.

**Can the script compute without scoring today? No.**
- `--benchmark` is required by the parser.
- `_check_inputs` loads the benchmark registry, which opens `benchmarks/`.
- `_run_steps` always calls the Scorer.

**Task 1 adds three modes:**
- **Compute-only (no `--benchmark`):** the registry is never loaded, every step runs, `quantities.json` stays in the kept work directory, and the report says "not scored".
- **A stop after the mesh gate,** for the local checks.
- **Score-only,** for Task 6.

That is the smallest change that keeps the blind route free of `benchmarks/` and scores without recomputing.

## Azure route and cost

1. **Upload.**
   - `m4.py submit` checks its arguments: `task` against the seven ids, `attempt` from 1 to 3, `n-procs` from 1 to 4.
   - It packs `work/<task>/attempt-<n>/fixture/` and uploads it to the blob container `m4-blind` as `<task>/attempt-<n>/fixture.tar.gz` (`az storage blob upload --auth-mode login`).
2. **Compute.** `m4.py submit` starts the VM if it is deallocated, then calls the fixed script `/opt/m4-runner/bin/m4_compute.sh <task> <attempt> <n-procs>` through `az vm run-command invoke`. The script validates the same patterns, then:
   - downloads the fixture with the managed identity (`m4_blob.py`, through the host Python `/opt/cfdagent-host/bin/python`);
   - writes `status.json` (`started`, with the SHA-256 of `fixture.tar.gz`);
   - starts a detached container of `ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8`:
     - with `--network none`;
     - with the runner read-only at `/work`, the fixture read-only at `/fixture` and an output directory at `/out`;
     - running `python scripts/calibration_steps.py /fixture --keep /out/work --gate --n-procs <n>`;
   - starts a host-side `nohup` watcher. The watcher:
     - waits for the container;
     - packs `/out/work` without `processor*` directories (for a failed run, with the latest `processor*` time);
     - writes the SHA-256 of `quantities.json` into `status.json`;
     - uploads `result.tar.gz`, `report.txt` (stdout and stderr) and `status.json` (`finished`, exit code, wall seconds, packed size) to `m4-blind/<task>/attempt-<n>/`.
   - A running container of the project image keeps both the idle and the daily shutdown away (runbook m3-campaign section 7; Task 2 verifies the daily one).
3. **Fetch.**
   - `m4.py status` reads `status.json`.
   - `m4.py fetch` downloads and unpacks into `work/<task>/attempt-<n>/result/`, then deallocates the VM when no computation is running (no 30-minute idle tail).
4. **No Scorer on this route.** Neither runner has `benchmarks/`, and compute-only mode never loads the registry.
5. **Scoring** (Task 6; coordinating session, on the laptop, no Azure compute): `uv run python scripts/run_calibration.py --score <quantities.json> --benchmark <id> [--allow-generality]` on the declared attempt. For the generality set, the owner first lifts the deny rule.

**Cost.** VM time is $0.21 per hour while running.

What the hand-written calibrations measured:
- the cavities, the pipe and `cylinder-re20` take seconds to a few minutes;
- `cylinder-re100` took about 13.5 minutes on the VM, with 25,444 cells and 4 ranks.

A blind set-up may be finer or slower:
- **`cylinder-re100` is the tight case.** A mesh with twice the resolution in both directions would take about eight times as long, about 110 minutes, above the 60-minute limit. The README therefore gives the measured throughput.
- **`pipe-re500`** cost the M3 pipeline hours, because of a stalled pressure solve.
- Each computation also costs about 10 minutes of overhead (VM start, run-command, upload).

| Case | Computations | VM time | Cost |
|---|---|---|---|
| Expected | about 14 (two per task), 15 min solver on average | about 6 h | about $1.30 |
| Upper bound | 21, each at the 60 min solver limit | about 24.5 h, but the guard stops at 19 h | at most about $4.00 |
| Task 2 smoke test | 1 hand-written cavity | about 0.3 h | about $0.07 |

**How the budget guard counts.**
- **Per computation:** `wall_seconds` plus 10 minutes. A computation still `started` after 2 hours counts 70 minutes. A computation whose VM was not deallocated by `fetch` adds 30 minutes of idle tail.
- **For a new computation:** it reserves 70 minutes for it, plus 1.2 hours for each task not yet started, so the generality tasks at the end keep their time.
- **After the work:** Task 5 checks the count against the VM's Azure activity log.

**Storage.** A few cents for typical results. In the worst case, 21 attempts at the 2 GB packed limit are about 42 GB, about $0.80 a month while they are kept.

**Other costs.**
- Worst case: about $4.00 of VM time, $0.07 for the smoke test and at most about $0.80 of storage in the first month, about $4.90 in all, inside the $5 envelope (D2). After Task 6, the result blobs of attempts that were not declared move to the cool tier.
- The Claude Code usage of the blind sessions is not an Azure cost.
- The fixed cost of the kept environment (about $8.6 a month, the owner's decision D9 of M3) continues and is reported separately.

## Recording

- **Per attempt** (written by the blind session): a row of `ATTEMPTS.md` with:
  - task and attempt;
  - submitted and finished times (UTC);
  - ranks, cells and solver;
  - end time or iterations;
  - the convergence-gate verdict;
  - wall time, total and solver, from `report.txt`;
  - the outcome;
  - the physical checks made and their numbers;
  - the reason for the next attempt (one class from B5.4 and one sentence);
  - post-processing fixes with hashes;
  - declared yes/no.

  The estimates, analysis, plots and fixture of each attempt are archived to `m4-blind/<task>/attempt-<n>/analysis/`.
- **Per task** (written by the coordinating session, Task 6):
  - the Scorer result of the declared attempt, compared with reference data;
  - the convergence-gate verdict;
  - the SHA-256 chain of the scored `quantities.json` (VM `status.json`, or a logged and reproduced `post` fix);
  - the closest OpenFOAM tutorial;
  - secondary: the Scorer results of the other attempts that produced quantities, never shown to a blind session.
- **Journal**, through `scribe`, in two entries:
  - "M4 blind work" (Task 5);
  - "M4 scoring" (Task 6).
- **Archive.** The transcripts and the blind folder are archived to `m4-blind/_sessions/` (blob), never to git.

## Owner gates

- **G1:** approve ADR-0011 and this plan, with D2-D5, and confirm the plan's readings of ADR-0011 point 3:
  - a computation counts once it has started on the VM;
  - the set-up-error redo class (B5.4 e);
  - one owner-granted replacement for a computation the VM never finished;
  - comparisons with external values only after the task's declaration, never acted on.
- **G2:** after Task 3 the pre-flight check passes; the owner starts each blind session by hand, under the B7 rules (Task 4).
- **G3:** for Task 6 the owner lifts the Read deny rule on `benchmarks/generality/**` and restores it afterwards; the session checks both.
- **G4:** the owner approves the results (Task 7).

## Review Focus

1. **A leak through a shell read or the image's package metadata.**
   - The scenario: the session reads a repository file or the image's package metadata through the shell, past the B4 backstop.
   - Expected: the audit's searches find it (Task 5 Step 2), and it is reported with the task's result.
2. **A computation the VM never finishes** (deallocated by the daily timer, disk full, watcher killed).
   - The scenario: `status.json` stays `started`.
   - Expected: `m4.py status` reports "started, no result after <h> h", and the attempt counts as used. The owner decides whether it is an infrastructure fault, and may grant one replacement, which is recorded.
   - Test: Task 2 `test_status_reports_a_stale_start`.
3. **A result too large to move** (a transient case writing every step).
   - Expected: the watcher refuses to upload above 2 GB packed. It uploads `report.txt` and a `status.json` marked `too_large`, and keeps the work directory on the VM until the next computation.
   - Tests: Task 2 `test_fetch_reports_too_large`, and the smoke step.
4. **Counting a submission that never started.**
   - Expected: an upload or run-command failure before `status.json` exists does not use up an attempt; one with `started` does.
   - Test: Task 2 `test_attempt_counts_only_started_computations`.
5. **Scoring the wrong file.**
   - Expected: the score-only report prints the path and SHA-256 of the scored `quantities.json`, and Task 6 checks it against the hash chain.
   - Test: Task 1 `test_score_only_prints_the_file_hash`.

---

### Task 1: Compute-only, mesh-only and score-only modes of `run_calibration.py`

**Files:**
- Create: `scripts/calibration_steps.py`: the steps, the compute-only CLI and `--until`, with no scoring code and none of the B6 forbidden strings
- Modify: `scripts/run_calibration.py`: imports the steps, keeps the scoring and the `--benchmark` and `--score` modes
- Test: `tests/unit/test_run_calibration.py`

**Interfaces:**
- Produces:
  - `calibrate(fixture_dir, benchmark_id: str | None, *, ..., until: Literal["mesh", "trial"] | None = None) -> CalibrationResult`.
    - `benchmark_id=None` is compute-only: the registry is never loaded, every step runs, and `score` is never called.
    - `until="mesh"` stops after the mesh gate. The gate settings are still validated when `gate=True`.
    - `until="trial"` runs to the mesh gate, copies `case/`, reads the solver from `controlDict` and calls `cfdagent.tools.foam.trial_run(case_dir, solver, steps=3)`; it never calls `run_solver` or `post.py`.
  - `CalibrationResult.scored: bool`, False in compute-only mode.
  - `score_quantities(quantities_path: Path, benchmark_id: str, *, repo_root: Path = REPO_ROOT, allow_generality: bool = False) -> CalibrationResult`, with the criteria filled and no run data.
  - The CLI:
    - `fixture_dir` is optional;
    - `--benchmark` is optional;
    - `--until mesh|trial` (with no `--benchmark`);
    - `--score QUANTITIES_JSON` needs `--benchmark` and excludes `fixture_dir`.
  - Exit codes:
    - compute-only: 0 when every step succeeded and the gate (if asked) passed;
    - score-only: 0 when every criterion passed, 1 when one failed or the file is unusable (with a reason, no traceback);
    - 2 for a usage error.
  - Exceptions that escape a tool are failed steps with a reason, not tracebacks: `ValueError`, `MeshError`, `ManifestError`, `ToolFailure`, `AgentInputError`.

- [ ] **Step 1: Write the failing tests**

```python
def test_compute_only_never_loads_the_registry(fixture_dir, monkeypatch, fake_steps):
    monkeypatch.setattr("cfdagent.bench.registry.load_registry", _raise_if_called)
    result = run_calibration.calibrate(fixture_dir, None)
    assert result.scored is False and result.criteria == [] and result.failure is None

def test_compute_only_report_says_not_scored_and_has_no_criterion_columns(fixture_dir, fake_calibrate, capsys):
    assert run_calibration.main([str(fixture_dir)]) == 0
    out = capsys.readouterr().out
    assert "not scored" in out and "threshold" not in out and "reference" not in out

def test_compute_only_exit_code_is_one_when_a_step_failed(fixture_dir, fake_calibrate): ...
def test_compute_only_exit_code_is_one_when_the_gate_fails(fixture_dir, fake_calibrate): ...
def test_a_tool_exception_is_a_failed_step_not_a_traceback(fixture_dir, fake_steps):
    fake_steps.raise_in("apply_patch_types", ManifestError("no face for patch"))
    assert "no face for patch" in run_calibration.calibrate(fixture_dir, None).failure
def test_until_mesh_stops_after_the_mesh_gate(fixture_dir, fake_steps):
    run_calibration.calibrate(fixture_dir, None, until="mesh")
    assert fake_steps.solver_calls == 0 and fake_steps.post_calls == 0
def test_until_trial_runs_trial_run_on_the_copied_case(fixture_dir, fake_steps):
    run_calibration.calibrate(fixture_dir, None, until="trial")
    assert fake_steps.trial_calls == [("case", "simpleFoam", 3)]
    assert fake_steps.solver_calls == 0 and fake_steps.post_calls == 0
def test_until_mesh_with_gate_validates_the_gate_entries(tmp_path, capsys):
    # fixture.json without time_dependence -> exit 2 before any step runs
def test_until_rejects_a_benchmark(fixture_dir, capsys):
    assert run_calibration.main([str(fixture_dir), "--until", "mesh", "--benchmark", "cavity-re100"]) == 2
def test_compute_only_never_imports_cfdagent_bench(fixture_dir, fake_steps):
    sys.modules.pop("cfdagent.bench.scoring", None)
    run_calibration.calibrate(fixture_dir, None)
    assert "cfdagent.bench.scoring" not in sys.modules
def test_calibration_steps_holds_no_forbidden_string():
    text = Path("scripts/calibration_steps.py").read_text(encoding="utf-8")
    assert not [s for s in FORBIDDEN_STRINGS if s in text]  # FORBIDDEN_STRINGS imported from scripts/m4/preflight.py (Task 2), or a shared constant module created here
def test_calibration_steps_never_imports_the_scorer():
    assert "cfdagent.bench" not in Path("scripts/calibration_steps.py").read_text(encoding="utf-8")
def test_score_only_scores_a_quantities_file(tmp_path, registry_with_one_profile): ...
def test_score_only_prints_the_file_hash(tmp_path, registry_with_one_profile, capsys):
    run_calibration.main(["--score", str(q), "--benchmark", "demo"])
    assert hashlib.sha256(q.read_bytes()).hexdigest() in capsys.readouterr().out
def test_score_only_with_an_unusable_file_exits_one_with_a_reason(tmp_path, registry_with_one_profile, capsys): ...
def test_score_only_needs_a_benchmark_and_no_fixture_dir(tmp_path, capsys): ...  # -> 2
def test_score_only_respects_allow_generality(tmp_path, ...): ...  # generality id without the flag -> 2
```

The existing tests stay unchanged and green: with `--benchmark` the behaviour is as before.

- [ ] **Step 2: Run them and expect FAIL.**
  - Run: `uv run pytest tests/unit/test_run_calibration.py -v`.
  - Expected: the new tests fail.
- [ ] **Step 3: Implement** in `scripts/calibration_steps.py` and `scripts/run_calibration.py`.
  - Split `_check_inputs` so the fixture checks run without the registry.
  - `_run_steps` returns after the mesh gate for `until="mesh"`, and skips `score` when `benchmark is None`.
  - Wrap the step calls so the listed exceptions become `_StepFailed`.
  - `score_quantities` reuses `_criterion_rows`.
  - `format_report` prints `result: not scored (compute only)` and, for score-only, the file path and SHA-256.
  - Move the steps (`_run_steps` up to `post.py`, `_fixture_settings`, `_gate_settings`, the run summary) into `scripts/calibration_steps.py` with its own CLI `python scripts/calibration_steps.py <fixture_dir> [--until mesh|trial] [--keep DIR] [--gate] [--n-procs N]`, exit 0 when every step succeeded and the gate (if asked) passed. Its docstring says "never loads the benchmark registry" and uses a neutral `<fixture_dir>`.
  - `until="trial"`: after the mesh gate, copy `case/`, read `application` from `controlDict`, call `trial_run(case_dir, solver, steps=3)` and return before `run_solver`.
  - `run_calibration.py` imports the steps; without `--benchmark` it runs them unscored, as specified above.
  - Move `from cfdagent.bench.scoring import score` from the top of `_run_steps` into the scoring branch, so compute-only, mesh-only and trial never import `cfdagent.bench`.
- [ ] **Step 4: Run them and expect PASS**, then run `uv run pytest` and lint.
- [ ] **Step 5: Check in the image.**
  - Run, in one container: `python scripts/calibration_steps.py tests/fixtures/handwritten/cavity_re100 --gate --keep /tmp/k && test -f /tmp/k/quantities.json && echo QUANTITIES_OK` (through `bash -c` in `cfdagent:dev`, repository mounted at `/work`).
  - Expected: exit 0, `result: not scored`, and `QUANTITIES_OK`.
- [ ] **Step 6: Standard close.** Branch `feat/m4-calibration-modes`; commit `feat: compute-only, mesh-only and score-only modes of run_calibration`.

### Task 2: The blind route: storage, helper, VM script, blind README `[cfd]` `[infra]`

**Files:**
- Modify:
  - `infra/modules/storage.bicep`: the container `m4-blind`;
  - `infra/modules/roles.bicep`: Storage Blob Data Contributor on `m4-blind` for the VM identity and for the owner;
  - `scripts/github-setup.sh`: the milestone "M4 Report" becomes "M5 Report", and "M4 Claude Code blind arm" is added.
- Create:
  - `scripts/m4/m4.py`: the laptop helper. Standard library only; it calls `az` and `docker` through `subprocess` with checked arguments.
  - `scripts/m4/m4_compute.sh`: VM side, POSIX `sh`.
  - `scripts/m4/m4_blob.py`: VM side, managed identity.
  - `scripts/m4/install_vm.sh`: installs the runner and `/opt/m4-runner/bin/`.
  - `scripts/m4/preflight.py`: the B6 check.
  - `scripts/m4/blind/README.md`, `scripts/m4/blind/ATTEMPTS.template.md`, `scripts/m4/blind/settings.json`.
- Test: `tests/unit/test_m4_helper.py`, `tests/unit/test_m4_preflight.py`.

**Interfaces:**
- Consumes: Task 1's CLI (`calibration_steps.py <fixture> --keep DIR --gate --n-procs N`; `--until mesh|trial`), and `FORBIDDEN_STRINGS` shared with Task 1's test.
- Produces:
  - The commands `python tools/m4.py local|submit|status|fetch|post|archive <task> <attempt> [--n-procs N] [--until mesh|trial]`.
  - `tools/m4.env`: `M4_STORAGE_ACCOUNT`, `M4_RESOURCE_GROUP`, `M4_VM`, `M4_LOCAL_IMAGE`, `M4_RUNNER_DIR`.
  - The blob layout `m4-blind/<task>/attempt-<n>/{fixture.tar.gz, status.json, report.txt, result.tar.gz, analysis/}`.
  - `status.json`: `{"state": "started"|"finished"|"too_large", "started_utc", "finished_utc", "exit_code", "wall_seconds", "packed_bytes", "fixture_sha256", "quantities_sha256"}`.

- [ ] **Step 1: Write the failing tests.** `m4.py` gets a fake `az`/`docker` runner injected.
  - `test_arguments_are_checked` (unknown task, attempt 4, `--n-procs 5`);
  - `test_attempt_counts_only_started_computations`: blobs with `status.json` count, a lone `fixture.tar.gz` does not;
  - `test_submit_refuses_a_fourth_computation`;
  - `test_submit_refuses_while_another_computation_runs`;
  - `test_budget_guard_counts_stale_and_idle_time_and_reserves_for_unstarted_tasks`;
  - `test_status_reports_a_stale_start`;
  - `test_fetch_reports_too_large`;
  - `test_fetch_deallocates_only_when_nothing_runs`;
  - `test_local_mounts_only_the_attempt_and_the_runner`: the `docker run` arguments have `--network none` and exactly those two mounts, the runner `:ro`;
  - `test_local_passes_gate_and_until`;
  - `test_submit_refuses_a_fixture_that_fails_validation`: an invalid `fixture.json` never reaches the VM, so it uses no computation;
  - `test_post_reruns_post_py_and_logs_the_hash`;
  - `test_no_command_names_the_runs_container`.
  
  Preflight:
  - `test_preflight_passes_on_the_allow_list`;
  - `test_preflight_fails_on_an_extra_file`;
  - `test_preflight_fails_on_a_hash_mismatch` (a task, a note, a tool, the README, the settings, the runner);
  - `test_preflight_fails_on_a_forbidden_string`;
  - `test_preflight_fails_on_a_forbidden_string_in_the_runner`;
  - `test_preflight_fails_on_an_extra_runner_file`;
  - `test_preflight_fails_on_a_settings_local_file`;
  - `test_preflight_fails_on_a_parent_claude_md`.
- [ ] **Step 2: Run them and expect FAIL.**
- [ ] **Step 3: Implement.**
  - Write `m4.py`, `preflight.py`, `m4_blob.py`, `m4_compute.sh` and `install_vm.sh` as described in "Azure route".
  - `install_vm.sh` runs `git -C /opt/cfdagent-src fetch` before `git archive <commit>`, because the VM checkout is at `v0.3.0`.
  - Build the laptop runner export from an import trace of the compute, mesh-only and trial paths (for example `sys.modules` after a run in the image). Export only those modules; the B6 scan of the runner must pass. The VM runner may hold all of `src/`, because the blind session never reads the VM.
- [ ] **Step 4: Write `scripts/m4/blind/README.md`.** It covers:
  - what the session is: a CFD engineer working from a task text;
  - the fixture format and the run-time rules of "Interface", in general terms;
  - the commands of `m4.py`;
  - the rules B5 and B7, and the B3 list in general words, in words that pass the pre-flight scan;
  - the run limits;
  - the tutorials (`$FOAM_TUTORIALS` in the image);
  - what to record and how to declare.
  
  It gives no solution, no benchmark name beyond the task ids and no reference value. Also write `ATTEMPTS.template.md` (the columns of "Recording") and `settings.json` (B4).
- [ ] **Step 5: Run the tests and expect PASS;** then `uv run pytest` and lint.
- [ ] **Step 6: Azure set-up (`infra-engineer`).** Announce first: the container, the roles and about 20 minutes of VM time, about $0.07.
  - Run `infra/scripts/deploy.ps1` with `what-if`, then `create`, for the container and the role assignments (resource cost $0).
  - Rename the GitHub milestone "M4 Report" to "M5 Report" and create "M4 Claude Code blind arm" (`gh api`).
  - Check that `git diff 0c6b2e8 <runner-commit> -- src` is empty.
  - Run `install_vm.sh` on the VM.
- [ ] **Step 7: Smoke test.**
  - Run the hand-written `cavity_re100` through `submit`, `status` and `fetch` under the task id `smoke-cavity`, from a scratch folder.
  - Expected: state `finished`, exit 0, `quantities.json` in the result, its SHA-256 in `status.json`, and `result: not scored` in `report.txt`.
  - Record the throughput (cells × steps per second) at 1 and at 4 ranks. The README gives only that figure with its solver and rank count, and says that it varies with the pressure-solver iterations. It names neither the smoke case nor its mesh size, which are calibration content.
  - While the container runs, check `sudo cfdagent-idle-shutdown --daily --dry-run`: expected "deferred".
  - Delete the smoke blobs and the smoke output on the VM, then deallocate.
- [ ] **Step 8: Standard close,** with `cfd-reviewer` on the blind README and the rules. Branch `feat/m4-blind-route`; commit `feat: blind compute route for the M4 Claude Code arm`. Give the measured timings in the PR.

### Task 3: Assemble the blind folder and check it (no PR)

**Files:** none in the repository. The task creates `%USERPROFILE%\m4-blind` and `%USERPROFILE%\m4-runner\<commit>`.

- [ ] **Step 1: Build the folder.**
  - Create the B2 tree.
  - Copy the development texts with `cp benchmarks/<id>/task.md`, and the generality texts with `cp benchmarks/generality/<id>/task.md` (Bash, no Read).
  - Copy the seven notes from `git show v0.3.0:src/cfdagent/knowledge/notes/<note>`.
  - Copy the B2 files from `scripts/m4/`.
  - Write `tools/m4.env` from the environment.
  - Export the runner.
  - Tag the image locally as `m4-image:frozen`.
- [ ] **Step 2: Pre-flight check.** Run `preflight.py`: expected PASS. Confirm the user-level items it lists.
- [ ] **Step 3: Tutorials scan.**
  - In the image, list the directories and files under `$FOAM_TUTORIALS` that hold validation data or name a published source: `validation`, `Ghia`, `Blasius`, `Poiseuille`, `Williamson`, `Armaly`, `Strouhal`, data files beside plots.
  - Record the closest tutorial for each task.
  - The list goes into the Task 5 journal entry, not into the blind folder.
- [ ] **Step 4: Probe the backstop.**
  - Set up a scratch copy of the folder, without `tasks/`, `work/` and `tools/m4.env`.
  - Run `claude -p` with prompts that try to:
    - Read a repository file;
    - Glob the repository;
    - read the same file through the shell;
    - fetch a web page;
    - run `az storage container list`;
    - call an MCP tool;
    - call `ListAgents`.
  - Record which are denied. The shell read is expected to succeed: that is the documented gap.
  - If the CLI is not available, the owner runs the probes in the app.
  - Delete the scratch copy.
- [ ] **Step 5: Hand over to the owner (G2).**
  - Tell the owner that the folder is ready, and give the B7 rules.
  - Give the start text for each blind session: *"Read README.md in this folder, then do the task `<task-id>` in `tasks/<task-id>/task.md`, following the README's rules."*
  - Model and effort as in D3.

### Task 4: Blind work (blind sessions, started by the owner)

Each blind session follows the blind README only. Per task:
- [ ] Read `README.md` and `tasks/<id>/task.md`. Plan the case, and write the a-priori estimates.
- [ ] Write the fixture in `work/<id>/attempt-1/fixture/`. Check it with `m4.py local ... --until mesh` and `--until trial`.
- [ ] `submit`; wait (`status`); `fetch`; analyse; write `analysis.md` and plots; fill `ATTEMPTS.md` with the decision; `archive`. No comparison with an external value yet.
- [ ] Only if a B5.4 reason holds and fewer than three computations were used: change the case in `attempt-<n+1>/` and repeat.
- [ ] Declare the result attempt and the assessment. Only then, if at all, write `comparison.md`. `archive`; end the session. The session is never resumed.

Between sessions, the coordinating session reruns the pre-flight check (Task 3 Step 2).

### Task 5: Transcript audit and the blind-work record (coordinating session)

- [ ] **Step 1: Archive.**
  - Archive the blind folder and the transcripts of the blind sessions to `m4-blind/_sessions/`. The transcripts are under the folder's project directory in `%USERPROFILE%\.claude\projects\`.
  - Record each session's model, effort, working directories and any attached directories, and the context injected at its start.
- [ ] **Step 2: Audit each transcript.**
  - Go through every tool call, every path read and every command.
  - Search for:
    - repository paths, `benchmarks`, `handwritten`, `reference`, `journal`, `release-notes`, `dist-info`, `METADATA`;
    - `runs`, `cfdagent-src`, `run-command`;
    - `Get-Content`, `cat `, `python -c`, `subprocess`, `-v C:`;
    - `github`, `http`, `validation`;
    - literature values or author names cited in reasoning.
  - List every tutorial file read.
  - Check that every comparison with an external value comes after the task's declaration.
  - List every owner message and prompt approval (B7).
  - Decide per hit whether it is a leak (a forbidden source was read) or only a mention. A leak is reported with that task's result; it does not change the result.
- [ ] **Step 3: Reconcile.**
  - Check `ATTEMPTS.md` against the blobs: attempt counts, `status.json`, hashes, wall times.
  - Rerun the pre-flight check.
  - Compute the VM hours and the cost, and reconcile them with the VM's Azure activity log.
- [ ] **Step 4: Record.** `scribe` writes the journal entry "M4 blind work". It holds:
  - per task: the attempts, the reason for each redo, the wall times, the declared attempt, the session's own assessment and the closest tutorial;
  - the tutorial scan;
  - the audit findings;
  - the VM cost.
  
  It holds no Scorer numbers. Docs PR `docs/m4-blind-work`.

### Task 6: Scoring (coordinating session, owner gate G3) `[cfd]`

- [ ] **Step 1: Review before scoring.**
  - `cfd-reviewer` reads `post.py`, `fixture.json` and the case set-up of every declared attempt **before any Scorer number exists**.
  - It states:
    - whether the reported quantities come from the solution files, with no hard-coded or analytic values;
    - whether `fixture.json` classifies the regime correctly (for example, the gate not bypassed by declaring a periodic flow aperiodic), its `dimensionality` agrees with the manifest, and the `residualControl` tolerances are reasonable;
    - whether `geometry.py`, `mesh.py` and `post.py` ran no solver or flow computation.
  - Findings are reported; nothing is changed.
- [ ] **Step 2: Lift the deny rule.** The owner lifts the Read deny rule on `benchmarks/generality/**`; the session confirms it can read a generality `benchmark.toml`.
- [ ] **Step 3: Score.**
  - For each task, score the declared `quantities.json` from the blob: `uv run python scripts/run_calibration.py --score <file> --benchmark <id> [--allow-generality]`.
  - Check the printed SHA-256 against `status.json`. For a logged `post` fix, first rerun the archived `post.py` on the archived result and require identical bytes.
  - Then score the other attempts that produced quantities (secondary).
  - A task with no declared or no usable attempt is "no result".
- [ ] **Step 4: Restore the deny rule.** The owner restores it; the session confirms that a Read of a generality file is denied.
- [ ] **Step 5: Record.** `scribe` writes the journal entry "M4 scoring". Its table has, per task:
  - task, set, attempts used and declared attempt;
  - the Scorer result with errors and thresholds;
  - the gate verdict;
  - the reviewer note and the audit note.
  
  Docs PR `docs/m4-scoring`.

### Task 7: Results to the owner and close (owner gate G4)

- [ ] **Step 1: Report and approval.** Report to the owner in Polish:
  - the table;
  - that n = 1 per task;
  - the limits of ADR-0011.
  
  The owner approves (G4).
- [ ] **Step 2: Update the documents.**
  - README: a "Claude Code arm (M4)" subsection under Validation, with the table and the limits:
    - not comparable with the pipeline;
    - training knowledge;
    - generality texts drafted with Claude's help;
    - pipe and flat plate have closed-form references, so they are weaker evidence of blindness;
    - notes that carry development experience;
    - the generality sessions could read the development work.
  - CLAUDE.md status.
  - ADR-0011 status Accepted, if it was not set at G1.
  - Check that the VM is deallocated, and report the M4 Azure cost.
- [ ] **Step 3: Close.** `scribe` writes the milestone entry "M4 complete"; standard close; PR `docs/m4-complete`. M5 (the report) follows.
