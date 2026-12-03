# M4 carry-over from M3

Source: the M3 campaign on the frozen build `v0.3.0` (commit 0c6b2e8, `gpt-5.4`, medium reasoning effort, `in_place` repair mode): seven runs, one per task, recorded in `docs/journal/2026-11-30-m3-task-8-development-campaign.md` (five development benchmarks) and `docs/journal/2026-12-02-m3-task-10-generality-results.md` (two generality tasks), and summed up in `docs/journal/2026-12-02-m3-complete.md`. This file lists what M3 left open. **Nothing here is decided and nothing was built.** Each item rests on one or two runs (n = 1 per task), so it names a failure class seen once, not a rate. **Items 5, 6 and 8 come from generality runs** (`step-re100`, `flat-plate-re1e5`; the step part of item 2 too). Design 9.1 says nothing learned from them may flow back into prompts or code, and ADR-0010 point 5 kept such fixes out of M3. If any of these is built, the build is no longer one for which those two tasks are unseen: they cannot be claimed as unseen tests of the changed build, and a rerun must be reported as a development result. Item 7 of the open items below asks for new texts for that reason. Each item is phrased as a general rule, in the sense of the generality rule of `CLAUDE.md`: if the owner chooses to build any of them, it goes into prompts, notes and tool code without anything specific to a benchmark. Sizes are rough (S small, M medium). M3 changed no code after the freeze, so none of these was tried.

When this file was written, M4 was the report (design 12). Since ADR-0011 (2026-12-02) M4 is the Claude Code blind arm and the report is M5; read "M4" in this file as the report milestone, now M5. The owner decides which items, if any, are built before the report is written, and which are only described in it as limits of the system.

## Failures that ended runs

### 1. Extruding a 2D surface mesh into a mesh that is one cell thick (M)

Evidence: both cylinder runs (`cylinder-re20`, `cylinder-re100`) ended in Mesh after 3 attempts with no solver run. After a broken first mesh with extrusion and recombination on (negative-volume cells, open cells, prisms and a polyhedron among the hexahedra), the agent switched recombination off in both runs. The unrecombined meshes were all tetrahedra and so not one cell thick: mesh 2 of `cylinder-re20` (117,012 cells) and mesh 3 of `cylinder-re100` (415,881 cells, where the gate also reported a non-orthogonality of 88.8). Separately, mesh 3 of `cylinder-re20` (2,225,747 prisms, recombination on again, `checkMesh` "Mesh OK") passed the mesh checks but was rejected for exceeding the run-time ceiling and the 2,000,000-cell hard limit; the ceiling of 50,000 cells came from the Planner's unit error of item 2. In the session's reading, which was not verified, the knowledge note `gmsh-api.md` lists extrusion of an unrecombined surface mesh as a common mistake but does not say that it yields tetrahedra, and the gate message "not one cell thick" does not name that cause.

Proposal, as general rules: (a) a note on how to get a hexahedral, one-cell-thick mesh from a 2D surface mesh (a recombined, structured or transfinite surface mesh, extruded in one layer), and on what each wrong route produces; (b) the gate message for a mesh that is not one cell thick names the cell types found (`checkMesh` reports them) and the likely cause; (c) a pre-check of the mesh script's output, before `checkMesh`, for a 3D element count that is not one layer of the 2D one. Whether the same failure class appears on other bodies in a flow is not known.

### 2. The Planner's run-time estimate: unit errors and unchecked arithmetic (S)

Evidence: in `cylinder-re20` the Planner computed seconds from the prompt's cost per cell and iteration and labelled them minutes, an error by a factor of 60. Its plan said 72 minutes for 40,000 cells, which set a ceiling of 50,000 cells for the Mesh agent. The plan gate does not check the arithmetic of the estimate. In the same run Mesh 3 (2,225,747 cells) was rejected with a message that cites the scaled estimate. In `step-re100` the second Planner plan was rejected for an estimate of 129.6 min against a limit of 90, and the first attempt was cut off at the output limit, so the Planner needed 3 attempts.

Proposal, as general rules: the plan carries the estimate as cells, steps and cost per cell and step, and the gate recomputes the product and the unit conversion and rejects a mismatch; the Planner is told once, in the prompt, which unit the estimate field holds. A plan-length limit that is reached should be reported to the Planner as such (a cut-off reply is a different failure from a bad plan).

### 3. Solver cost that grows when the pressure solve stalls (M)

Evidence: in `pipe-re500` the run lost its 240-minute wall clock in the Analyst of pass 2 (counted from 0, so after the second send-back). The solver stage of one pass took 2 h 48 min for 5000 iterations on 24,000 cells with 2 ranks, and `residualControl` at 1e-10 never stopped it. The cost per iteration followed the number of GAMG pressure iterations: 0.71 s per iteration while solves ended below the limit, 2.45 s when every solve ran to the limit `maxIter` 1000 without reaching its tolerance (3785 of 5000 solves hit the limit). Why the pressure solve stalled was not tested; an earlier suspicion that a function object caused the cost was not supported by the data.

Proposal, as general rules: the Solver Runner reads the linear-solver iteration counts from the log during the run and reports, early, that solves hit `maxIter` and the time per iteration is rising, naming the levers (solver and smoother choice, relative tolerance, mesh quality, rank count); and the projection of the run time from the live step rate, which was already item 2 of `m3-carryover-from-m2.md`, so that a run stops with a projected total instead of at the wall clock. A run that is short of wall clock should also say so to the stages that are about to start another pass.

### 4. Critic send-backs that cost a run its wall clock, and solutions that are never scored (M)

Evidence: `pipe-re500` was sent back twice by the Critic. The first send-back cited an initial residual of the swirl component of a wedge case, which the convergence gate in a later pass explicitly does not judge; the second cited a profile coordinate normalised by the mesh radius instead of the task's radius, a solver that had reached `endTime` without a residual-control stop, and a pressure solve at `maxIter`. Neither earlier solution was ever scored, because the Scorer runs only after the Critic's final verdict (plan decision D5), so it is not known whether the first solution was within the thresholds.

Proposal: (a) a Critic send-back must cite a quantity the gate and the Critic agree to be in scope (the same list of what is judged, for example residuals of the solved components only); (b) for evaluation only, after the run, the Scorer is also run on the solution of each pass that reached the Analyst, and the results are stored with the record and never shown to an agent (blind evaluation is kept). That would tell, for each run, whether a send-back was a loss. (b) is a change of the evaluation design, so it needs the owner's decision.

## Results below the threshold or doubtful

### 5. A result that is low and was not examined (S, an investigation first; from a generality run)

Evidence: `step-re100` completed and failed the Scorer, compared with reference data: the reattachment length was 4.346 step heights against a reference of 5.11, an error of 14.9 % against a threshold of 8 %. A hand-written solution of the same task with the project's own tools gave 4.984 (2.5 %), so the toolchain can reach the reference. The run's mesh, schemes and its definition of the reattachment point were not examined, and the stored run was not read. This is an open question, not a finding.

Proposal: first read the stored run (read-only), and compare its mesh resolution, convection scheme order and reattachment definition with those of the hand-written solution. Only then decide whether a general rule follows. Candidates, none tested: derived quantities whose value depends on a definition (a reattachment point, a separation point, a boundary-layer thickness) should be stated with their definition and computed from a field that defines them (for example the sign change of the wall shear component), and the convection scheme order should be a stated choice in the case notes.

### 6. The Critic and the Scorer disagree (M; one case is from a generality run)

Evidence: in `step-re100` the Critic returned `success` with no send-back while the Scorer failed the run; its evidence was the residual-control stop and a recirculation length it called plausible. In the M2 acceptance series (a different model and build) the two disagreed in 2 of 4 completed runs. In M3 they agreed on both cavity passes. M3 shows one case of a failing result accepted by the Critic and none observed of the opposite (the `pipe-re500` send-backs were never scored, see item 4).

Proposal, as in item 17 of `m3-carryover-from-m2.md`: report Critic agreement as a result of its own, keep M2 and M3 separate, require every failed or passed check to cite a number or a file entry, and consider checks the Critic can compute itself instead of recalled expectations (a check of a derived quantity against a second definition, a mesh-halving comparison where the cost allows). The Critic stays blind to reference data.

### 7. The convergence gate accepts any `residualControl` stop (M)

Evidence: the `cavity-re1000` run passed the Scorer (errors 0.0159 and 0.0145 against 0.05), but its solution was not iteratively converged. Case Setup had loosened `residualControl` from 1e-10 to 1e-4, the solver stopped at iteration 3525 with the profiles still drifting, and the gate, which returns steady when `residualControl` stops the solver, did not judge the monitors or the tolerance. By the reviewer's estimate the remaining change is as large as the Scorer error, so the pass partly does not measure discretisation accuracy. The Analyst and the Critic of that run overclaimed convergence. In the `cavity-re100` run the criterion was loosened from 1e-8 to 1e-6 with negligible effect.

Proposal, as in item 3 of `m3-carryover-from-m2.md`, which M3 only partly took: judge a monitored change of the sampled profiles over the last part of the run also when `residualControl` ended it; compare a loosened tolerance with the plan's; and let the Analyst's convergence statement cite the monitored change. A pass of the Scorer on an unconverged solution should be marked in the table.

### 8. A failing Gmsh call repeated in every attempt, with the error cut before the traceback (S; from a generality run)

Evidence: in `flat-plate-re1e5` all three mesh attempts exited with code 1 and, in the saved scripts of all three, a helper called a Gmsh API function with a list inside a list, so the call fails in the Gmsh Python wrapper (the traceback ends in the wrapper's `getValue`). The run record keeps only about the first 600 characters of each error, which end before the traceback, so the record does not show what the agent saw in attempts 1 and 2. What was passed to the agent in those attempts was not checked, and whether a note or a tool misled it was not examined.

Proposal, as general rules: when a script's error is truncated for the record or for the agent's message, keep the end of the output (the traceback's last frames), not the beginning; and a repeated identical failing line across attempts should be named to the agent in the retry message ("this call failed in the previous attempt too"). A note on the shape of the arguments of the Gmsh calls that take coordinates or parameters may help; whether it would is not known.

## Open items frozen into v0.3.0, and one from the generality set

Items 1 to 6 were reported at the freeze (journal `2026-11-30-m3-task-7-freeze.md`; the "no change seen" part of item 6 was added later) and not re-checked; item 7 comes from the generality set (Task 9), after the freeze:

1. "Last two writes" is still advised in three places (`prompts/case_setup.md`, a rule of `knowledge/notes/transient-time-step.md`, the `summary.md` text in `orchestrator.py`).
2. The `NOT_ENDED_RULE` gate message gives no action for a drifting monitor.
3. `prompts/case_setup.md` says that `forceCoeffs` fails without `CofR`; this was reported as wrong and is not confirmed by `cfd-reviewer`.
4. Non-perpendicular `liftDir` and `dragDir` pass the check.
5. A model-service outage during the Critic leaves a run `completed`, so a campaign does not stop.
6. The model deployments have `versionUpgradeOption=OnceNewDefaultVersionAvailable` and the template does not set it, so the service may move `gpt-5.4` to a new default version. No change was seen: the version read before and after both campaigns was 2026-03-05.
7. The generality task texts were drafted with Claude's help (the owner then wrote close versions), so they are not independent of Claude; for a clean test of generality, M4 or later should use texts written without it, with references prepared and fixed first.

## Also seen (not decided)

- gpt-5.4 billed cost equals the tracked cost of the five development runs to the cent ($12.3595), so the cached-token pricing of M3 Task 2 works; the cost cap no longer stops runs early on a billing difference (five runs, one model).
- Of the seven runs, two passed the Scorer, one completed and failed it, and four failed before any result was scored: three at Mesh (no solver run) and one in the Analyst at the wall clock. This is a description of these seven runs, not a rate.
- The idle environment costs about $8.6 a month; the owner chose to keep it (journal `2026-12-02-m3-complete.md`).
