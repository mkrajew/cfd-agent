"""Hand-written post-processing of the steady backward-facing step flow.

Usage: ``post.py [<case_dir> <out.json>]``; without arguments ``case`` and ``quantities.json`` in
the working directory.

``recirculation_length_over_h``: distance from the step face (x = 0) to the point where the
primary recirculation zone behind the step reattaches on the downstream floor, divided by the step
height h. The point is where the wall shear stress on that floor changes sign. The velocity
gradient at the wall is built from the first two cell rows above the floor (a parabola through the
wall value zero), du/dy = (9 u1 - u2) / (3 dy). Next to the step corner a small counter-rotating
corner eddy has the opposite sign, so the primary reattachment is the first change from negative
to positive AFTER the most negative gradient. The script stops with an error if there is no such
point.
"""

import sys
from pathlib import Path

import numpy as np

from cfdagent.tools.foam_results import load_case
from cfdagent.tools.post import write_quantities

STEP_HEIGHT = 0.01  # [m]
DEFAULT_PATHS = (Path("case"), Path("quantities.json"))


def wall_gradient(case_dir: Path) -> tuple[np.ndarray, np.ndarray]:
    """``(x, du/dy)`` on the floor behind the step, sorted by x."""
    case = load_case(case_dir)
    centres = case.cell_centres
    ux = case.read_field("U")[:, 0]
    behind = (centres[:, 0] > 0.0) & (centres[:, 1] < 0.0)
    rows = np.unique(np.round(centres[behind, 1], 9))
    y1, y2 = rows[0], rows[1]
    floor = case.bounds[0][1]
    dy = 2.0 * (y1 - floor)
    if abs((y2 - y1) - dy) > 1e-3 * dy:
        raise RuntimeError("the first two cell rows above the floor are not equally high")
    columns = []
    for y in (y1, y2):
        row = behind & (np.abs(centres[:, 1] - y) < 0.25 * dy)
        order = np.argsort(centres[row, 0])
        columns.append((centres[row, 0][order], ux[row][order]))
    (x1, u1), (x2, u2) = columns
    if len(x1) != len(x2) or not np.allclose(x1, x2):
        raise RuntimeError("the two cell rows do not line up")
    return x1, (9.0 * u1 - u2) / (3.0 * dy)


def reattachment_over_h(x: np.ndarray, gradient: np.ndarray) -> float:
    deepest = int(np.argmin(gradient))
    if gradient[deepest] >= 0.0:
        raise RuntimeError("no reversed flow on the floor behind the step")
    after = np.nonzero(gradient[deepest:] >= 0.0)[0]
    if len(after) == 0:
        raise RuntimeError("the flow has not reattached before the outlet")
    j = deepest + int(after[0])
    x0 = x[j - 1] + (x[j] - x[j - 1]) * (0.0 - gradient[j - 1]) / (gradient[j] - gradient[j - 1])
    return float(x0 / STEP_HEIGHT)


def main(argv: list[str]) -> int:
    if len(argv) not in (1, 3):
        print("usage: post.py [<case_dir> <quantities.json>]", file=sys.stderr)
        return 2
    case_dir, out_path = (Path(argv[1]), Path(argv[2])) if len(argv) == 3 else DEFAULT_PATHS
    value = reattachment_over_h(*wall_gradient(case_dir))
    print(f"primary reattachment at x_r / h = {value:.4f}")
    write_quantities(out_path, {"recirculation_length_over_h": value})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
