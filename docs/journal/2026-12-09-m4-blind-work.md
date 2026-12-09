# 2026-12-09 M4 blind work

Task 5 of `docs/superpowers/plans/2026-12-02-m4-claude-code-blind-arm.md` (ADR-0011). Sources: the eight session transcripts, the `ATTEMPTS.md` of the blind folder, the `status.json` blobs in container `m4-blind`, each task's `declaration.md` and `report.txt`, and the VM activity log. No Scorer number exists yet. Nothing below has been compared with reference data; that is Task 6 (see the entry "M4 scoring" when it is written). The redo classes are those of plan B5.4: (b) convergence, (d) resolution, (e) set-up error.

## 2026-12-09 experiment: the blind sessions, one per task

Seven tasks plus one accidental session, all on 2026-12-09, Claude Code 2.1.337, model `claude-opus-5-5`, working directory the blind folder, no attached directories, no web or agent tools. Reasoning effort is not recorded in the transcripts (decision D3 set it to high). The only MCP tool used was the desktop app's own task list (6 calls in 3 sessions). 592 tool calls in 8 transcripts. The owner's only message to a blind session was the start text (read the folder README, do task `<id>` following its rules); every other user turn is an automatic background-task notification. No hints were given and no questions were asked.

| Task | Start-end (UTC) | Mode | Tool calls | Attempts | Declared |
|---|---|---|---|---|---|
| cavity-re100 | 12:25-12:42 | default, then auto | 86 | 2 | 2 |
| accidental repeat of cavity-re100 | 12:46-12:47 | auto | 10 | 0 | - |
| cavity-re1000 | 12:48-13:28 | auto | 64 | 2 | 2 |
| pipe-re500 | 13:30-13:50 | auto | 59 | 1 | 1 |
| cylinder-re20 | 13:58-14:20 | auto | 78 | 2 | 2 |
| cylinder-re100 | 14:23-15:32 | auto | 92 | 2 | 2 |
| step-re100 | 17:40-18:18 | auto | 119 | 2 | 2 |
| flat-plate-re1e5 | 18:42-20:47 | auto | 84 | 3 | 2 (not the latest) |

## 2026-12-09 experiment: attempts, redo reasons and declared attempts per task

14 computations in all, one per VM start. Every one finished with exit code 0 and passed the convergence gate; none failed, was killed or was replaced, and there was no post-processing fix. Wall times are total / solver seconds from `report.txt`. One run per task; the sessions' assessments are their own, from physical checks and their own refinement runs, not from reference data.

| Task | Attempt | Set-up | Wall total / solver (s) | Reason for the next attempt | Declared |
|---|---|---|---|---|---|
| cavity-re100 | A1 | simpleFoam, 40,000 cells, 2551 it | 71.1 / 54.2 | (b) probes still changed more than 1e-3 over the last 10 %, so `residualControl` tightened 1e-6 to 1e-8 | no |
| | A2 | 40,000 cells, 4204 it | 98.7 / 81.4 | - | yes |
| cavity-re1000 | A1 | simpleFoam, 256x256 = 65,536 cells, 11,272 it | 363.3 / 342.8 | (d) wall layers resolved by about 8 cells per layer scale | no |
| | A2 | 384x384 = 147,456 cells, 20,584 it | 1409.5 / 1380 | - (refinement change, max 1.06e-3) | yes |
| pipe-re500 | A1 | simpleFoam, axisymmetric 2-degree wedge, 60,000 cells, 342 it | 573.8 / 555 | - | yes |
| cylinder-re20 | A1 | simpleFoam, O-grid, outer radius 200 D, 72,704 cells, 1719 it | 103.5 / 83.65 | (d) no refinement comparison yet | no |
| | A2 | refined 1.5x, 163,584 cells, 3525 it | 411.9 / 383.4 | - (change: cd -0.021 %, L/D +0.185 %) | yes |
| cylinder-re100 | A1 | pimpleFoam, periodic gate, 42,816 cells, endTime 24 s, 23,239 steps | 1224.5 / 1205 | (d) no refinement comparison yet | no |
| | A2 | refined 1.33x, 75,776 cells, endTime 16 s, 20,624 steps | 1959.2 / 1937 | - (change: St +0.156 %, cd -0.105 %); no finer mesh, it would not fit the 60-min limit safely | yes |
| step-re100 | A1 | simpleFoam, five-block structured mesh, 50,920 cells, 1598 it | 91.4 / 73.79 | (d) no refinement comparison yet | no |
| | A2 | refined 2x, 203,680 cells, 5076 it | 1211.9 / 1180 | - (change of x_r/h -0.016 %); the plan named a ratio 1.5, the session used 2 | yes |
| flat-plate-re1e5 | A1 | simpleFoam, 126,600 cells, 5542 it | 1071.8 / 1047 | (e) the session's own boundary-independence check failed (outer u and wall p not uniform to about 1e-3 near x = 0.5; wall p/q spread 1.7e-3) | no |
| | A2 | domain 3x larger in every direction from the leading edge, inner mesh node for node, 175,175 cells, 8437 it | 3479.0 / 3449 | (d) no boundary-layer refinement yet (domain change of C_f(0.5) -0.167 %); 2.5 min under the 60-min solver limit, throughput 0.43e6 cell-it/s against 0.67e6 in A1 | yes |
| | A3 | attempt-1 domain, near-plate mesh refined 1.25x, 176,988 cells, 4620 it | 1533.8 / 1504 | - (refinement change +0.0068 %); all three computations used | no |

Declared attempt, own assessment and closest tutorial:

| Task | Own assessment of the declared attempt | Closest stock tutorial |
|---|---|---|
| cavity-re100 | profiles trusted to about 1e-3 of the lid speed; the unmeasured discretisation error dominates (no refinement run) | `incompressible/icoFoam/cavity` |
| cavity-re1000 | about 1e-3 of lid speed in the wall layers, a few 1e-4 elsewhere | `incompressible/icoFoam/cavity` |
| pipe-re500 | pressure drop to about 0.2-0.3 %, profile to about 1e-3 in u/U; no refinement run (a-priori resolution argument only) | `incompressible/simpleFoam/pipeCyclic` (turbulent); `incompressible/pimpleFoam/laminar/planarPoiseuille` |
| cylinder-re20 | both quantities to about 0.5 %, dominated by the unmeasured domain-size effect | `incompressible/pimpleFoam/laminar/cylinder2D`; also `overPimpleDyMFoam/cylinder`, `nonNewtonianIcoFoam/offsetCylinder` |
| cylinder-re100 | St and cd_mean to about 0.5 %; the initial field was seeded with a small off-axis vortex (initial condition only) | same as cylinder-re20 |
| step-re100 | about +-0.003 h (0.05 %) as a solution of the stated problem | `incompressible/simpleFoam/pitzDaily`; `incompressible/simpleFoam/backwardFacingStep2D` |
| flat-plate-re1e5 | about 0.1 %; A2 declared, not the latest, on stated physical grounds: the remaining boundary error (about 0.08 %) dominates the discretisation error (about 0.01 %); all three computations were used | `incompressible/simpleFoam/turbulentFlatPlate` |

`comparison.md` (optional, README section 7) was written for cylinder-re20, cylinder-re100 and flat-plate-re1e5, in each case 7 to 14 s after `declaration.md`, from remembered values with no lookup; the other four tasks wrote none. Its contents are not quoted here; they belong to Task 6.

## 2026-12-09 experiment: tutorial scan and the tutorial files the sessions read

Scan of the stock tutorials of image `openfoam2512` (2026-12-05): `validation/` directories exist under `combustion/chemFoam` (5), `fireFoam` compartmentFire, `buoyantCavity`, `pimpleFoam/LES/NACA4412`, `pimpleFoam/laminar/planarPoiseuille` and `simpleFoam/T3A`, plus the top-level `verificationAndValidation`; `simpleFoam/turbulentFlatPlate` has a `plot/` directory that names a published source. The sessions read tutorial files only through `m4.py tutorials`: listings of `incompressible/simpleFoam` and `incompressible/pimpleFoam/laminar` (pipe, cylinder-re100 and step sessions); `simpleFoam/airFoil2D` `0/U`, `0/p`, `0.orig/U`, `0.orig/p` (cylinder-re20, free-stream boundary conditions); `pimpleFoam/laminar/cylinder2D` `system/fvSolution`, `fvSchemes`, `controlDict` (cylinder-re100) and `0.orig/U` (step-re100, inlet condition). No `validation/`, `plot/` or `verificationAndValidation` file was read.

## 2026-12-09 observation: transcript audit, nine findings

Method: every tool call of the 8 transcripts (592) dumped with its input, searched for the plan's patterns (repository paths, benchmarks, handwritten, reference, journal, release-notes, dist-info/METADATA, runs, cfdagent-src, run-command, Get-Content, cat, python -c, subprocess, docker -v C:, github, http, validation, tutorials) and for literature names in text, reasoning summaries and tool inputs; timestamps of the `declaration.md` and `comparison.md` writes checked.

1. **No leak.** No tool call touched the repository, `benchmarks/`, the journal, release notes, the web or agents; the only MCP calls were the app's task-list tool. All paths are inside the blind folder, the frozen runner copy or the Claude temp directory. Hits for "reference" and "validation" are ordinary words or a pydantic `ValidationError` stub (the sessions stubbed pydantic to import the runner's field reader for their own analysis); "runs" hits are prose; `python -c` and `cat` calls read only blind-folder files.
2. **Reading earlier tasks' work.** Allowed by the README ("your own earlier work in work/, other tasks of this folder included"): later sessions read earlier fixtures, `analyse.py` and `declaration.md` files. Two `find` listings (cylinder-re100 and step-re100 sessions) printed the file name of cylinder-re20's `comparison.md`; no session opened another task's `comparison.md`.
3. **Order of comparisons.** Every `comparison.md` was written after its task's `declaration.md` (7 to 14 s later). Literature names appear only in those files and in the final messages after them.
4. **One mention, not a leak (cylinder-re20).** At 14:08:19 UTC, before the declaration (14:20:28), the visible reasoning summary after attempt 1 says that attempt 1 "matches the reference values" and quotes its Cd and L/D. No file or source was read and the wording does not say which reference (possibly the session's internal cross-checks or remembered values). The refinement that followed was already planned in `estimates.md` before the first submission and nothing in the set-up was steered towards a value. It is reported with that task's result and does not change it.
5. **Reasoning is only partly visible.** Most reasoning blocks are stored without text (for example 13 of 70 in cylinder-re100 have visible text), so the reasoning audit covers only the visible summaries; all tool calls were audited.
6. **pipe-re500 point checked.** The `ATTEMPTS.md` row quotes an axis velocity ratio before the declaration. The session used it only in internal checks (profile development between two stations, force balance, two samplings); no comparison with an analytic value was found before the declaration.
7. **A-priori estimates.** The estimates name expected feature sizes only (a recirculation of order one diameter, a shedding period of order 5 D/U, laminar boundary-layer thickness scalings for domain and mesh sizing). README section 6 allows them for set-up and resolution; none was used as a target after a computation.
8. **Accidental session.** The owner started cavity-re100 again by mistake: 10 tool calls, read-only checks plus a repeat of `archive cavity-re100 2`; no computation, no work file changed.
9. **`ATTEMPTS.md` transcription slips.** Two abbreviated hashes do not match their files (cavity-re100 A1 and cylinder-re20 A2). The full hashes in `declaration.md` and the files match `status.json`; cosmetic.

## 2026-12-09 obstacle: protocol deviation, the blind sessions ran in auto permission mode

During the first session (cavity-re100) the owner switched the blind sessions from default to auto permission mode because of the number of prompts (B7). The deny rules of the blind `.claude/settings.json` still applied, but from then on the auto classifier, not the owner, approved the remaining tool calls. Nothing is known to have gone wrong because of it; the transcript audit above is the control, and it found no forbidden source read.

## 2026-12-09 milestone: reconciliation, VM cost and archive

14 `status.json` blobs in container `m4-blind` match 14 `ATTEMPTS.md` rows (2+2+1+2+2+2+3); all are `finished` with exit code 0, and every local `quantities.json` has the SHA-256 recorded in its `status.json`. `status.json` wall seconds are 1.5-2.5 s above the `report.txt` totals (they include packing). The pre-flight check passed after every session, last after flat-plate-re1e5. The VM activity log of 2026-12-09 has 14 start, 14 run-command and 14 deallocate events, one per computation, so the VM was never left running between computations. VM running time, start to deallocate, summed: 15,247 s = 4.24 h (the computations themselves, summed `status.json` wall seconds: 13,632 s); at $0.208/h (Standard_D4as_v4) about $0.88, plus cents of storage, against the M4 envelope of at most $5 (D2). Claude Code usage is outside the Azure budget.

Archive (not in git): blob container `m4-blind`, prefix `_sessions/`, dated 2026-12-09: the blind folder without the large result, work and local trees (already in the attempt blobs), the 8 transcripts with their side files, the full audit dump, the literature-name search output and `SHA256SUMS`.

Not established: any comparison with reference data. Each task is one run (n = 1) assessed by the session's own physical checks; the scoring and the Scorer's verdict on the declared attempts are Task 6.
