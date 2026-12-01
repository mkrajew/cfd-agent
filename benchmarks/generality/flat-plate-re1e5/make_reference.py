"""Compute and check the reference of the flat-plate-re1e5 benchmark from the Blasius solution.

Laminar boundary layer without pressure gradient, similarity variable eta = y * sqrt(U / (nu x)):

    f''' + f f'' / 2 = 0,   f(0) = f'(0) = 0,   f'(inf) = 1
    u / U = f'(eta),        C_f = tau_w / (rho U**2 / 2) = 2 f''(0) / sqrt(Re_x)

f''(0) is computed here with Toepfer's scaling: if g solves the same equation with g(0) = g'(0) = 0
and g''(0) = 1, and k is the value g' tends to, then f''(0) = k**-1.5. One integration (classical
fourth-order Runge-Kutta) is enough; no shooting iteration is needed.

The physical parameters are constants in this file; keep them in sync with ``task.md``.

Usage (from anywhere, standard library only):

    python benchmarks/generality/flat-plate-re1e5/make_reference.py           # print the numbers
    python benchmarks/generality/flat-plate-re1e5/make_reference.py --check   # check only
"""

from __future__ import annotations

import argparse
import math
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCHMARK_FILE = HERE / "benchmark.toml"

# --- From task.md (SI units) ------------------------------------------------------------------
PLATE_LENGTH = 1.0  # m, leading edge at x = 0
STATION = 0.5  # m, x of the requested skin-friction coefficient
FREE_STREAM_VELOCITY = 1.5  # m/s
KINEMATIC_VISCOSITY = 1.5e-5  # m^2/s
PLATE_REYNOLDS = 1.0e5  # = FREE_STREAM_VELOCITY * PLATE_LENGTH / KINEMATIC_VISCOSITY
# The density is not needed: it cancels in C_f.
# ----------------------------------------------------------------------------------------------

# Integration in the scaled variable of g. g' is constant to round-off well before the end.
STEP = 1.0e-3
END = 12.0

# Self-check of the solver only (six-decimal table value); the reference uses the computed one.
TABULATED_WALL_CURVATURE = 0.332057

QUANTITY = "skin_friction_coefficient_x0p5"


def _rhs(state: tuple[float, float, float]) -> tuple[float, float, float]:
    f, slope, curvature = state
    return slope, curvature, -0.5 * f * curvature


def _rk4_step(state: tuple[float, float, float], h: float) -> tuple[float, float, float]:
    def shifted(derivative, factor):
        return tuple(s + factor * d for s, d in zip(state, derivative, strict=True))

    k1 = _rhs(state)
    k2 = _rhs(shifted(k1, 0.5 * h))
    k3 = _rhs(shifted(k2, 0.5 * h))
    k4 = _rhs(shifted(k3, h))
    return tuple(
        s + h * (a + 2.0 * b + 2.0 * c + d) / 6.0
        for s, a, b, c, d in zip(state, k1, k2, k3, k4, strict=True)
    )


def wall_curvature(step: float = STEP, end: float = END) -> float:
    """f''(0) of the Blasius equation."""
    state = (0.0, 0.0, 1.0)
    for _ in range(round(end / step)):
        state = _rk4_step(state, step)
    return state[1] ** -1.5


def plate_reynolds() -> float:
    return FREE_STREAM_VELOCITY * PLATE_LENGTH / KINEMATIC_VISCOSITY


def station_reynolds() -> float:
    return FREE_STREAM_VELOCITY * STATION / KINEMATIC_VISCOSITY


def skin_friction_coefficient() -> float:
    return 2.0 * wall_curvature() / math.sqrt(station_reynolds())


def check_benchmark_toml(path: Path = BENCHMARK_FILE) -> list[str]:
    """Problems found when comparing benchmark.toml with the solution (empty = consistent)."""
    problems = []
    if abs(plate_reynolds() - PLATE_REYNOLDS) > 1e-9 * PLATE_REYNOLDS:
        problems.append(f"Re from the parameters is {plate_reynolds()}, expected {PLATE_REYNOLDS}")
    solved = wall_curvature()
    if abs(solved - wall_curvature(0.5 * STEP, 1.25 * END)) > 1e-10:
        problems.append("the Blasius solution depends on the step or the length of integration")
    if abs(solved - TABULATED_WALL_CURVATURE) > 5e-7:
        problems.append(f"f''(0) = {solved} does not match {TABULATED_WALL_CURVATURE}")

    with path.open("rb") as handle:
        criteria = tomllib.load(handle)["criteria"]
    if [c.get("quantity") for c in criteria] != [QUANTITY]:
        problems.append(f"expected exactly one criterion, for {QUANTITY}")
        return problems
    criterion = criteria[0]
    if criterion.get("kind") != "scalar" or criterion.get("metric") != "rel_error":
        problems.append(f"{QUANTITY}: expected a scalar criterion with metric rel_error")
    expected = skin_friction_coefficient()
    given = criterion.get("reference_value")
    if given is None or abs(given - expected) > 1e-5 * expected:
        problems.append(f"{QUANTITY}: reference_value {given} != Blasius {expected:.8f}")
    return problems


def describe() -> str:
    curvature = wall_curvature()
    scale = math.sqrt(KINEMATIC_VISCOSITY * STATION / FREE_STREAM_VELOCITY)
    return "\n".join(
        [
            f"f''(0) = {curvature:.10f}",
            f"Re_L = {plate_reynolds():g}; Re_x at x = {STATION} m: {station_reynolds():g}",
            f"C_f = {skin_friction_coefficient():.8f}",
            f"sqrt(nu x / U) at the station = {1000.0 * scale:.3f} mm",
        ]
    )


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
        print("make_reference: benchmark.toml is consistent with the Blasius solution")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
