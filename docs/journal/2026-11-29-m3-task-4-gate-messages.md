# 2026-11-29 M3 Task 4: gate and message fixes

Task 4 of `docs/superpowers/plans/2026-11-26-m3-fixes-and-gpt-5-4-campaign.md` (carry-over 13 and parts of carry-over 1 and 3): stop failures seen in the M2 live series cheaply and early.

## 2026-11-29 decision: the plan gate checks the suggested solver

In an M2 run (carry-over 13) the plan gate accepted a solver that the pipeline does not run, and the run ended at the start of Case Setup as an `internal_error`, with no attempt made. In commit 970ad69 the gate rejects such a solver, as well as `simpleFoam` for a transient plan and `icoFoam` for a turbulent one, and the Planner prompt names the three supported solvers (`KNOWN_SOLVERS` moved to `casespec`). Eight existing Planner test cases (from three test functions) had planned a transient flow with `simpleFoam` and were changed to `pimpleFoam`.

## 2026-11-29 decision: check the scaled run time after meshing

In commit 85f2a3c the Mesh gate uses a cell ceiling, the lower of `max_cells` and the number of cells at which the plan's own run-time estimate, scaled with the cell count, reaches the 90-minute limit; the gate, the stage's opening message and `prompts/mesh.md` name it. In unit tests with numbers modelled on carry-over 1 (53 min for 100,000 cells) the ceiling is 169,811 cells, and a 551,895-cell mesh is rejected with a scaled time of 292.5 minutes. The linear scaling is optimistic when a finer mesh also needs a smaller time step, and it trusts the plan's cost per cell, which in that M2 run was itself far too low (about 31 us per cell-step observed against 5 us) and which this check does not correct. The code reviewer noted a campaign risk: the headroom above the planned cell count depends on how close the Planner's time estimate is to the limit (an 89-minute estimate allows about 1.1 % more cells, a 90-minute estimate none), and the Planner prompt does not say that its estimate now limits the mesh.

## 2026-11-29 decision: correct the convergence and run-time texts shown to agents

In commit e6800d2 the convergence gate no longer advises loosening `residualControl`, and the Solver Runner is no longer told that the plan's run-time estimate is for one core. The Analyst prompt, the Analyst gate message and two knowledge notes now ask for two write times at least 100 iterations apart (time steps for a steady plan marched in time) instead of the last two, which in an M2 run (carry-over 3) compared iterations 2900 and 2901; the prompt's code example picks such a pair using the time step from the solver log. The figure of 100 iterations is the plan's project heuristic and is unverified: the CFD reviewer knows no literature source for it.

## 2026-11-29 milestone: the Task 4 fixes are implemented and reviewed

At e6800d2 `uv run pytest` gave 2915 passed and 159 skipped (before the task: 2871 passed, 159 skipped), and `ruff check`, `ruff format --check` and pre-commit on all files passed; integration tests were not run (the plan does not mark the task as an integration task). `code-reviewer` and `cfd-reviewer` (Sonnet, effort xhigh), each given only the diff and the plan task, both returned `approve` in the first round with no critical or important finding, so there was no fix round. Only unit tests were used, with no Azure, VM or model cost ($0); because no live model run was made, whether any of this changes the behaviour of a live run is not measured.

## 2026-11-29 obstacle: the longer convergence rule did not fit into the fix request

The plan had warned that a fix request keeps only the first 600 characters of the gate text (`GATE_TEXT_CHARS`): with the first draft of the new rule (448 characters) and six residual fields above the limit, the list of those fields ended at character 661. The rule was shortened to 406 characters and the cut raised to 650, which leaves the Solver Runner's own instruction in a fix request 50 fewer characters. With eight residual fields the list of fields above the limit is still cut.

## 2026-11-29 obstacle: the prompt's new pair selection affected an existing test

The full test suite found that an existing test runs the Analyst prompt's code example on a small case with write times 0.5 and 1; its times were moved to 100 and 200. Six variants of the pair selection, each running the code example on such a case, were added; three of them fail on the old prompt, including the one with write times 2900 and 2901.

## 2026-11-29 obstacle: deferred review minors remain unresolved

The minor findings are deferred and listed in the pull request; in the texts, the new not-ended rule gives no action when a monitor already exists and still drifts, its "the run passes once it stops changing" understates that every monitored column must be steady, and the run-time mesh message states the linearly scaled time without saying that it is optimistic. Two force values 100 iterations apart can still hide an oscillation, and the code example's step count, based on the last logged time step only, is approximate with an adjustable time step. The Case Setup prompt, a note on the transient time step and the orchestrator's `summary.md` text still speak of the last write times, so a run with a large write interval may have no valid pair. Also deferred are a stale comment about the executor's solver list left in `case_setup.py` and a few test gaps found by mutation (12 of 16 mutations were caught).

## 2026-11-29 observation: reviewer agents reported their own process incidents

By its own report, `code-reviewer` again used a `read -t` loop to wait for its own background run, which does what the blocked foreground `sleep` would do, and read the output file several times although told not to poll, despite an instruction in its prompt not to work around blocks (the same kind of incident as in the Task 2 entry of this date). Both reviewers also reported that their whole-tree `ruff check .` may have parsed Python files under `benchmarks/`, although their prompts told them not to read or search there, and `cfd-reviewer` also ran one root-level search limited by file pattern to `src/`, `tests/` and `scripts/`; by their own reports, neither was shown any contents from `benchmarks/`. Both left the working tree unchanged (checked with `git status`).
