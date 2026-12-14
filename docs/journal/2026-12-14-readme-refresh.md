## 2026-12-14 milestone: README rewritten after project close

At the owner's request, after the project closed, the README was rewritten: it now opens with the hypothesis, its answer and a results table, shows five figures (PNG renders of the report figures in `docs/images/`, with a note on regenerating them), replaces the M1-M3 history with links and the stale Roadmap with the report's next steps, and pins release v0.3.0. `code-reviewer` first returned `changes` (dropped caveats: development tasks were tuned on, the owner's own tasks get physical checks only, pipeline scope overclaimed, definition of "passed"), then `approve` after the fixes. The project VM was checked read-only and is deallocated; no Azure cost.

## 2026-12-14 observation: reviewer flagged a possible leak of reference values

`code-reviewer` noted that the README text is likely included in the Python package metadata inside the image, where sandboxed scripts could read it, including the generality reference values. This has not been checked and matters only if runs ever resume.
