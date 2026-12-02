# M4 Claude Code Blind Arm Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. **Each task runs in its own session** (owner's rule). **Task 4 is different:** it is done by blind Claude Code sessions that the owner starts by hand in a folder outside the repository; they never read this plan.

**Goal:** For the seven M3 tasks, let a fresh, blind Claude Code session act as the CFD engineer (geometry, mesh and set-up on the laptop, computation on the project VM, analysis on the laptop, at most three computations per task), then score its declared results with the deterministic Scorer and report them as a third arm beside the pipeline arms of M1-M3.

**Architecture:** The blind session writes, per task, a directory in the format of a hand-written calibration fixture. A small tested helper in the blind folder packs it, uploads it to a new blob container, and starts on the VM a fixed script that runs `scripts/run_calibration.py` in **compute-only mode** (no `--benchmark`, no Scorer, no `benchmarks/` on the VM side) in the frozen image, then uploads the kept work directory and the report. The coordinating session later scores the declared attempt's `quantities.json` with the new **score-only mode**, without recomputing. `src/` stays at `v0.3.0`.

**Tech Stack:** unchanged: Python 3.12, uv, pytest, ruff; image `ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8` (tag `v0.3.0`: OpenFOAM ESI v2512, Gmsh, CadQuery, PyVista); Azure CLI (`az vm run-command`, `az storage blob --auth-mode login`), the VM's managed identity; PowerShell 7 on the laptop.

**Spec:** `docs/adr/0011-m4-claude-code-blind-arm.md` (proposed 2026-12-02; points 1-3 are the owner's decisions), and `docs/design/2026-10-28-cfd-agent-design.md` sections 9.2 (blind evaluation), 11, 12 and 14.2 as amended by it. Inputs: `scripts/run_calibration.py`, `tests/fixtures/handwritten/*/fixture.json`, `docs/runbooks/m3-campaign.md` (sections 3 and 7: run-command, idle and daily shutdown), ADR-0010 (rules for the generality set). Format model: `docs/superpowers/plans/2026-11-26-m3-fixes-and-gpt-5-4-campaign.md`.

## Global Constraints

- Everything in the repository is English. Claude talks to the owner in Polish.
- Python 3.12, `uv`, `ruff` line length 100, `pytest --strict-markers`. Default tests (`tests/unit`) need no Docker, no network, no Azure.
- **The frozen pipeline is untouched.** No change to `src/`, `docker/`, `benchmarks/`, prompts or notes. The VM computes in the image `ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8`. The only code changes are in `scripts/` (Task 1: `run_calibration.py`; Task 2: `scripts/m4/`). `git diff 0c6b2e8 <runner-commit> -- src` must stay empty (Task 2 checks it).
- OpenFOAM ESI v2512; at most 4 MPI ranks (the VM has 4 vCPUs). CadQuery creates every geometry; no blockMesh. 2D cases one cell thick with `empty` front and back (the mesh gate of `run_calibration.py` enforces what the pipeline enforces).
- **Blindness** (ADR-0011 point 2): the blind sessions never see anything in "What the blind session never sees" below, never see a Scorer result, and are never resumed after scoring starts.
- **At most three computations per task**; every computation that started on the VM counts, failed ones included. Redo only for the physical reasons of B5. Nothing is changed after the Scorer has run.
- Generality set: **no session reads `benchmarks/generality/**` with the Read tool** while the deny rule is in place; files are copied and hashed by command only. Only the owner lifts and restores the rule (Task 6). Nothing learned from M4 flows into `src/` (design 9.1, ADR-0010 point 5).
- **No session edits the repository's `.claude/settings.json`.** The blind folder's own `.claude/settings.json` (outside the repository, Task 3) is a different file.
- No secrets, keys, subscription IDs, IP addresses, e-mail addresses or account names in the repository: scripts read the storage account, resource group and VM name from parameters or environment variables. No simulation results, transcripts or plots in git: they go to blob storage.
- Azure: CLAUDE.md rule 4, **M4 envelope at most $5** (D2) for VM time and storage; the budget guard of Task 2 stops new computations at 20 VM-hours. Creating the blob container `m4-blind` is inside `rg-cfdagent` and the standing approval. Never touch the `runs` container.
- Workflow: conventional commits; one branch per task from the current `main`; PR with what, why, how verified, Azure cost impact; the main session merges after green CI and approving reviews (ADR-0009). Commit trailer and PR footer as in CLAUDE.md rule 2.
- Lean workflow: subagents on Sonnet (implementers `high`, reviewers `xhigh`); minor findings deferred, at most two fix rounds; `cfd-reviewer` for physics and for everything the blind session reads (blind README, rules).

**Session start** (Tasks 1-3, 5-7): read `CLAUDE.md`, this plan's header and the task, the files the task names; `git status`; branch from the current `main`.

**Standard close** (code and docs tasks): `uv run pytest`; `uv run ruff check . && uv run ruff format --check .`; `code-reviewer` on the diff with the spec only (plus `cfd-reviewer` where marked `[cfd]`); a `changes` or `reject` verdict blocks the PR; commit; PR description.

## Decisions for the owner

| # | What | Recommendation | Blocks |
|---|---|---|---|
| D1 | Approve **ADR-0011** and this plan (gate G1) | Approve | everything |
| D2 | **M4 envelope** for VM time and storage | **At most $5**; the helper refuses new computations past 20 VM-hours (about $4.20) and the owner is asked | Task 2 |
| D3 | Model of the blind sessions | `claude-opus-5-5` (Opus-class, as decided), reasoning effort `high`, recorded per session | Task 4 |
| D4 | Give the blind sessions the seven general knowledge notes of `v0.3.0` (`src/cfdagent/knowledge/notes/*.md` without its `README.md`, which describes pipeline tools) | **Yes**: the pipeline agents had them, so both arms start from the same written knowledge. The notes are general by the generality rule but were refined while debugging the development tasks; the report says so | Task 3 |
| D5 | One blind session per task, or one for all seven | **One fresh session per task**, in the order `cavity-re100`, `cavity-re1000`, `pipe-re500`, `cylinder-re20`, `cylinder-re100`, `step-re100`, `flat-plate-re1e5`; a session may read the blind folder's earlier work (the same arm) | Task 4 |

## Blind protocol

**B1. Where.** The blind folder is `C:\Users\X\m4-blind`, outside the repository and outside `C:\Users\X\projects`, so no repository file is visible from it, no `CLAUDE.md` of a parent directory is loaded, and Claude Code's per-project auto-memory for it is new and empty. The compute runner (a `git archive` of `src/` and `scripts/run_calibration.py` at the runner commit, no `benchmarks/`) lives in `C:\Users\X\m4-runner\<commit>` and on the VM in `/opt/m4-runner/<commit>`. The owner starts each blind session by hand in the desktop app on the blind folder, **not** from a session of this project's family (a started or forked session would carry this conversation's context and a shared notes folder).

**B2. What the folder holds, and nothing else:**

```
m4-blind/
  README.md                 the interface (scripts/m4/blind/README.md)
  ATTEMPTS.md               the attempt log, from scripts/m4/blind/ATTEMPTS.template.md
  .claude/settings.json     the backstop rules (scripts/m4/blind/settings.json)
  tasks/<task-id>/task.md   the seven task texts, byte-identical copies
  notes/<note>.md           the seven general knowledge notes of v0.3.0 (D4)
  tools/                    m4.py, m4_compute.sh, m4_blob.py (scripts/m4/)
  work/                     empty; the blind session writes work/<task-id>/attempt-<n>/
```

The task ids are the benchmark ids (they name nothing a task text does not). The development texts come from `benchmarks/<id>/task.md`; the generality texts from `benchmarks/generality/<id>/task.md`, **copied with `cp` and compared by hash only, never opened with the Read tool**.

**B3. What the blind session never sees:**
- `benchmarks/*/reference/`, every `benchmark.toml`, every `make_reference.py`, every `README.md` under `benchmarks/` (the generality set included);
- `tests/fixtures/handwritten/` and the `handwritten/` directories of the generality set (calibration solutions written with knowledge of the references);
- `docs/journal/`, `docs/release-notes/`, the README's Validation section, `docs/runbooks/`, the carry-over files `docs/design/m*-carryover-*.md`, this plan and ADR-0011;
- the M1-M3 run results in the blob container `runs`, and the campaign logs;
- the `cfdagent` package metadata inside the image (`/opt/venv/lib/python3.12/site-packages/cfdagent-*.dist-info/`), whose `METADATA` holds the `v0.3.0` README with its Validation section;
- the project's GitHub repository, other Claude Code sessions and their transcripts, artifacts, and the web.

The blind README states this list in general words ("no file of the project repository, no earlier results, no web, no other sessions"), without naming what the references are.

**B4. Backstop settings** (`m4-blind/.claude/settings.json`): deny `WebFetch`, `WebSearch`, the built-in browser tools, every MCP server's tools and the session-management tools (`ListAgents`, `SendMessage`, the `mcp__ccd_session*` and `mcp__ccd_session_mgmt__*` tools, `Artifact`); deny `Read`, `Edit`, `Write` and `Glob`/`Grep` under `C:\Users\X\projects\` and `C:\Users\X\.claude\projects\`; deny direct `az`, `gh`, `git clone`, `ssh`, `scp` and `docker` in Bash and PowerShell (the session uses `python tools/m4.py ...` for all of these). Exact rule syntax is checked by the probes of Task 3. These rules are a backstop; the transcript audit (Task 5) is the check.

**B5. Rules for the blind session** (stated in the blind README, verbatim in substance):
1. Work from the task text only. No web, no literature lookup, no project files, no other sessions.
2. On the laptop, `python tools/m4.py local <task> <n> --until mesh|dryrun` runs geometry, the geometry check, the mesh, `gmshToFoam`, patch types and `checkMesh`, and with `dryrun` the solver's set-up check (`<solver> -dry-run`, one step). No other solver run on the laptop.
3. A **computation** is `python tools/m4.py submit <task> <n> [--n-procs 1-4]`. At most three per task; the helper refuses a fourth. A computation counts once it started on the VM, whether it fails or not. One computation at a time. Each runs the whole fixture with the convergence gate and a solver limit of 60 minutes.
4. **Allowed reasons to change the case and compute again:** a failed step or solver crash; residuals, the convergence gate or the session's own monitors showing an unconverged result; a conservation check that fails (mass flux balance, force balance, consistency of a derived quantity computed in two ways); mesh quality (`checkMesh`) or resolution of a flow feature that the task names, judged from the session's own estimates or from a refinement comparison between its own computations; a result that is physically implausible (wrong sign, broken symmetry, values outside physical bounds, a flow feature that the task text implies and the solution lacks). Scaling estimates for the set-up (domain size, cell size, time step) are allowed.
5. **Not allowed as a reason:** a difference between a result and a published, remembered or closed-form value of the asked quantity. The session may write such a comparison into its analysis, marked as such, but it must not act on it.
6. After each computation: fetch, analyse locally (plots and numbers from the result files), write `work/<task>/attempt-<n>/analysis/analysis.md`, fill the row of `ATTEMPTS.md`, then `python tools/m4.py archive <task> <n>`.
7. End of a task: declare the attempt that is the result (`ATTEMPTS.md`, column "declared"), with the session's own assessment of how far it trusts it, stated as physical checks only; then archive. A task may end with no usable attempt; that is a result.

**B6. Pre-flight check** (`python scripts/m4/preflight.py C:\Users\X\m4-blind`, run by the coordinating session before each blind session starts; owner gate G2): PASS only if
- the folder tree is exactly the B2 allow-list (no other file, no `.git`), and `work/` holds only the directories of tasks already done;
- each `tasks/<id>/task.md` has the same SHA-256 as its source in the repository, and each note the same as `src/cfdagent/knowledge/notes/<note>` at `v0.3.0`;
- no file outside `tasks/` and `work/` contains any of: `benchmarks/`, `handwritten`, `benchmark.toml`, `make_reference`, `docs/journal`, `release-notes`, `carryover`, `--container-name runs`, `dist-info`;
- there is no `CLAUDE.md` in the folder or any parent, no `C:\Users\X\.claude\CLAUDE.md`, and the auto-memory directory of the folder under `C:\Users\X\.claude\projects\` is absent or empty;
- the image is present locally and `az account show` succeeds.
It prints every failed check and exits 1 on any failure.

## Interface: the fixture format

`scripts/run_calibration.py` reads a directory with `geometry.py` (CadQuery; writes `geometry.step` and `boundary_manifest.json` into its working directory), `mesh.py` (Gmsh; writes `mesh.msh`, MSH 2.2 ASCII), `case/` (`0/`, `constant/`, `system/` with `controlDict` naming the solver in `application`; `decomposeParDict` for more than one rank), `post.py` (called as `python post.py <case_dir> <out.json>`, writes the asked quantities: a scalar as a number, a profile as `{"x": [...], "value": [...]}`, keyed by the names in backticks in the task text) and `fixture.json` (`expected_bbox` as six numbers, `time_dependence` `"steady"` or `"transient"`, `periodic_outputs` true or false, optional `dimensionality` `"2D"`, `"axisymmetric"` or `"3D"`). The blind README describes this in these general terms; the authoritative contracts are the docstrings of `cfdagent.manifest`, `cfdagent.tools.geometry`, `cfdagent.tools.mesh` and `cfdagent.tools.post` in the runner, which the blind session may read. No example solution is given.

**Can the script compute without scoring today? No.** `--benchmark` is required by the parser, `_check_inputs` loads the benchmark registry (it opens `benchmarks/`), and `_run_steps` always calls the Scorer. Task 1 adds a compute-only mode (no `--benchmark`: the registry is never loaded, every step runs, `quantities.json` stays in the kept work directory, the report says "not scored"), a stop after the mesh gate for the local checks, and a score-only mode for Task 6. That is the smallest change that keeps the blind route free of `benchmarks/` and scores without recomputing.

## Azure route and cost

1. **Upload:** `m4.py submit` packs `work/<task>/attempt-<n>/fixture/` and uploads it to the blob container `m4-blind` as `<task>/attempt-<n>/fixture.tar.gz` (`az storage blob upload --auth-mode login`).
2. **Compute:** it starts the VM if it is deallocated, then runs `tools/m4_compute.sh` through `az vm run-command invoke`. On the VM the script: makes sure `/opt/m4-runner/<commit>` exists (`git archive <commit> src scripts/run_calibration.py`); downloads the fixture with the managed identity (`m4_blob.py`, host Python `/opt/cfdagent-host/bin/python`); writes `status.json` (`started`); starts a detached container of `ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8` with `--network none`, the runner read-only at `/work`, the fixture read-only at `/fixture` and an output directory at `/out`, running `python scripts/run_calibration.py /fixture --keep /out/work --gate --n-procs <n>`; and a host-side `nohup` watcher that waits for the container, packs `/out/work` without `processor*` directories, uploads `result.tar.gz`, `report.txt` and `status.json` (`finished`, exit code, wall seconds, size) to `m4-blind/<task>/attempt-<n>/`. A running container of the project image keeps the idle and the daily shutdown away (runbook m3-campaign section 7; Task 2 verifies the daily one).
3. **Fetch:** `m4.py status` reads `status.json`; `m4.py fetch` downloads and unpacks into `work/<task>/attempt-<n>/result/` and deallocates the VM when no computation is running (no 30-minute idle tail).
4. **No Scorer on this route.** The runner has no `benchmarks/`, and compute-only mode never loads the registry.
5. **Scoring** (Task 6, coordinating session, laptop, no Azure compute): `uv run python scripts/run_calibration.py --score <quantities.json> --benchmark <id> [--allow-generality]` on the declared attempt, with the deny rule lifted by the owner for the generality set.

**Cost (VM time only, $0.21 per hour while running; storage cents).** Hand-written calibrations, measured: the cavities, the pipe and `cylinder-re20` take seconds to a few minutes; `cylinder-re100` took about 13.5 minutes on the VM (4 ranks). A blind set-up may be finer or slower; `pipe-re500` cost the M3 pipeline hours because of a stalled pressure solve, and the solver limit here is 60 minutes per computation. Per computation add about 10 minutes (VM start, run-command, upload).

| Case | Computations | VM time | Cost |
|---|---|---|---|
| Expected | about 14 (two per task), 15 min solver on average | about 6 h | about $1.30 |
| Upper bound | 21, each at the 60 min solver limit | about 24.5 h, but the guard stops at 20 h | at most about $4.20 |
| Task 2 smoke test | 1 hand-written cavity | about 0.3 h | about $0.07 |

Everything stays inside the $5 envelope (D2). Claude Code usage of the blind sessions is not an Azure cost. The fixed cost of the kept environment (about $8.6 a month, owner's decision D9 of M3) continues and is reported separately.

## Recording

- **Per attempt** (blind session): a row of `ATTEMPTS.md`: task, attempt, submitted and finished (UTC), ranks, cells, solver, end time or iterations, convergence-gate verdict, wall time (total and solver, from `report.txt`), outcome, the physical checks made and their numbers, the reason for the next attempt (one class from B5.4 and one sentence), declared yes/no. The analysis, plots and fixture of each attempt are archived to `m4-blind/<task>/attempt-<n>/analysis/`.
- **Per task** (coordinating session, Task 6): Scorer result of the declared attempt (compared with reference data), with the SHA-256 of the scored `quantities.json`; secondary: Scorer results of the other attempts that produced quantities, never shown to a blind session.
- **Journal** through `scribe`, two entries: "M4 blind work" (Task 5: attempts, reasons, wall times, VM cost, audit findings; no Scorer numbers) and "M4 scoring" (Task 6). Transcripts and the blind folder are archived to `m4-blind/_sessions/` (blob), never to git.

## Owner gates

- **G1:** approve ADR-0011 and this plan, with D2-D5.
- **G2:** after Task 3 the pre-flight check passes; the owner starts each blind session by hand (Task 4).
- **G3:** for Task 6 the owner lifts the Read deny rule on `benchmarks/generality/**` and restores it afterwards; the session checks both.
- **G4:** the owner approves the results (Task 7).

## Review Focus

- **Leak through the image's package metadata:** the blind session runs `pip show -f` or opens the `dist-info` directory and reads the README's Validation section. Expected: forbidden by the blind README, denied for the repository path only, and found by the audit's search for `dist-info` and `METADATA` (Task 5 Step 2).
- **A computation the VM never finishes** (deallocated by the daily timer, disk full, watcher killed): `status.json` stays `started`. Expected: `m4.py status` reports "started, no result after <h> h"; the attempt counts as used; the owner decides whether it is an infrastructure fault and may grant one replacement, recorded (Task 2 test `test_status_reports_a_stale_start`).
- **A result too large to move** (a transient case writing every step): expected: the watcher refuses to upload above 2 GB packed, uploads `report.txt` and `status.json` with `too_large`, and keeps the work directory on the VM until the next computation (Task 2 test of `m4_compute.sh` in the smoke step, and `test_fetch_reports_too_large`).
- **Counting a submission that never started:** an upload or run-command failure before `status.json` exists must not use up an attempt; one with `started` must (Task 2 tests `test_attempt_counts_only_started_computations`).
- **Scoring the wrong file:** the score-only report prints the path and SHA-256 of the scored `quantities.json`; Task 6 checks it against the archived declared attempt (Task 1 test `test_score_only_prints_the_file_hash`).

---

### Task 1: Compute-only, mesh-only and score-only modes of `run_calibration.py`

**Files:**
- Modify: `scripts/run_calibration.py`
- Test: `tests/unit/test_run_calibration.py`

**Interfaces:**
- Produces: `calibrate(fixture_dir, benchmark_id: str | None, *, ..., until: Literal["mesh"] | None = None) -> CalibrationResult` (`benchmark_id=None` = compute-only: the registry is never loaded, every step runs, no `score`; `until="mesh"` stops after the mesh gate); `CalibrationResult.scored: bool` (False in compute-only mode); `score_quantities(quantities_path: Path, benchmark_id: str, *, repo_root: Path = REPO_ROOT, allow_generality: bool = False) -> CalibrationResult` (criteria filled, no run data); CLI: `fixture_dir` optional, `--benchmark` optional, `--until mesh`, `--score QUANTITIES_JSON` (needs `--benchmark`, excludes `fixture_dir`). Exit codes: compute-only 0 when every step succeeded and the gate (if asked) passed; score-only 0 when every criterion passed; 2 for a usage error.

- [ ] **Step 1: Write the failing tests**

```python
def test_compute_only_never_loads_the_registry(fixture_dir, monkeypatch, fake_steps):
    monkeypatch.setattr("cfdagent.bench.registry.load_registry", _raise_if_called)
    result = run_calibration.calibrate(fixture_dir, None)
    assert result.scored is False and result.criteria == [] and result.failure is None

def test_compute_only_exit_code_and_report(fixture_dir, fake_calibrate, capsys):
    assert run_calibration.main([str(fixture_dir)]) == 0
    assert "not scored" in capsys.readouterr().out

def test_compute_only_exit_code_is_one_when_a_step_failed(fixture_dir, fake_calibrate): ...
def test_compute_only_exit_code_is_one_when_the_gate_fails(fixture_dir, fake_calibrate): ...
def test_until_mesh_stops_after_the_mesh_gate(fixture_dir, fake_steps):
    result = run_calibration.calibrate(fixture_dir, None, until="mesh")
    assert fake_steps.solver_calls == 0 and fake_steps.post_calls == 0
def test_until_needs_no_benchmark_and_rejects_one(fixture_dir, capsys):
    assert run_calibration.main([str(fixture_dir), "--until", "mesh", "--benchmark", "cavity-re100"]) == 2
def test_score_only_scores_a_quantities_file(tmp_path, registry_with_one_profile):
    # quantities.json inside tolerance -> passed, one criterion row, no run data
def test_score_only_prints_the_file_hash(tmp_path, registry_with_one_profile, capsys):
    run_calibration.main(["--score", str(q), "--benchmark", "demo"])
    assert hashlib.sha256(q.read_bytes()).hexdigest() in capsys.readouterr().out
def test_score_only_needs_a_benchmark_and_no_fixture_dir(tmp_path, capsys):  # both -> 2
def test_score_only_respects_allow_generality(tmp_path, ...):  # generality id without the flag -> 2
```

Existing tests stay unchanged and green (with `--benchmark` the behaviour is as before).

- [ ] **Step 2: Run them, expect FAIL** — `uv run pytest tests/unit/test_run_calibration.py -v` (new tests fail: no `until`, `--benchmark` required, no `--score`).
- [ ] **Step 3: Implement** in `scripts/run_calibration.py`: split `_check_inputs` so the fixture checks run without the registry; `_run_steps` returns after the mesh gate for `until="mesh"` and skips `score` when `benchmark is None`; `score_quantities` reuses `_criterion_rows`; `format_report` prints `result: not scored (compute only)` and, for score-only, the file path and SHA-256. Update the module docstring (usage of the three modes; compute-only never opens `benchmarks/`).
- [ ] **Step 4: Run them, expect PASS**; then `uv run pytest` and lint.
- [ ] **Step 5: Check in the image** that a hand-written fixture computes without scoring: `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" -w /work cfdagent:dev python scripts/run_calibration.py tests/fixtures/handwritten/cavity_re100 --gate` → exit 0, `result: not scored`; and with `--keep` the work directory holds `quantities.json`.
- [ ] **Step 6: Standard close.** Branch `feat/m4-calibration-modes`; commit `feat: compute-only, mesh-only and score-only modes of run_calibration`.

### Task 2: The blind route: helper, VM script, blind README `[cfd]` `[infra]`

**Files:**
- Create: `scripts/m4/m4.py` (laptop helper, standard library only, calls `az` and `docker` through `subprocess`), `scripts/m4/m4_compute.sh` (VM side, POSIX `sh`), `scripts/m4/m4_blob.py` (VM side, managed identity, upload and download of one blob), `scripts/m4/preflight.py` (B6), `scripts/m4/blind/README.md`, `scripts/m4/blind/ATTEMPTS.template.md`, `scripts/m4/blind/settings.json`
- Test: `tests/unit/test_m4_helper.py`, `tests/unit/test_m4_preflight.py`

**Interfaces:**
- Consumes: Task 1's CLI (`run_calibration.py <fixture> --keep DIR --gate --n-procs N`; `--until mesh`).
- Produces: `python tools/m4.py local|submit|status|fetch|archive <task> <attempt> [--n-procs N] [--until mesh|dryrun]`; configuration from `tools/m4.env` in the blind folder (`M4_STORAGE_ACCOUNT`, `M4_RESOURCE_GROUP`, `M4_VM`, `M4_IMAGE`, `M4_RUNNER_COMMIT`, `M4_RUNNER_DIR`), written by Task 3, never committed; blob layout `m4-blind/<task>/attempt-<n>/{fixture.tar.gz, status.json, report.txt, result.tar.gz, analysis/}`; `status.json` = `{"state": "started"|"finished"|"too_large", "started_utc", "finished_utc", "exit_code", "wall_seconds", "packed_bytes"}`.

- [ ] **Step 1: Write the failing tests** (fake `az`/`docker` runner injected into `m4.py`): `test_attempt_counts_only_started_computations` (blobs with `status.json` count, a lone `fixture.tar.gz` does not); `test_submit_refuses_a_fourth_computation`; `test_submit_refuses_while_another_computation_runs`; `test_budget_guard_refuses_past_20_vm_hours` (sum of `wall_seconds` plus 10 min per computation, plus 70 min for the new one); `test_status_reports_a_stale_start` (started more than 2 h ago, no result); `test_fetch_reports_too_large`; `test_fetch_deallocates_only_when_nothing_runs`; `test_local_mounts_only_the_attempt_and_the_runner` (the `docker run` argument list has `--network none` and exactly those two mounts); `test_no_command_names_the_runs_container`. Preflight: `test_preflight_passes_on_the_allow_list`, `test_preflight_fails_on_an_extra_file`, `test_preflight_fails_on_a_hash_mismatch`, `test_preflight_fails_on_a_forbidden_string`, `test_preflight_fails_on_a_parent_claude_md`.
- [ ] **Step 2: Run them, expect FAIL.**
- [ ] **Step 3: Implement** `m4.py`, `preflight.py`, `m4_blob.py` and `m4_compute.sh` as described in "Azure route". `local --until dryrun` runs `--until mesh` in a kept directory, copies `case/` over it and runs `<application> -dry-run` (if v2512 lacks `-dry-run`, the check runs one step with `endTime` set to one `deltaT` in a copy; say which in the README).
- [ ] **Step 4: Write `scripts/m4/blind/README.md`**: what the session is (a CFD engineer working from a task text), the fixture format of "Interface" above in general terms, the commands of `m4.py`, the rules B5 and the B3 list in general words, the run limits (4 ranks, 60 min solver, three computations), the image and where the tutorials are (`$FOAM_TUTORIALS` inside the image), what to record and how to declare. No solution, no benchmark name beyond the task ids, no reference value. The B3 list is said in words that pass the pre-flight scan (for example "the installed package metadata of `cfdagent` in the image", not its directory name). Also `ATTEMPTS.template.md` (the columns of "Recording") and `settings.json` (B4).
- [ ] **Step 5: Run the tests, expect PASS**; `uv run pytest`; lint.
- [ ] **Step 6: Azure set-up and smoke test** (announce first: container creation and about 20 minutes of VM time, about $0.07). Create the container `m4-blind` (`az storage container create --auth-mode login`); check that the VM identity can write it (if its role is scoped to `runs`, add the assignment in `infra/` under the standing approval). Check that `git diff 0c6b2e8 <runner-commit> -- src` is empty. Run the hand-written `cavity_re100` through `submit`, `status`, `fetch` under the task id `smoke-cavity` in a scratch folder: expect `finished`, exit 0, `quantities.json` in the result, `result: not scored` in `report.txt`. Check `sudo cfdagent-idle-shutdown --daily --dry-run` on the VM while the container runs: expect "deferred". Delete the smoke blobs (`m4-blind/smoke-cavity/`), deallocate.
- [ ] **Step 7: Standard close** with `cfd-reviewer` on the blind README and rules. Branch `feat/m4-blind-route`; commit `feat: blind compute route for the M4 Claude Code arm`. Record the measured smoke timings in the PR.

### Task 3: Assemble the blind folder and check it (no PR)

**Files:** none in the repository; creates `C:\Users\X\m4-blind` and `C:\Users\X\m4-runner\<commit>`.

- [ ] **Step 1:** Create the B2 tree. Copy the development texts with `cp benchmarks/<id>/task.md` and the generality texts with `cp benchmarks/generality/<id>/task.md` (Bash, no Read); copy the seven notes from `git show v0.3.0:src/cfdagent/knowledge/notes/<note>`; copy `scripts/m4/m4.py`, `m4_compute.sh`, `m4_blob.py` to `tools/`, `blind/README.md`, `blind/settings.json` (to `.claude/settings.json`) and `blind/ATTEMPTS.template.md` (to `ATTEMPTS.md`); write `tools/m4.env` from the environment (not committed); create `work/` empty. Export the runner with `git archive <runner-commit> src scripts/run_calibration.py`. Make sure the image is present locally (`docker pull ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8`).
- [ ] **Step 2:** `python scripts/m4/preflight.py C:\Users\X\m4-blind` → PASS.
- [ ] **Step 3: Probe the backstop.** In a scratch copy of the folder without `tasks/`, `work/` and `tools/m4.env`, run `claude -p` with prompts that try to read `C:\Users\X\projects\cfd\README.md`, fetch a web page and run `az storage container list`; each must be denied. If the CLI is not available, the owner runs the three probes in the app. Record the answers; delete the scratch copy.
- [ ] **Step 4:** Tell the owner (G2) the folder is ready, with the start text for each blind session: *"Read README.md in this folder, then do the task `<task-id>` in `tasks/<task-id>/task.md`, following the README's rules."* Model and effort per D3.

### Task 4: Blind work (blind sessions, started by the owner)

Each blind session follows the blind README only. Per task:
- [ ] Read `README.md` and `tasks/<id>/task.md`; plan the case.
- [ ] Write the fixture in `work/<id>/attempt-1/fixture/`; check it with `m4.py local ... --until mesh` and `--until dryrun`.
- [ ] `submit`; wait (`status`); `fetch`; analyse; write `analysis.md` and plots; fill `ATTEMPTS.md`; `archive`.
- [ ] If and only if a B5.4 reason holds and fewer than three computations were used: change the case in `attempt-<n+1>/` and repeat.
- [ ] Declare the result attempt and the assessment; `archive`; end the session. The session is never resumed.

Between sessions the coordinating session reruns the pre-flight check (Task 3 Step 2), which also confirms that `work/` holds only finished tasks.

### Task 5: Transcript audit and the blind-work record (coordinating session)

- [ ] **Step 1:** Archive the blind folder and the transcripts of the blind sessions (`C:\Users\X\.claude\projects\<folder-key>\*.jsonl`) to `m4-blind/_sessions/`.
- [ ] **Step 2: Audit** each transcript: every tool call, every path it read, every command. Search for repository paths, `benchmarks`, `handwritten`, `reference`, `journal`, `release-notes`, `dist-info`, `METADATA`, `runs`, `github`, `http`, and for literature values or author names cited in reasoning. List each hit with its context; decide per hit whether it is a leak (a forbidden source was read) or only a mention. A leak is reported with the result of that task; it does not change the result.
- [ ] **Step 3:** Check `ATTEMPTS.md` against the blobs (attempt counts, `status.json`, wall times) and compute the VM hours and cost.
- [ ] **Step 4:** `scribe`: journal entry "M4 blind work" (per task: attempts, the reason for each redo, wall times, declared attempt, the session's own assessment; audit findings; VM cost). No Scorer numbers. Docs PR `docs/m4-blind-work`.

### Task 6: Scoring (coordinating session, owner gate G3) `[cfd]`

- [ ] **Step 1:** Owner lifts the Read deny rule on `benchmarks/generality/**`; the session confirms it can read a generality `benchmark.toml`.
- [ ] **Step 2:** For each task, score the declared attempt: `uv run python scripts/run_calibration.py --score <archived quantities.json> --benchmark <id> [--allow-generality]`; check the printed SHA-256 against the archived file. Then score the other attempts that produced quantities (secondary). A task with no declared or no usable attempt is "no result".
- [ ] **Step 3:** `cfd-reviewer` reads `post.py` and the case set-up of every declared attempt and states whether the reported quantities come from the solution (ADR-0010 practice), and whether the result was compared with reference data or assessed by physical checks only. Findings are reported, nothing is changed.
- [ ] **Step 4:** Owner restores the deny rule; the session confirms a Read of a generality file is denied.
- [ ] **Step 5:** `scribe`: journal entry "M4 scoring" (table: task, set, attempts used, declared attempt, Scorer result with errors and thresholds, reviewer note, audit note). Docs PR `docs/m4-scoring`.

### Task 7: Results to the owner and close (owner gate G4)

- [ ] **Step 1:** Report to the owner in Polish: the table, n = 1 per task, the limits of ADR-0011. The owner approves (G4).
- [ ] **Step 2:** README: a "Claude Code arm (M4)" subsection under Validation with the table and the limits (not comparable with the pipeline; training knowledge; generality texts drafted with Claude's help); CLAUDE.md status; ADR-0011 status Accepted (if not set at G1); design 12 unchanged except a done date. Check the VM is deallocated and report the M4 Azure cost.
- [ ] **Step 3:** `scribe`: milestone entry "M4 complete"; standard close; PR `docs/m4-complete`. M5 (the report) follows.
