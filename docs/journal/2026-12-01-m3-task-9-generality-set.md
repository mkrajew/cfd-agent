# 2026-12-01 M3 Task 9: generality test set

Task 9 of `docs/superpowers/plans/2026-11-26-m3-fixes-and-gpt-5-4-campaign.md`; the work ran from the evening of 2026-11-30. Data: `benchmarks/generality/`, commits 6430a0b and 4817bea. This entry holds the references and thresholds, so that Tasks 10 and 11 can use it without access to that directory; a session that makes a run-rule (b) fix must not read it (plan, run rules).

## 2026-12-01 decision: two generality tasks and the provenance of their texts (D6)

The owner chose two tasks, a laminar backward-facing step and then a laminar flat plate, the two families the plan recommended (a plane channel is the closest relative of the pipe benchmark, and the heated cavity is outside the solvers' limits). **Departure from plan Task 9 Step 1 and design 9.1, at the owner's request:** the main session first drafted both task texts; after reading the drafts, the owner wrote their own versions, which are close to them but drop the drafts' explicit definitions of Re and of the recirculation length and the plate's velocity profile. The tasks were therefore not written independently of Claude, and this must be stated beside the generality results (Task 11). This session has not seen the drafts, so it does not know which geometry or numerical values came from them. Claude translated the owner's texts from Polish, and the translations were used verbatim as the task texts, apart from the one line added by the next decision.

## 2026-12-01 decision: one owner-approved output-name line in each task

The owner's texts named no result identifier, and the Scorer matches names exactly, so a correct run would probably have scored "missing quantity" (the development tasks name theirs, owner decision of 2026-10-28). The owner approved exactly one closing line in each `task.md` that names the output (answer in chat, relayed by the coordinating session: "Yes, add it"); the line fixes only the name and adds no physics and no definition.

## 2026-12-01 decision: owner approval of references, thresholds and order (D7)

The coordinating session relayed the owner's answer as the owner's exact words, "Yes, I approve", to its question asked in Polish, which in translation reads: "Do you approve the thresholds and the order of the tasks: yes, or do you have questions?" The same relay states that what was approved is the order and, for each task, the reference and the threshold, as in the table. The quoted question itself names only thresholds and order; this session did not see that conversation. The alternative offered was to ask questions. Nothing in this table changes after the first generality run.

| order | id | scored quantity | reference | max relative error | closest stock tutorial (OpenFOAM v2512) |
|---|---|---|---|---|---|
| 1 | `step-re100` | `recirculation_length_over_h` | 5.11 | 8 % | `incompressible/simpleFoam/pitzDaily` |
| 2 | `flat-plate-re1e5` | `skin_friction_coefficient_x0p5` | 0.00297001 (Blasius) | 5 % | `incompressible/simpleFoam/turbulentFlatPlate` |

Both tutorials are turbulent, unlike the tasks; `pitzDaily` also has a uniform inlet, a much shorter inlet channel and a contraction towards the outlet, and `turbulentFlatPlate` has Re_L = 5e6 and a plate that runs into the outlet (no wake). No task was replaced or dropped, and none is recorded as "not run" so far.

## 2026-12-01 milestone: both hand-written solutions pass (compared with reference data)

Hand-written, LLM-free solutions, run on the local laptop in `cfdagent:dev` built from commit 4e05494 (`run_calibration.py --allow-generality --gate`), passed the Scorer and the convergence gate: step x_r/h = 4.984 (error 2.5 %; 31,200 cells; 962 iterations) and plate C_f = 0.003004 (error 1.15 %; 16,800 cells; 464 iterations). On copies, 7,800 and 124,800 cells gave 4.985 and 4.983 for the step, and 4,200 and 67,200 cells gave 0.0030044 and 0.0030036 for the plate; a residual limit tighter by three orders of magnitude gave 4.984 and an unchanged C_f, and a larger plate domain gave 0.0030101 (+0.2 %). `cfd-reviewer` and, for the base runs, `code-reviewer` reproduced the results; no reference or threshold was changed after calibration, and a Scorer pass says nothing about the strength of a reference.

## 2026-12-01 observation: strength of the references (to be stated wherever results appear)

The step reference is weak to moderate: only one of its five published values was read in its own paper (a preprint, on a coarse grid), and four are second-hand through another preprint that does not define its Reynolds number or length unit, both derived by consistency checks; their inlet geometry is unverified. The primary literature was hard to obtain openly: the Erturk (2008) full text and Barton (1997) were not obtained (ResearchGate refused automated access; not found on arXiv). The task's Re = 100 is based on the step height and corresponds to 200 on the downstream height or on the inlet hydraulic diameter. The plate reference is analytic (Blasius); the percentages behind its threshold are partly `cfd-reviewer`'s own estimates and partly its judgement, and the classical works cited for the estimated effects were not read.

## 2026-12-01 obstacle: an unprovable independence claim, corrected

The session wrote in both task READMEs and in the D7 request to the coordinating session that the thresholds were set before any hand-written result existed; the two pieces of work ran in parallel, so this cannot be shown, and `cfd-reviewer` flagged it as blocking. What holds: the reviewer who set references and thresholds opened nothing under `handwritten/` before delivering them, and they have not changed since; the author of the hand-written solutions had collected the sources and seen published values first (for the plate, knew the analytic value), and before the first completed step run only mesh-script errors were fixed. Commit 4817bea corrected the READMEs, and a correction was sent to the coordinating session before the D7 approval was relayed back; this session does not know whether the owner read it before approving. Open until the first generality run: the owner's confirmation that the approval covers both references and stands with the correction known.

## 2026-12-01 obstacle: first grid study invalid, then redone

The mesh script runs with a cleaned environment, so the refinement environment variable never reached it and every run used the same mesh. The unchanged cell count showed this, and the study was redone on copies with the refinement set as a constant.

## 2026-12-01 observation: reviews and deferred minor findings

`cfd-reviewer` (Sonnet, xhigh) prepared the references and criteria; its first verdict was "changes" (missing output names), its re-review of commit 6430a0b was "changes" (the independence claim), and on 4817bea it returned "approve". `code-reviewer` (Sonnet, xhigh) returned "approve" with no blocking findings on 6430a0b, and again on the two commits after it (the READMEs' correction and this entry's first version, whose record of D6 and D7 was then made more exact on its findings). Deferred minors: `make_reference.py --check` does not fail on a loosened threshold (such a change shows only in git history); the scripts do not read the numbers in `task.md` (compared by hand); `benchmarks/generality/README.md` has some stale wording ("M2 (plan Task 7)"); and a comment in the step `make_reference.py` still says "unit of the printed value" although the unit is derived.

## 2026-12-01 milestone: generality set prepared and committed, not yet run by the pipeline

With the content of the first commit, `uv run pytest` gave 3237 passed and 159 skipped, and ruff check and format were clean; the second commit changed only data text and comments, after which the registry and lint tests gave 81 passed and 1 skipped. No generality task has been run by the pipeline; there was no Azure use and no cloud-model call (cost $0). The owner had lifted the Read deny on `benchmarks/generality/**` by hand in this worktree (relayed, translated from Polish: "lifted"); the owner still has to restore the two lines.
