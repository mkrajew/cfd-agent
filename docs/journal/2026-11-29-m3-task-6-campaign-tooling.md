# 2026-11-29 M3 Task 6: campaign tooling

Task 6 of `docs/superpowers/plans/2026-11-26-m3-fixes-and-gpt-5-4-campaign.md`, "Campaign tooling (replaces `cfdagent bench`; carry-over 18)".

## 2026-11-29 milestone: campaign script, results table and wall-clock option

Commit 2e9dd64 adds `--wall-clock-min` (1 to 360, passed on by `--detach`), `source_commit`, `max_cost_usd` and `wall_clock_s` in the run record, `scripts/run_campaign.py`, `scripts/campaign_table.py`, `run_calibration.py --allow-generality`, and the two campaign commands and new flags in the key commands of `CLAUDE.md`. At that commit the unit suite gave 3235 passed and 159 skipped, and ruff check, ruff format check and the pre-commit hooks passed. Integration and calibration tests were not run (the task is not marked `[integration]`), and there was no real campaign, model call, VM or Azure use, so nothing here has been tried against a real model, VM or solver; cost $0.

## 2026-11-29 decision: choices beyond the plan text are stricter checks or presentation

The campaign script also refuses a `repeat_of` run that the log does not hold (it points at a wrong log file) or whose benchmark the plan does not list, and exits with 2 on a log with any unusable line, because skipping one could repeat a benchmark or undercount spend. It checks every listed benchmark before the first run and re-reads the log and re-checks the repeat guard before each run, but nothing locks the log against two campaign processes running at once. The table also refuses a note for an unknown run id, two records of one run, and a record whose benchmark differs from the log's; it counts a pass started by a fix loop even if that pass recorded no stage, shows 12 characters of the commit, and marks the cost of a row without a readable record "(from the log)".

## 2026-11-29 observation: tests came first and the review approved in round 1

Before the implementation the CLI and record tests failed (12 failures), the two new script test files failed at collection because the scripts did not exist, and the 3 new calibration tests failed. One test of invalid `--wall-clock-min` values already passed, because an unknown option also exits with 2, and one table expectation written by the session was wrong (it expected escaped underscores, but the table escapes the same characters as `summary.md`) and was corrected after the implementation. `code-reviewer` (Sonnet, effort xhigh, given the diff and the plan task) returned `approve` in round 1 with no critical or important finding and no fix round, and reported that the tests caught 46 of 48 deliberate code breaks; `cfd-reviewer` was not run (no prompt, knowledge-note or `src/` tool-code change).

## 2026-11-29 obstacle: minor review findings are deferred and unresolved

None of the findings below is fixed, and `scripts/` and `src/` freeze at Task 7, so any fix has to be made before the `v0.3.0` tag; findings 2 and 4 are for the Task 7 runbook.

1. The table test does not cover the rule that `repeat_of` must name an invalid row, because its valid-row case is also another benchmark; in a direct probe the code did refuse such a row.
2. From reading the code, not from a run: a model-service outage during the Critic leaves the run `completed` with no `failure_reason`, so the campaign does not stop and the reason is only in `run.log`. Until this is fixed, `run.log` has to be checked for every completed run whose Critic verdict is "-".
3. A mistyped `--log` path starts an empty campaign, which resets the repeat guard and the counted spend.
4. Ctrl-C in a foreground campaign kills the child run shortly afterwards; the planned `nohup` launch is not exposed to a terminal Ctrl-C.
5. A failed log write raises and exits with 1, an undocumented status of the campaign script, without starting an unlogged run.
6. The campaign only requires `CFDAGENT_COMMIT` to be non-blank, while the run record keeps it only if it is 40 hexadecimal characters.
7. No test covers an `end` line without `exit_code`.
8. In the table, rounding to 4 significant digits can print `0.05/0.05 FAIL`, the error for an invalid record does not name its file, and a `running` record shows the partial cost while the campaign counts the cap.
9. Older than this diff: `read_record` refuses a record above 1,000,000 bytes although a larger one can be written (reviewer's probe with an artificially large record).
