# 2026-11-30 M3 Task 8: development campaign

Task 8 of `docs/superpowers/plans/2026-11-26-m3-fixes-and-gpt-5-4-campaign.md`. Frozen build and configuration: `2026-11-30-m3-task-7-freeze.md`. Campaign log: `m3-log.jsonl` (copied verbatim from the VM; SHA-256 on the VM and of the copy `cfb0b8af47b28459a8073e04424abfb9cc08dd2f3b7751a1c9179534fa03d6c7`); run notes: `m3-run-notes.json`.

Limits that stand with all results below: one run per benchmark is an observation, not a success rate. Scorer results are compared with reference data; the Critic judges physical checks only. The results do not compare gpt-5.4 with gpt-oss-120b (different build, cap and wall clock). A pass shows no grid or domain independence.

## 2026-11-30 decision: owner approval and campaign configuration

The owner approved Task 8 in the words "yes, start it" (relayed, translated from Polish), and the main session started the campaign session. The frozen build v0.3.0 (0c6b2e8) ran with `gpt-5.4`, reasoning effort medium, repair mode `in_place`, a wall clock of 240 min and a cap of $10 per run, and a campaign budget of $50.

## 2026-11-30 decision: campaign split into three batches

The campaign started at about 09:13 Europe/Warsaw, past the runbook's latest start (06:30) for a four-run batch, so the session used the runbook's split with the same log and run order: the canary `cavity-re100` at 09:13, `cavity-re1000` and `pipe-re500` at 09:46, and `cylinder-re20` and `cylinder-re100` at 14:17 (latest start for two runs: 14:30). The benchmark list in `m3-dev.json` was edited between batches while nothing ran, and the first batch's `m3-dev.out` was renamed `m3-dev.part1.out`. The batches ended in time, and everything had finished by about 14:55 Warsaw time.

## 2026-11-30 experiment: five development runs on gpt-5.4, one per benchmark

The table is the output of `scripts/campaign_table.py`. "valid" in it means only that no invalidity was declared; the owner decides validity.

| run id | benchmark | task set | commit | cap USD | wall-clock limit | status | failed stage | Scorer | errors | post.py check | Critic verdict | Critic rounds | earlier pass reached the Analyst | agrees | attempts per stage | fix loops | tokens in (cached) / out | tracked USD | wall min | served model | image | validity | repeat of |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 20261130-081339-lid-driven-cavity-flow-at-re-100 | cavity-re100 | development | 0c6b2e8cb0d3 | 10 | 240 min | completed | - | pass | u_vertical_centreline 0.004889/0.05 pass; v_horizontal_centreline 0.008967/0.05 pass | ok | success | 0 | no | yes | planner 1, geometry 1, mesh 1, case_setup 3, solver_runner 3, analyst 1, critic 1 | 2 | 1500611 (1290496) / 81923 | 2.0768 | 24.3 | gpt-5.4-2026-03-05 | ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8 | valid | - |
| 20261130-084611-lid-driven-cavity-flow-at-re-1000 | cavity-re1000 | development | 0c6b2e8cb0d3 | 10 | 240 min | completed | - | pass | u_vertical_centreline 0.01588/0.05 pass; v_horizontal_centreline 0.01451/0.05 pass | ok | success | 0 | no | yes | planner 1, geometry 1, mesh 1, case_setup 2, solver_runner 2, analyst 1, critic 1 | 1 | 1178660 (958336) / 72559 | 1.8788 | 24.3 | gpt-5.4-2026-03-05 | ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8 | valid | - |
| 20261130-091106-laminar-flow-in-a-circular-pipe-at-re-50 | pipe-re500 | development | 0c6b2e8cb0d3 | 10 | 240 min | failed | analyst | - | - | - | - | 2 | yes | - | planner 1, geometry 1, mesh 1, case_setup 3, solver_runner 3, analyst 2, critic 2 | 2 | 4332586 (3941376) / 250366 | 5.7189 | 241.6 | gpt-5.4-2026-03-05 | ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8 | valid | - |
| 20261130-131725-flow-past-a-circular-cylinder-at-re-20 | cylinder-re20 | development | 0c6b2e8cb0d3 | 10 | 240 min | failed | mesh | - | - | - | - | 0 | no | - | planner 2, geometry 1, mesh 3 | 0 | 533874 (477696) / 86680 | 1.5601 | 24.1 | gpt-5.4-2026-03-05 | ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8 | valid | - |
| 20261130-134136-flow-past-a-circular-cylinder-at-re-100 | cylinder-re100 | development | 0c6b2e8cb0d3 | 10 | 240 min | failed | mesh | - | - | - | - | 0 | no | - | planner 2, geometry 1, mesh 3 | 0 | 459842 (401792) / 58632 | 1.1251 | 12.5 | gpt-5.4-2026-03-05 | ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8 | valid | - |

One row per run. One run per task is an observation, not a success rate. 'Scorer' is compared with reference data; the Critic judges physical checks only.

## 2026-11-30 milestone: campaign run on the frozen build and records checked

Before the start the checkout described as `v0.3.0` with an empty `status --porcelain` (both checked again before batches 2 and 3), the image was `sha-0c6b2e8`, 39 GB of disk were free, no campaign or run process existed, and there was no earlier campaign directory or log. All five records show the `gpt-5.4` deployment at medium effort for all 7 agents, `in_place`, 14400 s, $10, the tag commit as `source_commit`, image `sha-0c6b2e8`, served model `gpt-5.4-2026-03-05`, cached tokens above 0 and no `internal_error`; the deployment version read before the VM start and after the last run was 2026-03-05 both times (upgrade option `OnceNewDefaultVersionAvailable`). Each run's last upload line read "upload: done" (2913, 2889, 2098, 123 and 112 files in run order), the campaign output files have no "campaign:" line (no budget stop, broken run or refusal), and the canary checks all passed.

## 2026-11-30 experiment: cost of the campaign

Tracked model cost was $12.3595: `cavity-re100` 2.0768, `cavity-re1000` 1.8788, `pipe-re500` 5.7189, `cylinder-re20` 1.5601 and `cylinder-re100` 1.1251. The VM ran from the start request at 08:12:27Z to verified deallocation ("VM deallocated") at 13:59:13Z, about 5 h 47 min or about $1.20 (computed at $0.208/h, not a billing figure); Cost Management was not queried and Blob write cost was not measured. No Azure resource was changed, there was no repeat, fix or new freeze, and nothing in `src/`, `docker/` or `scripts/` changed.

## 2026-11-30 observation: no run looks invalid to the campaign session (owner decides)

In the session's assessment, no run looks invalid under the run rules. No retry, HTTP 429/5xx or disk line was found in the `pipe-re500` `run.log`; the retry and service patterns were searched in that run's log only.

## 2026-11-30 observation: provenance review of the two Scorer passes

A `cfd-reviewer` review (Sonnet, effort xhigh; it ran no solver) gave `post_check` ok for both passing runs: no scored value was hard-coded, theoretical or prescribed, and `quantities.json` equals the deduplicated solver sample files. The reviewer's own cell-field interpolation differed by at most 2.4e-4 (Re 100) and 1.3e-3 (Re 1000), and it reproduced the Scorer errors.

## 2026-11-30 obstacle: the passing cavity-re1000 solution is not iteratively converged (unresolved)

According to the review, after a failed first pass the agent loosened `residualControl` from 1e-10 to 1e-4 although the gate message advised against loosening (it also raised `endTime` and added a probe), and the solver stopped at iteration 3525 with the profiles still drifting (largest change per 100 iterations 2.8e-3 up to iteration 3500); the session confirmed 1e-4 for p and U in the final `fvSolution`. The estimated remaining change, about 0.017 (u) and 0.020 (v) in lid-speed units, is as large as or larger than the Scorer errors compared with reference data (0.0159 and 0.0145), so the u error mostly does not measure discretisation accuracy; the converged errors are estimated, not computed, at about 0.003 (u) and 0.014 (v), still below the 0.05 threshold. In `cavity-re100` the agent loosened the criterion from 1e-8 to 1e-6, with negligible effect according to the review.

## 2026-11-30 obstacle: the convergence gate accepts any `residualControl` stop (unresolved)

The review found that the gate returns steady once `residualControl` stops the solver, without judging the monitors or the chosen tolerance (`src/cfdagent/tools/convergence.py`, about lines 254-260). By the reviewer's calculation (the gate code was not run), the `cavity-re1000` centre probe varied by 4.0 % (Ux) and 9.5 % (Uy) over the last 10 % of iterations, against a monitor limit of 0.1 %. The reviewer judged this not a run-rule (b) case, because the gate accepted weak work and did not reject correct work.

## 2026-11-30 observation: overclaims and limits on checks and blindness

The review found that the Analyst and the Critic of `cavity-re1000` overclaim convergence, that the `cavity-re100` case notes say central differencing while `fvSchemes` uses `linearUpwind`, and that the flux check is empty for all-wall cases. The `cavity-re1000` plan calls the task a "cavity benchmark" although the task text never says "benchmark", so the model appears to recognise the case, which limits any claim of blindness; no reference value was found in any artefact, and the agents' knowledge reads include the stock `icoFoam` cavity tutorial.

## 2026-11-30 obstacle: pipe-re500 ran out of wall clock after two Critic send-backs (unresolved)

The run failed on the 240-min limit in the Analyst of pass 2 (passes counted from 0) and was not scored. In pass 0 (2 ranks), `residualControl` (on p only) stopped the solver at iteration 387, the convergence gate passed the solution and the Analyst wrote its outputs, but the Critic sent it back, citing an initial residual of Uz of about 0.115 and a linear solve at 1000 iterations; Uz is the swirl component of the wedge, which the gate's monitored-change criterion in a later pass explicitly does not judge. At the second send-back, the profile coordinate was normalised by the mesh radius 0.00499524 m instead of the task's R = 0.005 m, the solver had reached `endTime` without a residual-control stop and the pressure solve had hit `maxIter`; neither earlier solution was ever scored, because the Scorer runs only after the Critic step (the known consequence in plan decision D5).

## 2026-11-30 observation: pipe-re500 solver cost per iteration grew in pass 1 (cause not verified)

The pass 0 log (`attempts/solver_runner-1/case/log.simpleFoam`) shows 387 iterations at an ExecutionTime of 370.35 s, about 0.96 s per iteration; this corrects the main session's earlier read-only observation, which had said 2000 iterations and 0.2 s per iteration. The pass 1 solver stage took 2 h 48 min (2 ranks, 24000 cells, 5000 iterations): ExecutionTime was 51 s at step 100, 714 s at step 1000 and 10012 s at step 5000, an average of about 0.5 s per iteration up to step 100 and 2.0 s over all 5000, and `residualControl` at 1e-10 for p and U never stopped it early (timing observation taken read-only by the main session at 13:01Z). A likely cost is a `multiFieldValue` of two `surfaceFieldValue` entries on `cuttingPlane` surfaces with `writeInterval` 1, but pass 1 also tightened the linear solvers (p: tolerance 1e-12, `relTol` 0.01; U: `relTol` 0, `maxIter` 10000), and in the last iteration the pressure solve ran 1000 GAMG iterations without reaching 1e-12; neither cause is confirmed. It is a candidate general lesson for M4; no code was changed.

## 2026-11-30 obstacle: cylinder-re20 failed at Mesh after 3 attempts, with no solver run (unresolved)

The first Planner attempt was rejected (180 min estimate, limit 90); the second estimated 72 min for 40000 cells with a half-domain symmetry reduction, which set a ceiling of 50000 cells, stated to the Mesh agent in its first message. Mesh 1 (33410 cells, extrusion with `recombine=True`) failed 4 `checkMesh` checks, with one negative-volume cell and 17 prisms and 1 polyhedron among the hexahedra; mesh 2 (117012 cells, `recombine=False`) was all tetrahedra and so not one cell thick (it also exceeded the ceiling, which the error list did not mention). Mesh 3 (2225747 cells, all prisms, `checkMesh` "Mesh OK", max non-orthogonality 26.2, skewness 0.41) was rejected only on the cell ceiling (scaled estimate 4006 min); the gate acted as designed (M3 Task 4), the ceiling derives from the agent's own run-time estimate, which looks very pessimistic, and the run time of the 2.2 million cells was not tested.

## 2026-11-30 obstacle: cylinder-re100 failed at Mesh after 3 attempts (unresolved)

The first Planner attempt was rejected (320 min); the second estimated 64 min for 80000 cells, which set a ceiling of 112500 cells, stated to the Mesh agent. Mesh 1 (83961 cells, `recombine=True`) had open cells, wrong face pyramids and max non-orthogonality 171, with 7 prisms and 1 polyhedron; in attempt 2 `mesh.py` exited with code 1; mesh 3 (415881 tetrahedra, `recombine=False`) was not one cell thick.

## 2026-11-30 observation: the Mesh agent switched extrusion recombination off after a broken mesh

In both cylinder runs the agent switched recombination off after the broken first mesh (in `cylinder-re20` it switched it on again in attempt 3); in `cylinder-re100` its script says it did so to avoid invalid mixed cells. In the session's reading (not verified), a candidate general lesson is that the knowledge note `gmsh-api.md` lists "Extruding an unrecombined surface mesh: prisms, not hexahedra" under common mistakes but does not say that extrusion with `recombine=False` gives tetrahedra; whether this misled the agent is not established. The "not one cell thick" gate message does not name tetrahedra as the cause. No code or note changed during the campaign.

## 2026-11-30 obstacle: validity decisions and follow-ups open after the campaign (unresolved)

The owner's validity decisions for the five runs are open. Candidate M4 follow-ups are the gate gap at a `residualControl` stop, the Critic judging the wedge swirl residual, scores lost to Critic send-backs, the growth in solver cost, and the extrusion recombination note and gate message. Next are the docs PR "docs: M3 development campaign" and, later, Tasks 9 and 10.
