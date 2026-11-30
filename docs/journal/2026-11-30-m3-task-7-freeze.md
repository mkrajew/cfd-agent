# 2026-11-30 M3 Task 7: freeze of v0.3.0

Task 7 of `docs/superpowers/plans/2026-11-26-m3-fixes-and-gpt-5-4-campaign.md`, in two phases (2026-11-29 and 2026-11-30).

## 2026-11-29 experiment: five calibrations passed before the freeze

PRs #119 to #123 were merged, and CI on `main` at 9213af3 was green in all 7 jobs. `run_calibration.py --gate` ran on the laptop without an LLM, in a test image built from that commit with `--pull --no-cache`, and all five hand-written cases passed the Scorer (compared with reference data) and the convergence gate. This exercises the tool gates and the convergence gate, not the plan gate or the case check.

| Case (ranks) | Compared with reference data: error (threshold) | Convergence gate | Time |
|---|---|---|---|
| `cavity_re100` (1) | u 0.00488 (0.05), v 0.00874 (0.05) | pass | 32 s |
| `cavity_re1000` (1) | u 0.00544 (0.05), v 0.0105 (0.05) | pass: `residualControl`, 1094 iterations | 21 s |
| `pipe_re500` (1) | velocity profile 0.00357 (0.03), pressure drop 0.00460 (0.05) | pass: `residualControl`, 135 iterations | 8 s |
| `cylinder_re20` (1) | `cd` 0.00551 (0.04), recirculation length 0.00965 (0.1) | pass: `residualControl`, 692 iterations | 32 s |
| `cylinder_re100` (4) | Strouhal 0.1637 (range 0.16 to 0.17), `cd_mean` 0.00426 (0.05) | pass: periodicity of Cl, 24.6 periods | 471 s (solver 459 s) |

## 2026-11-29 decision: gpt-5.4 recorded in Bicep without a deployment

`infra/main.bicep` now records the existing `gpt-5.4` deployment (format OpenAI, version 2026-03-05, GlobalStandard, capacity 100). `what-if` gave 14 Modify, 7 NoChange and 1 Ignore, against 13, 7 and 1 for the template without the new entry; the only difference is the `gpt-5.4` entry, with no format, version, SKU or capacity delta. The plan allows a deployment only without changes to existing resources, so nothing was deployed (cost $0); reading the other Modify rows as service defaults or `what-if` noise has not been tested by any deployment.

## 2026-11-29 milestone: version 0.3.0 merged

PR #124 bumped the version to 0.3.0 and carried the Bicep record; `code-reviewer` returned `approve`, and the local suite gave 3235 passed and 159 skipped. The main session merged it as 0c6b2e8cb0d36577ab2dac4fa991c5b5c2d88bf5.

## 2026-11-29 obstacle: the service may change the model version on its own (unresolved)

All three model deployments, `gpt-5.4` included, have `versionUpgradeOption=OnceNewDefaultVersionAvailable`, and the template sets it for none of them, so the service may move `gpt-5.4` to a new default version, possibly during the campaign. No live setting was changed. The campaign runbook has the deployment version read (read-only) before and after the campaign, which shows a change but does not prevent one.

## 2026-11-29 obstacle: deferred minor findings reported before the tag (unresolved)

These were reported with approval point D8; they come from earlier task hand-overs and were not re-checked in Task 7.

1. "Last two writes" is still advised in three places: `prompts/case_setup.md`, rule 8 of `knowledge/notes/transient-time-step.md` and the `summary.md` text in `orchestrator.py`.
2. The `NOT_ENDED_RULE` gate message gives no action for a drifting monitor.
3. `prompts/case_setup.md` says that `forceCoeffs` fails without `CofR`; this was reported as wrong and is not confirmed by `cfd-reviewer`.
4. Non-perpendicular `liftDir` and `dragDir` pass the check.
5. A model-service outage during the Critic leaves a run `completed`, so the campaign does not stop.

## 2026-11-30 decision: D8, tag v0.3.0 with the open items frozen in

The owner approved the tag, relayed by the main session (the owner's words in chat, translated from Polish: "Yes, tag it."). The relayed approval did not mention the two obstacles above (automatic model-version upgrade and deferred findings); the tag was made with no change for them, so v0.3.0 was frozen with these items open.

## 2026-11-30 milestone: v0.3.0 tagged and its image published

The lightweight tag `v0.3.0` (the same kind as `v0.2.0`) was set on 0c6b2e8cb0d36577ab2dac4fa991c5b5c2d88bf5 and pushed alone, and all 7 jobs of the tag's CI run 46369713838 were green, publish included. The image tags `:0.3.0` and `:sha-0c6b2e8` have the same digest, `sha256:4aa94ac263569049a05a6ef9f7a8a24c3de66b80a00764bdabe81b2eab2e3d5f`, and the image pulled on the VM has this digest.

## 2026-11-30 decision: frozen campaign configuration and prompts

The campaign uses `gpt-5.4` with reasoning effort medium, repair mode `in_place`, a wall clock of 240 min and a cap of $10 per run, and a campaign budget of $50 of tracked model cost; everything else stays at its default (3 attempts per stage, 10 fix loops, 4 ranks, 2 Critic rounds). The model deployment version read before the VM start was 2026-03-05. The prompt hashes below are the `prompt_versions` in the run record of the VM replay at the tag.

| Agent | Prompt hash |
|---|---|
| `analyst` | cd56244664b9 |
| `case_setup` | 806add73b3c8 |
| `critic` | 37019fea9dea |
| `geometry` | 589fa88723a6 |
| `mesh` | d15a261be5ae |
| `planner` | e4c632aad01c |
| `solver_runner` | 77250c58271a |

## 2026-11-30 milestone: frozen build checked on the VM without a model call

`vm-host-setup.sh` at the tag commit exited with 0 (51 s including the image pull), `/etc/cfdagent/env` names that commit and image `sha-0c6b2e8`, the checkout (after `git fetch --tags`) describes as `v0.3.0` with an empty `status --porcelain` before and after the timing run below, `verify_sandbox.py` passed 7 of 7, and `cfdagent run --help` lists `--wall-clock-min`. The scripted replay `20261130-071957-lid-driven-cavity-flow-at-re-100`, with default limits and a scripted model, not the campaign configuration, completed in 60 s wall time: the Scorer passed (compared with reference data, errors 0.0049 and 0.0087, within thresholds), the scripted Critic returned `success`, the upload of 254 files finished (254 blobs counted from the laptop), and the run record has `cfdagent_version` 0.3.0 and the tag's commit as `source_commit`. `docs/runbooks/m3-campaign.md` was written for Tasks 8 and 10.

## 2026-11-30 experiment: hand-written cylinder at Re 100 timed on the VM

The hand-written `cylinder_re100` case (25,444 cells) ran on the VM (4 vCPU, 4 ranks, no model) and passed the convergence gate and the comparison with reference data: Strouhal 0.1637 (range 0.16 to 0.17), `cd_mean` error 0.0043 (threshold 0.05). It took 798 s in the solver and 811 s for the whole case (813 s for `docker run`, about 13.5 min), against 459 s and 471 s on the laptop. This is below the plan's mark of about 30 minutes, so no reason arose to change the 240-min wall clock; it says nothing about the mesh or time step an agent will choose, or about model time.

## 2026-11-30 experiment: detached start from `az vm run-command`

The campaign is to be started with `nohup` from `az vm run-command`. A `sleep` process started from a run-command with `sudo -u azureuser -H bash -c 'nohup ... &'`, without the `cd` and environment steps of the plan's command, was still alive when the next run-command looked, 45 s after its start. It sits in the cgroup of the run-command extension, with no CPU or memory limit on any level of that cgroup. Survival over hours, or across an update or restart of the VM agent, was not tested.

## 2026-11-30 experiment: VM time and cost of the freeze checks

The VM ran about 20 minutes (07:16:43 to 07:36:35 UTC) and was verified deallocated; compute cost was about $0.07 (computed from $0.208/h, not a billing figure), against about $0.3 announced. There was no model call, no campaign run and no change to an Azure resource.
