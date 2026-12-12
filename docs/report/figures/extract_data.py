"""Derive the small data files behind the report figures from the raw results.

Usage (from the repository root, project environment, so that cfdagent can be imported)::

    uv run --with matplotlib --with numpy --with scipy python docs/report/figures/extract_data.py \
        --runs <folder with the M2 and M3 run folders> --m4 <folder with the M4 task folders>

``--runs`` holds one folder per run (``run_record.json`` and ``results/quantities.json``);
``--m4`` holds ``<task>/attempt-<n>/result/work/{quantities.json,case}`` of the blind arm.
Output goes to ``docs/report/data/`` (CSV and JSON, small). No raw field and no absolute path is
written. ``make_figures.py`` reads only those files.

The run records give the outcome, the Scorer errors, the tracked cost and the time per stage.
The record has no cost or token count per stage, so the stage figure uses wall time (seconds
summed over all attempts of a stage). Numbers of the hand-written calibration and of the declared
M4 attempts are copied from the journal tables (Scorer output); they are marked as such below.
"""

from __future__ import annotations

import argparse
import csv
import json
import warnings
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parents[1] / "data"

# Declared attempts of the blind arm (journal 2026-12-12-m4-scoring.md).
M4_DECLARED = {
    "cavity-re100": 2,
    "cavity-re1000": 2,
    "pipe-re500": 1,
    "cylinder-re20": 2,
    "cylinder-re100": 2,
    "step-re100": 2,
    "flat-plate-re1e5": 2,
}

# M2: 15-run acceptance series; M3: seven runs. The scripted replay 20261130-071957 is left out.
M3_RUNS = (
    "20261130-081339",
    "20261130-084611",
    "20261130-091106",
    "20261130-131725",
    "20261130-134136",
    "20261202-125803",
    "20261202-134143",
)
M2_PREFIX = "20261125-"

STAGE_LABEL = {
    "planner": "Planner",
    "geometry": "Geometry",
    "mesh": "Mesh",
    "case_setup": "Case Setup",
    "solver_runner": "Solver Runner",
    "analyst": "Analyst",
    "critic": "Critic",
}

# Scorer error and threshold (journal tables). Strouhal is range-checked and left out.
# calibration: 2026-11-30-m3-task-7-freeze.md and 2026-12-01-m3-task-9-generality-set.md
# m4: 2026-12-12-m4-scoring.md
CALIBRATION = [
    ("cavity-re100", "u_vertical_centreline", 0.00488, 0.05),
    ("cavity-re100", "v_horizontal_centreline", 0.00874, 0.05),
    ("cavity-re1000", "u_vertical_centreline", 0.00544, 0.05),
    ("cavity-re1000", "v_horizontal_centreline", 0.0105, 0.05),
    ("pipe-re500", "u_profile_fully_developed", 0.00357, 0.03),
    ("pipe-re500", "pressure_drop_fully_developed", 0.00460, 0.05),
    ("cylinder-re20", "cd", 0.00551, 0.04),
    ("cylinder-re20", "recirculation_length_over_d", 0.00965, 0.1),
    ("cylinder-re100", "cd_mean", 0.00426, 0.05),
    ("step-re100", "recirculation_length_over_h", 0.025, 0.08),
    ("flat-plate-re1e5", "skin_friction_coefficient_x0p5", 0.0115, 0.05),
]
M4_ERRORS = [
    ("cavity-re100", "u_vertical_centreline", 0.0049, 0.05),
    ("cavity-re100", "v_horizontal_centreline", 0.0093, 0.05),
    ("cavity-re1000", "u_vertical_centreline", 0.0067, 0.05),
    ("cavity-re1000", "v_horizontal_centreline", 0.0177, 0.05),
    ("pipe-re500", "u_profile_fully_developed", 0.0015, 0.03),
    ("pipe-re500", "pressure_drop_fully_developed", 0.0042, 0.05),
    ("cylinder-re20", "cd", 0.0106, 0.04),
    ("cylinder-re20", "recirculation_length_over_d", 0.0267, 0.1),
    ("cylinder-re100", "cd_mean", 0.0135, 0.05),
    ("step-re100", "recirculation_length_over_h", 0.0239, 0.08),
    ("flat-plate-re1e5", "skin_friction_coefficient_x0p5", 0.0135, 0.05),
]

# M1: five runs of the first benchmark (journal, hand count: 2 passed, 1 ended at Mesh, 2 at
# Case Setup). No run records of M1 are used here.
M1_OUTCOMES = ["Scorer: pass", "Scorer: pass", "Mesh", "Case Setup", "Case Setup"]


def short_id(run_dir: Path) -> str:
    return "-".join(run_dir.name.split("-")[:2])


def outcome_of(rec: dict) -> str:
    if rec["status"] == "completed":
        comp = rec.get("comparison")
        if comp is None:
            raise ValueError(f"completed run without a Scorer result: {rec['run_id']}")
        return "Scorer: pass" if comp["passed"] else "Scorer: fail"
    return STAGE_LABEL[rec["failed_stage"]]


def outcome_class(outcome: str) -> str:
    if outcome == "Scorer: pass":
        return "pass"
    if outcome == "Scorer: fail":
        return "completed_scorer_fail"
    return "failed_earlier"


def load_runs(runs_dir: Path) -> list[tuple[str, Path, dict]]:
    found = []
    for run_dir in sorted(p for p in runs_dir.iterdir() if (p / "run_record.json").exists()):
        rec = json.loads((run_dir / "run_record.json").read_text(encoding="utf-8"))
        if run_dir.name.startswith(M2_PREFIX):
            found.append(("M2", run_dir, rec))
        elif short_id(run_dir) in M3_RUNS:
            found.append(("M3", run_dir, rec))
    n2 = sum(1 for s, _, _ in found if s == "M2")
    n3 = sum(1 for s, _, _ in found if s == "M3")
    if (n2, n3) != (15, 7):
        raise ValueError(f"expected 15 M2 and 7 M3 runs, found {n2} and {n3}")
    return found


def write_csv(name: str, header: list[str], rows: list[list]) -> None:
    with (OUT / name).open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def write_json(name: str, obj: object) -> None:
    (OUT / name).write_text(json.dumps(obj, separators=(",", ":")) + "\n", encoding="utf-8")


def run_tables(runs: list[tuple[str, Path, dict]]) -> None:
    outcomes, costs, errors, stage_rows = [], [], [], []
    for series, run_dir, rec in runs:
        task = rec["benchmark_id"]
        out = outcome_of(rec)
        rid = short_id(run_dir)
        outcomes.append([series, task, rid, out])
        costs.append([series, task, rid, f"{rec['cost_usd']:.4f}", outcome_class(out)])
        if rec.get("comparison"):
            for c in rec["comparison"]["criteria"]:
                errors.append(
                    [series, task, c["quantity"], f"{c['error']:.6g}", c["threshold"], rid]
                )
        if series == "M3":
            secs: dict[str, float] = {}
            for stage in rec["stages"]:
                secs[stage["name"]] = secs.get(stage["name"], 0.0) + sum(
                    a["seconds"] for a in stage["attempts"]
                )
            for name, s in secs.items():
                stage_rows.append([rid, task, STAGE_LABEL[name], f"{s:.1f}"])
    for i, out in enumerate(M1_OUTCOMES):
        outcomes.append(["M1", "cavity-re100", f"M1-{i + 1}", out])
    for task, qty, err, thr in M4_ERRORS:
        outcomes.append(["M4", task, f"M4-{task}", "Scorer: pass"])
        errors.append(["M4", task, qty, err, thr, "declared"])
    for task, qty, err, thr in CALIBRATION:
        errors.append(["calibration", task, qty, err, thr, "hand-written"])
    # one M4 outcome row per task, not per quantity
    seen, dedup = set(), []
    for row in outcomes:
        key = (row[0], row[1], row[2])
        if key not in seen:
            seen.add(key)
            dedup.append(row)
    write_csv("outcomes.csv", ["series", "task", "run", "outcome"], dedup)
    write_csv("cost.csv", ["series", "task", "run", "cost_usd", "outcome_class"], costs)
    write_csv("errors.csv", ["series", "task", "quantity", "error", "threshold", "source"], errors)
    write_csv("stage_seconds_m3.csv", ["run", "task", "stage", "seconds"], stage_rows)


def m4_work(m4: Path, task: str) -> Path:
    return m4 / task / f"attempt-{M4_DECLARED[task]}" / "result" / "work"


def profile_entry(path: Path) -> dict:
    q = json.loads(path.read_text(encoding="utf-8"))
    return {
        name: {
            "x": [round(x, 5) for x in q[name]["x"]],
            "value": [round(v, 5) for v in q[name]["value"]],
        }
        for name in ("u_vertical_centreline", "v_horizontal_centreline")
    }


def cavity_profiles(runs: list[tuple[str, Path, dict]], m4: Path) -> None:
    m3_runs = {"cavity-re100": "20261130-081339", "cavity-re1000": "20261130-084611"}
    data: dict[str, dict] = {}
    for case, rid in m3_runs.items():
        run_dir = next(d for s, d, _ in runs if short_id(d) == rid)
        data[case] = {
            "M3": profile_entry(run_dir / "results" / "quantities.json"),
            "M4": profile_entry(m4_work(m4, case) / "quantities.json"),
        }
    write_json("cavity_profiles.json", data)


def pipe_and_plate(m4: Path) -> None:
    q = json.loads((m4_work(m4, "pipe-re500") / "quantities.json").read_text(encoding="utf-8"))
    prof = q["u_profile_fully_developed"]
    rows = [[f"{r:.6g}", f"{u:.6g}"] for r, u in zip(prof["x"], prof["value"], strict=True)]
    write_csv("pipe_profile.csv", ["r_over_R", "u_over_Umean"], rows)

    u_inf, nu = 1.5, 1.5e-5
    lines = m4_work(m4, "flat-plate-re1e5") / "case" / "postProcessing" / "lines"
    last = max(lines.iterdir(), key=lambda p: float(p.name))
    rows = []
    for tag in ("0p25", "0p5", "0p75"):
        x = float(tag.replace("p", "."))
        data = np.loadtxt(last / f"x{tag}_p_U.xy")  # columns: y, p, Ux, Uy, Uz
        eta = data[:, 0] * np.sqrt(u_inf / (nu * x))
        keep = np.flatnonzero(eta <= 9.0)
        keep = keep[:: max(1, len(keep) // 150)]
        for i in keep:
            rows.append([x, f"{eta[i]:.5g}", f"{data[i, 2] / u_inf:.5g}"])
    write_csv("plate_profiles.csv", ["x_m", "eta", "u_over_U"], rows)


def cylinder(m4: Path) -> None:
    from matplotlib.tri import LinearTriInterpolator, Triangulation

    from cfdagent.tools.foam_results import load_case, read_function_object

    work = m4_work(m4, "cylinder-re100")
    case_dir = work / "case"
    d_cyl, u_inf = 0.1, 1.0
    case = load_case(case_dir)
    t_last = case.latest_time
    cc = case.cell_centres
    u = case.read_field("U")
    # window in units of D, cylinder centre at the origin
    x_lo, x_hi, y_half, h_fine, block = -1.0, 10.025, 2.5, 0.025, 3
    sel = (
        (cc[:, 0] > (x_lo - 0.5) * d_cyl)
        & (cc[:, 0] < (x_hi + 0.5) * d_cyl)
        & (np.abs(cc[:, 1]) < (y_half + 0.5) * d_cyl)
    )
    x, y = cc[sel, 0] / d_cyl, cc[sel, 1] / d_cyl
    tri = Triangulation(x, y)
    centroid_r = np.hypot(x[tri.triangles].mean(axis=1), y[tri.triangles].mean(axis=1))
    tri.set_mask(centroid_r < 0.5 * 1.02)
    gx = x_lo + h_fine * np.arange(int(round((x_hi - x_lo) / h_fine)) + 1)
    gy = -y_half + h_fine * np.arange(int(round(2 * y_half / h_fine)) + 1)
    xx, yy = np.meshgrid(gx, gy)
    ux = LinearTriInterpolator(tri, u[sel, 0])(xx, yy).filled(np.nan)
    uy = LinearTriInterpolator(tri, u[sel, 1])(xx, yy).filled(np.nan)
    dvdx = np.gradient(uy, h_fine, axis=1)
    dudy = np.gradient(ux, h_fine, axis=0)
    omega = (dvdx - dudy) / u_inf  # coordinates are in units of D, so this is omega D / U
    omega[np.hypot(xx, yy) < 0.5 * 1.02] = np.nan
    ny, nx = omega.shape
    ny2, nx2 = ny // block * block, nx // block * block
    blocks = omega[:ny2, :nx2].reshape(ny2 // block, block, nx2 // block, block)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        mean = np.nanmean(blocks, axis=(1, 3))
    mean[np.isnan(blocks).sum(axis=(1, 3)) > block * block * 2 // 3] = np.nan
    coarse = [[None if np.isnan(v) else round(float(v), 1) for v in row] for row in mean]
    d_coarse = h_fine * block
    write_json(
        "cylinder_vorticity.json",
        {
            "unit": "omega*D/U, window in units of D (cylinder centre at the origin)",
            "time_s": t_last,
            "x0": x_lo + 0.5 * h_fine * (block - 1),
            "y0": -y_half + 0.5 * h_fine * (block - 1),
            "d": d_coarse,
            "omega": coarse,
        },
    )

    table = read_function_object(case_dir, "forceCoeffs", file="coefficient.dat")
    t, cd, cl = table.column("Time"), table.column("Cd"), table.column("Cl")
    t_new = np.arange(0.0, float(t[-1]) + 1e-9, 0.01)
    rows = [[f"{a:.3f}", f"{np.interp(a, t, cd):.5g}", f"{np.interp(a, t, cl):.5g}"] for a in t_new]
    write_csv("cylinder_forces.csv", ["time_s", "cd", "cl"], rows)


def step(m4: Path) -> None:
    from cfdagent.tools.foam_results import load_case

    work = m4_work(m4, "step-re100")
    h, u_mean = 0.01, 0.01
    case = load_case(work / "case")
    u = case.read_field("U")
    cc = case.cell_centres
    # columns of the structured mesh: new column where x jumps
    ox = np.argsort(cc[:, 0], kind="stable")
    col_id = np.r_[0, np.cumsum(np.diff(cc[ox, 0]) > 1e-8)]
    colkey = np.empty(len(cc), dtype=int)
    colkey[ox] = col_id
    order = np.lexsort((cc[:, 1], colkey))
    ck = colkey[order]
    starts = np.r_[0, np.nonzero(np.diff(ck))[0] + 1]
    ends = np.r_[starts[1:], len(ck)]
    gx = np.round(np.arange(-2.0, 10.0001, 0.05), 4)
    gy = np.round(np.arange(0.0, 2.0001, 0.05), 4)
    col_x, col_psi, wx, wtau = [], [], [], []
    for a, b in zip(starts, ends, strict=True):
        idx = order[a:b]
        ys = cc[idx, 1]
        dy = np.diff(ys).min()
        psi = np.cumsum(u[idx, 0] * dy) / (u_mean * h)
        xc = cc[idx[0], 0]
        yf = np.r_[ys[0] - dy / 2, ys + dy / 2] / h  # cell faces; psi = 0 on the lower wall
        pf = np.r_[0.0, psi]
        col_x.append(xc / h)
        col_psi.append(np.interp(gy, yf, pf, left=np.nan, right=np.nan))
        if xc > 0:  # two-row wall gradient, as the post-processing of the case does
            y1, y2 = ys[0], ys[1]
            u1, u2 = u[idx[0], 0], u[idx[1], 0]
            dudy = (u1 * y2**2 - u2 * y1**2) / (y1 * y2 * (y2 - y1))
            wx.append(xc / h)
            wtau.append(dudy * h / u_mean)
    col_x, col_psi = np.array(col_x), np.array(col_psi)  # (n_columns, n_y)
    psi_grid = np.full((len(gy), len(gx)), np.nan)
    for j in range(len(gy)):
        ok = ~np.isnan(col_psi[:, j])
        if ok.sum() > 1:
            psi_grid[j] = np.interp(gx, col_x[ok], col_psi[ok, j])
    xx, yy = np.meshgrid(gx, gy)
    psi_grid[(xx < 0) & (yy < 1.0)] = np.nan  # solid block under the inlet channel
    coarse = [[None if np.isnan(v) else round(float(v), 4) for v in row] for row in psi_grid]
    write_json(
        "step_streamfunction.json",
        {
            "unit": "psi/(U_mean h); x, y in units of the step height h",
            "x": gx.tolist(),
            "y": gy.tolist(),
            "psi": coarse,
        },
    )
    wx, wtau = np.array(wx), np.array(wtau)
    keep = wx <= 12.0
    sign = np.flatnonzero((wtau[:-1] < 0) & (wtau[1:] >= 0))
    i = sign[-1]
    x_r = wx[i] - wtau[i] * (wx[i + 1] - wx[i]) / (wtau[i + 1] - wtau[i])
    write_csv(
        "step_wall_shear.csv",
        ["x_over_h", "tau_over_mu_U_over_h"],
        [[f"{a:.5g}", f"{b:.5g}"] for a, b in zip(wx[keep], wtau[keep], strict=True)],
    )
    write_json("step_reattachment.json", {"x_r_over_h_from_wall_shear": float(x_r)})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--runs", required=True, type=Path)
    parser.add_argument("--m4", required=True, type=Path)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    runs = load_runs(args.runs)
    run_tables(runs)
    cavity_profiles(runs, args.m4)
    pipe_and_plate(args.m4)
    cylinder(args.m4)
    step(args.m4)
    for p in sorted(OUT.iterdir()):
        print(f"{p.name}: {p.stat().st_size / 1000:.1f} kB")


if __name__ == "__main__":
    main()
