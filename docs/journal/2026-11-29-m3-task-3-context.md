# 2026-11-29 M3 Task 3: context growth

Task 3 of `docs/superpowers/plans/2026-11-26-m3-fixes-and-gpt-5-4-campaign.md` (carry-over 8): measure, trim in batches, then act on the measurement.

## 2026-11-29 experiment: where the tokens of the gpt-5.4 run went

`scripts/transcript_profile.py` (new) was run on `llm_transcript.jsonl` (496,274 bytes) of run 20261125-111308; Azure use was one blob listing and that one download, read only, into a scratch directory outside the repository, with no VM and no model call, under $0.01. Character counts are lower bounds, and cached tokens are not recorded because the transcript predates the cached-token work (Task 2).

| Stage | Calls | Input tokens | Output tokens (of which reasoning) | Largest history (characters) |
|---|---|---|---|---|
| planner | 7 | 28,014 | 12,405 (8,689) | 16,368 |
| geometry | 6 | 41,886 | 6,014 (3,189) | 35,910 |
| mesh | 9 | 88,310 | 19,668 (15,906) | 43,641 |
| case_setup | 29 | 656,340 | 35,523 (29,289) | 105,269 |
| solver_runner | 4 | 22,827 | 777 (569) | 23,723 |
| analyst | 19 | 841,282 | 46,061 (41,325) | 174,797 |
| total | 74 | 1,678,659 | 120,448 (98,967) | |

Only two texts were clipped, the Case Setup and Analyst system prompts (1,591 and 1,581 characters not stored); with these added back the largest histories are 176,378 (Analyst) and 106,860 (Case Setup) characters. This run therefore never passed 200,000 characters, which answers for it the open question in point 3 of the plan section "What preparing this plan showed": neither the old nor the new trimming ran, and batch trimming would not have changed its cost.

## 2026-11-29 observation: the gpt-5.4 Analyst mostly listed, read and searched before writing its script

In the run of the 2026-11-25 comparison entry, the Analyst made 64 tool calls before its first `write_file` of `post.py`, which came only in its 19th and last call: `read_file` 34 (9 of them on the solver log), `list_dir` 16, `search_knowledge` 7, `calculator` 5 and `run_utility` 2. Listing, reading and searching were 57 of the 64 (89 %), and `read_file` results were 137,943 characters of the text added to that conversation. One Analyst reply, and also one Case Setup reply, used all 8,192 output tokens on reasoning and was discarded; the Analyst never called `check_stage`, and the run ended on its cost cap.

## 2026-11-29 decision: add a case inventory to the Analyst's opening message

The plan's rule (add an inventory if more than half of those tool calls only list, read or search) was met at 89 %. `analyst.case_inventory` and `RunDir.read_head` put into the opening message the time directories of the solved case, the field files of the last one and the function-object files with their header lines but no data rows, and `prompts/analyst.md` now asks for an early first `post.py`. Whether this reduces the number of Analyst turns is not measured, because no live model run was made.

## 2026-11-29 milestone: batch trimming and the case inventory are implemented and reviewed

Commits 7e936ec, 0bd96ee and 7b17ef3 hold the profile script, batch trimming and the inventory: the trimming trigger stays at 200,000 characters, but one batch now removes old tool results down to 120,000 characters (`CONTEXT_LOW_WATER_CHARS`). Its saving is not measured; its purpose is to protect the cached prompt prefix in conversations longer than the measured ones. After one fix round `code-reviewer` and `cfd-reviewer` (Sonnet, effort xhigh) both returned `approve`; `uv run pytest` gave 2871 passed and 159 skipped, `ruff check`, `ruff format --check` and the pre-commit hooks passed, and the tests that need file symlinks or FIFOs, skipped on the Windows laptop, are expected to run on Linux CI, which had not run when this entry was written.

## 2026-11-29 obstacle: the first review found a test that passed only because it was skipped, and a misleading prompt sentence

Both reviewers first returned `changes`. `code-reviewer` (critical) found that a new link test asserted that "obj" was not in the output, although the word "object" contains it; it passed locally only because it was skipped on Windows (no symlink right) and would have failed on Linux CI, so it now compares the exact lines and uses junctions for directory links on Windows, where it now runs. `cfd-reviewer` (important) found that the new prompt text said the inventory showed what each function object wrote at its latest time, but for time histories (forces, probes and the like) the directory is named after the start time of the run, so the Analyst could have read "latest 0" as output of the initial state; the text was fixed and now also says to finish the early `post.py` before `check_stage`, because a pass ends the stage.

## 2026-11-29 obstacle: deferred review minors and an older Analyst limitation remain unresolved

Deferred in the profile script: it loses the path of a `write_file` with clipped arguments (no Analyst row of this measurement was affected, so the 57 of 64 stands), a non-ASCII tool name written by a model could crash its printing on a cp1250 console, and after a free restart it counts the history too high and prints its "no" for passing 200,000 without a qualifier. Also deferred: some inventory guards have no test that fails without them (name sanitising, split-character strip, BOM strip, space for the cap note), a directory that cannot be listed is shown as having no output, and after a batch trim the repeated-call note can tell a model to use a result it no longer has. `cfd-reviewer` also noted an older limitation to watch in the campaign: `post.py` runs only through `check_stage` and a pass ends the stage, so `analysis.md` is usually finished before its author has seen the numbers the script computes, and such claims should be checked against the files.
