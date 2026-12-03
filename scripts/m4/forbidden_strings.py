"""The strings that no file of the M4 blind folder or laptop runner may contain.

The M4 plan (``docs/superpowers/plans/2026-12-02-m4-claude-code-blind-arm.md``, B6) lists them:
each one would point a blind session at reference data, calibration solutions, earlier results or
the project's published image. The pre-flight check and the unit tests of the compute steps share
this list. This module itself holds them, so it is never copied to the blind folder or the runner.
"""

FORBIDDEN_STRINGS: tuple[str, ...] = (
    "benchmarks/",
    "handwritten",
    "benchmark.toml",
    "make_reference",
    "docs/journal",
    "release-notes",
    "carryover",
    "--container-name runs",
    "dist-info",
    "cfdagent-src",
    "ghcr.io",
)
