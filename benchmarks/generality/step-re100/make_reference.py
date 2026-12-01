"""Derive and check the reference value of the step-re100 benchmark from published results.

There is no analytic solution. The reference is the midpoint of published numerical reattachment
lengths of the same flow, rounded to two decimals. This script holds the published numbers as
printed, converts them to step heights, checks that the Reynolds number of the sources is that of
the task, and checks ``benchmark.toml`` against the result. Sources, and which of them were read,
are listed in ``README.md``.

The physical parameters are constants in this file; keep them in sync with ``task.md``.

Usage (from anywhere, standard library only):

    python benchmarks/generality/step-re100/make_reference.py           # print the derivation
    python benchmarks/generality/step-re100/make_reference.py --check   # check only
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCHMARK_FILE = HERE / "benchmark.toml"

# --- From task.md (SI units) ------------------------------------------------------------------
INLET_HEIGHT = 0.01  # m, height of the inlet channel
STEP_HEIGHT = 0.01  # m
MEAN_VELOCITY = 0.01  # m/s, mean velocity of the parabolic inlet profile
KINEMATIC_VISCOSITY = 1.0e-6  # m^2/s
TASK_REYNOLDS = 100.0  # = MEAN_VELOCITY * STEP_HEIGHT / KINEMATIC_VISCOSITY
# ----------------------------------------------------------------------------------------------

# Reynolds number of the published values: U_mean * H / nu with H = downstream channel height.
SOURCE_REYNOLDS = 200.0

STEP_UNIT = "step height h"
CHANNEL_UNIT = "downstream height H"

# (source, value as printed, unit of the printed value, how it was obtained)
PUBLISHED = (
    ("Katsoudas et al. (2025), Table 1", 4.95, STEP_UNIT, "read"),
    ("Erturk (2008), via Wei et al. (2026), Table 5", 2.491, CHANNEL_UNIT, "second-hand"),
    ("Barton (1995), via Wei et al. (2026), Table 5", 2.565, CHANNEL_UNIT, "second-hand"),
    ("Chiu (2018), via Wei et al. (2026), Table 5", 2.608, CHANNEL_UNIT, "second-hand"),
    ("Barber and Fonty (2001), via Wei et al. (2026), Table 5", 2.635, CHANNEL_UNIT, "second-hand"),
)

QUANTITY = "recirculation_length_over_h"


def task_reynolds() -> float:
    return MEAN_VELOCITY * STEP_HEIGHT / KINEMATIC_VISCOSITY


def downstream_height() -> float:
    return INLET_HEIGHT + STEP_HEIGHT


def downstream_height_reynolds() -> float:
    """U_mean * H / nu; equal to the value on the hydraulic diameter 2 * INLET_HEIGHT here."""
    return MEAN_VELOCITY * downstream_height() / KINEMATIC_VISCOSITY


def lengths_in_step_heights() -> list[tuple[str, float, str]]:
    """(source, x_r / h, how obtained) for every published value."""
    factor = {STEP_UNIT: 1.0, CHANNEL_UNIT: downstream_height() / STEP_HEIGHT}
    return [(source, value * factor[unit], how) for source, value, unit, how in PUBLISHED]


def reference_value() -> float:
    values = [value for _, value, _ in lengths_in_step_heights()]
    return round(0.5 * (min(values) + max(values)), 2)


def check_benchmark_toml(path: Path = BENCHMARK_FILE) -> list[str]:
    """Problems found when comparing benchmark.toml with the derivation (empty = consistent)."""
    problems = []
    if abs(task_reynolds() - TASK_REYNOLDS) > 1e-9 * TASK_REYNOLDS:
        problems.append(f"Re from the parameters is {task_reynolds()}, expected {TASK_REYNOLDS}")
    if abs(downstream_height_reynolds() - SOURCE_REYNOLDS) > 1e-9 * SOURCE_REYNOLDS:
        problems.append(
            f"Re on the downstream height is {downstream_height_reynolds()}, "
            f"the published values are for {SOURCE_REYNOLDS}"
        )
    if abs(downstream_height() / INLET_HEIGHT - 2.0) > 1e-9:
        problems.append("the published values are for expansion ratio 2")

    with path.open("rb") as handle:
        criteria = tomllib.load(handle)["criteria"]
    if [c.get("quantity") for c in criteria] != [QUANTITY]:
        problems.append(f"expected exactly one criterion, for {QUANTITY}")
        return problems
    criterion = criteria[0]
    if criterion.get("kind") != "scalar" or criterion.get("metric") != "rel_error":
        problems.append(f"{QUANTITY}: expected a scalar criterion with metric rel_error")
    expected = reference_value()
    given = criterion.get("reference_value")
    if given is None or abs(given - expected) > 1e-9:
        problems.append(f"{QUANTITY}: reference_value {given} != midpoint {expected}")
        return problems
    threshold = criterion.get("threshold")
    for source, value, _ in lengths_in_step_heights():
        if threshold is None or abs(value - given) / abs(given) > threshold:
            problems.append(
                f"{QUANTITY}: threshold {threshold} rejects the published value of {source}"
            )
    return problems


def describe() -> str:
    lines = [
        f"Re (step height) = {task_reynolds():g}; "
        f"Re (downstream height) = {downstream_height_reynolds():g}"
    ]
    expected = reference_value()
    values = lengths_in_step_heights()
    for source, value, how in values:
        offset = 100 * (value / expected - 1)
        lines.append(f"  x_r/h = {value:.3f} ({offset:+.1f} %) {how}: {source}")
    mean = sum(value for _, value, _ in values) / len(values)
    lines.append(f"reference (midpoint) = {expected}; mean = {mean:.3f}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="only check; exit 1 if inconsistent")
    args = parser.parse_args(argv)

    problems = check_benchmark_toml()
    if not args.check:
        print(describe())
    for problem in problems:
        print(f"make_reference: {problem}", file=sys.stderr)
    if args.check and not problems:
        print("make_reference: benchmark.toml is consistent with the published values")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
