# 2026-12-13 Project close

**This entry names the reports, which hold reference data of the generality tasks. A session that changes pipeline code does not read `docs/report/` (CLAUDE.md rule 7, ADR-0010 point 6).**

## 2026-12-13 milestone: the owner closes the project

The owner said in chat on 2026-12-13 (given in Polish, translated here): "save both reports to the repo, close the machine, we are closing, we are finishing the project". All milestones M0 to M5 were already closed.

## 2026-12-13 decision: the Polish report is kept in the repository

The accepted Polish report (12 pages, about the system, its configuration, its failures and the Claude Code arm) is stored in `docs/report/pl/` with its source, its 12 figures and `build.sh`. This is the one exception to the English-only rule. It replaces the statement in `2026-12-12-m5-report.md` that the Polish report is not part of the repository. The scripts that drew its figures are not stored, because they read local result folders. The English report is unchanged, by the owner's decision.
