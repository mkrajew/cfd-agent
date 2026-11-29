# 2026-11-29 M3 Task 5: force function objects checked before the trial run

Task 5 of `docs/superpowers/plans/2026-11-26-m3-fixes-and-gpt-5-4-campaign.md`, "Check force function objects completely before the trial run" (carry-over 12).

## 2026-11-29 experiment: force function-object variants in OpenFOAM v2512

The first run, made in the Docker image before the check existed, had 300 runs (100 variant rows times `icoFoam`, `simpleFoam` and `pimpleFoam`, OpenFOAM ESI v2512, small 2D case), asserted on output files, not exit status: all 177 defect runs fell short in v2512 (stopped, no or zero output, or other axes or patches than written), all 123 valid runs were accepted, and no candidate rule of the plan was rejected. Beyond the plan text, `functionObjectLibs` at the top level or directly in `functions` did not load the forces library (the plan had counted it there), nor did the `libs` of a disabled earlier entry; in the `origin` form of `forceCoeffs` drag is along `e1` and lift along `e3`. v2512 also merges two blocks of one name, which the parser did not do; this would have caused false reports and was fixed.

## 2026-11-29 milestone: all force-entry problems are reported before the trial run

`check_case_consistency` now judges every `forces` and `forceCoeffs` entry of `system/controlDict` before the trial run and returns all problems at once, each with the skeleton of a complete entry (new module `tools/function_objects.py`; commits 5d54b09, cd4616d, 63d7a13); it accepts every form it does not understand, and `MONITOR_SKELETON` and the note `forces-and-coefficients.md` follow the test. On 63d7a13 the unit suite gave 3073 passed and 159 skipped, the whole integration suite in the image 625 passed and 1 skipped, and ruff, format and pre-commit were clean. In plan Step 5 both cylinder calibration fixtures passed `run_calibration.py --gate`, and `check_case_consistency` on each kept case reported no problem and skipped nothing. Azure and model cost: $0.

## 2026-11-29 obstacle: the parser swallowed the entry after an expansion

`code-reviewer` found after fix round 1 that a `${name}` without a semicolon made the parser take the next entry as its value, so other checks reported that entry as missing; for the braced form this was a regression from this task's own parser change, while the unbraced form predated it. Compared with the previous parser, the reviewer counted 139 swallowed entries in 79 shipped tutorial files, and 0 after fix round 2. The integration rows for the force check could not catch this bug, because that check is silent when it sees a `$` key; unit tests and a test in `test_solver_requirements.py` now guard it.

## 2026-11-29 observation: two review fix rounds, the allowed maximum

`code-reviewer` and `cfd-reviewer` (both Sonnet, effort xhigh) reviewed the task: `cfd-reviewer` returned `approve` with minor findings in all three rounds, while `code-reviewer` returned `changes` in round 1 (two valid forms rejected: a `$name` without a semicolon and the old keyword `coordinateRotation`), `changes` again after fix round 1 (the parser bug above) and finally `approve`. A usage limit interrupted its second review, which was resumed. `code-reviewer` also reported that in round 1 it ran the whole unit suite before checking which tests open files under `benchmarks/`, and that it saw no content from there.

## 2026-11-29 obstacle: gaps left open after Task 5 are unresolved

With `liftDir` and `dragDir` not perpendicular, v2512 turns `dragDir` without a warning; no rule was added because this case is not among the plan's candidates. These minor items are also deferred to the pull-request description: the `case_setup.md` prompt still lists `pitchAxis` and says `forceCoeffs` fails without `CofR`; the problem list shown to the model is cut at 4096 bytes and force problems come last; and a braced `${name}` inside `divSchemes` still causes a false report in `case_requirements.py` (a defect older than this task).
