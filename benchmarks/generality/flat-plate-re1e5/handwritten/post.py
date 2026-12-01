"""Hand-written post-processing of the laminar flat-plate boundary layer.

Usage: ``post.py [<case_dir> <out.json>]``; without arguments ``case`` and ``quantities.json`` in
the working directory.

``skin_friction_coefficient_x0p5``: C_f = tau_w / (0.5 rho U^2) on the plate at x = 0.5 m. The
solver and the ``wallShearStress`` function object are kinematic (stress divided by rho), so the
density cancels: C_f = |tau_x / rho| / (0.5 U^2). The face values on the plate are interpolated
linearly to x = 0.5 m. As a check, the same number is built from the velocities of the first two
cell rows above the plate (a parabola through the wall value zero); the script stops with an error
if the two differ by more than 2 %.
"""

import sys
from pathlib import Path

import numpy as np

from cfdagent.tools.foam_results import load_case
from cfdagent.tools.post import write_quantities

FREE_STREAM = 1.5  # [m/s]
NU = 1.5e-5  # [m^2/s]
STATION = 0.5  # [m] from the leading edge at x = 0
DEFAULT_PATHS = (Path("case"), Path("quantities.json"))


def from_wall_shear(case) -> float:
    x = case.patches["plate"].face_centres[:, 0]
    tau = case.read_patch_field("wallShearStress", "plate")[:, 0]
    order = np.argsort(x)
    x, tau = x[order], tau[order]
    if not x[0] < STATION < x[-1]:
        raise RuntimeError("the station lies outside the plate patch")
    return float(abs(np.interp(STATION, x, tau)) / (0.5 * FREE_STREAM**2))


def from_cell_velocities(case) -> float:
    centres = case.cell_centres
    ux = case.read_field("U")[:, 0]
    rows = np.unique(np.round(centres[:, 1], 9))
    values = []
    for y in rows[:2]:
        row = np.abs(centres[:, 1] - y) < 1e-8
        order = np.argsort(centres[row, 0])
        values.append(float(np.interp(STATION, centres[row, 0][order], ux[row][order])))
    y1, y2 = (float(y) - float(case.bounds[0][1]) for y in rows[:2])
    u1, u2 = values
    gradient = (u1 * y2**2 - u2 * y1**2) / (y1 * y2 * (y2 - y1))
    return NU * gradient / (0.5 * FREE_STREAM**2)


def main(argv: list[str]) -> int:
    if len(argv) not in (1, 3):
        print("usage: post.py [<case_dir> <quantities.json>]", file=sys.stderr)
        return 2
    case_dir, out_path = (Path(argv[1]), Path(argv[2])) if len(argv) == 3 else DEFAULT_PATHS
    case = load_case(case_dir)
    value, check = from_wall_shear(case), from_cell_velocities(case)
    print(f"C_f at x = {STATION} m: {value:.6g} (from the cell velocities: {check:.6g})")
    if abs(value - check) > 0.02 * abs(value):
        raise RuntimeError("the two evaluations of the wall shear differ by more than 2 %")
    write_quantities(out_path, {"skin_friction_coefficient_x0p5": value})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
