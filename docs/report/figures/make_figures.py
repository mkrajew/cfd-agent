"""Draw the figures of the final report as vector PDFs.

Usage (from the repository root)::

    uv run --with matplotlib --with numpy --with scipy python docs/report/figures/make_figures.py

Reads only ``docs/report/data/`` (written by ``extract_data.py``) and the Ghia reference tables of
the development benchmarks in ``benchmarks/<id>/reference/``. Writes ``fig_*.pdf`` next to this
file. Field pictures are rasterised inside the PDF (250 dpi); everything else stays vector.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np
from matplotlib.patches import FancyBboxPatch, Polygon, Rectangle
from scipy.integrate import solve_ivp

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DATA = ROOT / "docs" / "report" / "data"
CM = 1 / 2.54
WIDTH = 16 * CM

# Okabe-Ito palette (colour-blind safe)
BLUE, ORANGE, GREEN = "#0072B2", "#E69F00", "#009E73"
VERMILION, SKY, PURPLE, YELLOW = "#D55E00", "#56B4E9", "#CC79A7", "#F0E442"
GREY = "#7f7f7f"

plt.rcParams.update(
    {
        "font.size": 9,
        "axes.labelsize": 9,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 8,
        "axes.linewidth": 0.6,
        "lines.linewidth": 1.2,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "pdf.fonttype": 42,
        "savefig.dpi": 250,
        "figure.dpi": 100,
    }
)

DEV_TASKS = ["cavity-re100", "cavity-re1000", "pipe-re500", "cylinder-re20", "cylinder-re100"]
GEN_TASKS = ["step-re100", "flat-plate-re1e5"]
ALL_TASKS = DEV_TASKS + GEN_TASKS


def read_csv(name: str) -> list[dict]:
    with (DATA / name).open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def read_json(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def save(fig, name: str) -> None:
    fig.savefig(HERE / name, dpi=250)
    plt.close(fig)
    print("wrote", name, f"{(HERE / name).stat().st_size / 1000:.0f} kB")


def panel_letter(ax, letter: str, x: float = -0.02, y: float = 1.02) -> None:
    ax.text(x, y + 0.03, letter, transform=ax.transAxes, fontweight="bold", ha="right", va="bottom")


# --------------------------------------------------------------------------------------------
# Pipeline
# --------------------------------------------------------------------------------------------
def fig_pipeline() -> None:
    fig, ax = plt.subplots(figsize=(WIDTH, 5.3 * CM))
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 5.3)
    ax.axis("off")
    bw, bh, gap, x0, y0 = 1.5, 1.5, 0.28, 0.04, 3.4
    names = [
        ("Task", "English\ntext"),
        ("Planner", ""),
        ("Geometry", "CadQuery"),
        ("Mesh", "Gmsh"),
        ("Case\nSetup", "OpenFOAM"),
        ("Solver\nRunner", "OpenFOAM"),
        ("Analyst", "PyVista"),
        ("Critic", ""),
        ("Scorer", "reference\ndata"),
    ]
    cx = [x0 + bw / 2 + i * (bw + gap) for i in range(len(names))]
    for i, (name, sub) in enumerate(names):
        if i == 0:
            kw = {"fc": "white", "ec": "black", "ls": "--", "lw": 0.8}
        elif i == 8:
            kw = {"fc": "#d9d9d9", "ec": "black", "lw": 2.0}
        else:
            kw = {"fc": "#cfe3f3", "ec": "black", "lw": 0.8}
        ax.add_patch(
            FancyBboxPatch(
                (cx[i] - bw / 2, y0),
                bw,
                bh,
                boxstyle="round,pad=0,rounding_size=0.12",
                **kw,
            )
        )
        if i == 8:
            ax.text(
                cx[i],
                y0 + bh / 2 + 0.2,
                name,
                ha="center",
                va="center",
                fontsize=6.6,
                bbox={"fc": "#d9d9d9", "ec": "none", "pad": 0.5},
            )
            ax.text(
                cx[i],
                y0 + bh / 2 - 0.4,
                sub,
                ha="center",
                va="center",
                fontsize=5.6,
                linespacing=0.95,
                bbox={"fc": "#d9d9d9", "ec": "none", "pad": 0.5},
            )
        else:
            ax.text(
                cx[i],
                y0 + bh / 2 + (0.18 if sub else 0),
                name,
                ha="center",
                va="center",
                fontsize=6.6,
                fontweight="normal",
                linespacing=0.95,
            )
            if sub:
                ax.text(
                    cx[i],
                    y0 + 0.28,
                    sub,
                    ha="center",
                    va="center",
                    fontsize=5.6,
                    style="italic",
                    linespacing=0.95,
                )
        if i > 0:
            ax.annotate(
                "",
                xy=(cx[i] - bw / 2, y0 + bh / 2),
                xytext=(cx[i - 1] + bw / 2, y0 + bh / 2),
                arrowprops={"arrowstyle": "-|>", "lw": 0.9, "color": "black", "shrinkA": 0},
            )
    # gate marks under the agent stages (Planner .. Critic)
    gy = y0 - 0.38
    for i in range(1, 8):
        ax.add_patch(
            Polygon(
                [
                    (cx[i], gy + 0.17),
                    (cx[i] + 0.17, gy),
                    (cx[i], gy - 0.17),
                    (cx[i] - 0.17, gy),
                ],
                closed=True,
                fc=ORANGE,
                ec="black",
                lw=0.6,
                zorder=3,
            )
        )
        ax.plot([cx[i], cx[i]], [y0, gy + 0.17], color="black", lw=0.5)
    # fix loop: bus below the gates, arrows up into the stages that can be repeated
    by = 1.7
    for i in (5, 7):
        xs = cx[i] + 0.45
        ax.plot([xs, xs], [y0, by], color=VERMILION, lw=1.2)
    ax.plot([cx[1] + 0.45, cx[7] + 0.45], [by, by], color=VERMILION, lw=1.2)
    for i in (1, 2, 3, 4, 6):
        xs = cx[i] + 0.45
        ax.annotate(
            "",
            xy=(xs, y0),
            xytext=(xs, by),
            arrowprops={"arrowstyle": "-|>", "lw": 1.2, "color": VERMILION, "shrinkA": 0},
        )
    ax.text(
        (cx[1] + cx[7]) / 2 + 0.45,
        by - 0.22,
        "fix loop: the failed gate or the Critic names the earlier stage to repeat from",
        ha="center",
        va="top",
        fontsize=7.5,
        color=VERMILION,
        linespacing=1.05,
    )
    # annotations for the Scorer
    ax.text(
        cx[8],
        y0 + bh + 0.12,
        "deterministic,\nnever triggers\na retry",
        ha="center",
        va="bottom",
        fontsize=7,
        linespacing=0.95,
    )
    # legend for the gate mark
    ax.add_patch(
        Polygon(
            [(0.35, 0.57), (0.52, 0.4), (0.35, 0.23), (0.18, 0.4)],
            closed=True,
            fc=ORANGE,
            ec="black",
            lw=0.6,
        )
    )
    ax.text(0.7, 0.4, "deterministic gate after the stage", va="center", fontsize=7.5)
    save(fig, "fig_pipeline.pdf")


# --------------------------------------------------------------------------------------------
# Outcome map
# --------------------------------------------------------------------------------------------
OUTCOME_STYLE = {
    "Planner": ("#fdf0cf", None, "Planner"),
    "Geometry": ("#fbe0a1", None, "Geom-\netry"),
    "Mesh": ("#f6c667", None, "Mesh"),
    "Case Setup": ("#ee9f2b", None, "Case\nSetup"),
    "Analyst": ("#cc7a1a", None, "Analyst"),
    "Scorer: fail": ("#f2b5a0", "////", "Scorer:\nfail"),
    "Scorer: pass": ("#8fd3b6", None, "Scorer:\npass"),
}


def fig_outcomes() -> None:
    rows = read_csv("outcomes.csv")
    series = [("M1", 5), ("M2", 3), ("M3", 1), ("M4", 1)]
    cw, ch = 1.2, 0.9  # cell size in cm (data units = cm)
    label_w, pgap = 2.7, 0.4
    y_of = {t: i for i, t in enumerate(DEV_TASKS)}
    y_of.update({t: i + 0.7 + len(DEV_TASKS) for i, t in enumerate(GEN_TASKS)})
    n_rows = len(DEV_TASKS) + len(GEN_TASKS) + 0.7
    total_w = label_w + sum(n * cw for _, n in series) + pgap * (len(series) - 1)
    fig, ax = plt.subplots(figsize=(total_w * CM, (n_rows * ch + 1.4) * CM))
    ax.set_xlim(0, total_w)
    ax.set_ylim(n_rows * ch + 0.2, -1.3)
    ax.axis("off")
    for t, y in y_of.items():
        ax.text(label_w - 0.15, (y + 0.5) * ch, t, ha="right", va="center", fontsize=8.5)
    xcur = label_w
    for name, n in series:
        ax.text(
            xcur + n * cw / 2,
            -0.95,
            f"{name}",
            ha="center",
            va="center",
            fontweight="bold",
            fontsize=9,
        )
        ax.text(
            xcur + n * cw / 2,
            -0.42,
            {"M1": "n = 5", "M2": "n = 3 per task", "M3": "n = 1", "M4": "n = 1"}[name],
            ha="center",
            va="center",
            fontsize=7.5,
        )
        for t, y in y_of.items():
            runs = [r for r in rows if r["series"] == name and r["task"] == t]
            for k in range(n):
                x = xcur + k * cw
                if k < len(runs):
                    fc, hatch, text = OUTCOME_STYLE[runs[k]["outcome"]]
                    ax.add_patch(
                        Rectangle(
                            (x + 0.04, y * ch + 0.04),
                            cw - 0.08,
                            ch - 0.08,
                            fc=fc,
                            ec="black",
                            lw=0.6,
                            hatch=hatch,
                        )
                    )
                    if hatch:
                        ax.text(
                            x + cw / 2,
                            (y + 0.5) * ch,
                            text,
                            ha="center",
                            va="center",
                            fontsize=5.6,
                            linespacing=0.95,
                            bbox={"fc": "#f2b5a0", "ec": "none", "pad": 0.6},
                        )
                    else:
                        ax.text(
                            x + cw / 2,
                            (y + 0.5) * ch,
                            text,
                            ha="center",
                            va="center",
                            fontsize=5.6,
                            linespacing=0.95,
                        )
                else:
                    ax.add_patch(
                        Rectangle(
                            (x + 0.04, y * ch + 0.04),
                            cw - 0.08,
                            ch - 0.08,
                            fc="none",
                            ec="#bbbbbb",
                            lw=0.5,
                            ls=":",
                        )
                    )
        xcur += n * cw + pgap
    # separator between development and generality tasks
    ysep = (len(DEV_TASKS) + 0.35) * ch
    ax.plot([0, total_w], [ysep, ysep], color="black", lw=0.6)
    ax.text(
        0.0,
        ysep,
        "generality tasks",
        fontsize=7.5,
        style="italic",
        va="center",
        ha="left",
        color="#444444",
        bbox={"fc": "white", "ec": "none", "pad": 1.0},
    )
    save(fig, "fig_outcomes.pdf")


# --------------------------------------------------------------------------------------------
# Scorer error divided by threshold
# --------------------------------------------------------------------------------------------
QTY_LABEL = {
    "u_vertical_centreline": "u, vertical centreline",
    "v_horizontal_centreline": "v, horizontal centreline",
    "u_profile_fully_developed": "u profile",
    "pressure_drop_fully_developed": "pressure drop",
    "cd": "$C_d$",
    "recirculation_length_over_d": "recirculation length",
    "cd_mean": "mean $C_d$",
    "recirculation_length_over_h": "reattachment length",
    "skin_friction_coefficient_x0p5": "$C_f$ at $x$ = 0.5 m",
}
ERR_STYLE = {
    "calibration": ("hand-written (calibration)", "D", "black", -0.27),
    "M2": ("M2 completed runs", "s", BLUE, -0.09),
    "M3": ("M3 completed runs", "o", ORANGE, 0.09),
    "M4": ("M4 declared attempts", "^", GREEN, 0.27),
}


def fig_errors() -> None:
    rows = read_csv("errors.csv")
    keys = []
    for r in rows:
        k = (r["task"], r["quantity"])
        if k not in keys and r["series"] == "calibration":
            keys.append(k)
    order = {t: i for i, t in enumerate(ALL_TASKS)}
    keys.sort(key=lambda k: order[k[0]])
    ypos, y = {}, 0.0
    for i, k in enumerate(keys):
        if i and k[0] != keys[i - 1][0]:
            y += 0.35 if (k[0] in GEN_TASKS and keys[i - 1][0] not in GEN_TASKS) else 0.0
        ypos[k] = y
        y += 1.0
    fig, ax = plt.subplots(figsize=(WIDTH, 9.2 * CM))
    for i, k in enumerate(keys):
        if i % 2 == 0:
            ax.axhspan(ypos[k] - 0.5, ypos[k] + 0.5, color="#f3f3f3", lw=0)
    for s, (label, marker, colour, off) in ERR_STYLE.items():
        pts = [
            (float(r["error"]) / float(r["threshold"]), ypos[(r["task"], r["quantity"])] + off)
            for r in rows
            if r["series"] == s and r["quantity"] != "strouhal"
        ]
        x, yy = zip(*pts, strict=True)
        hollow = s == "calibration"
        ax.plot(
            x,
            yy,
            ls="none",
            marker=marker,
            ms=5.0,
            mfc="white" if hollow else colour,
            mec=colour,
            mew=0.9,
            label=label,
            zorder=3,
        )
    ax.axvline(1.0, color=VERMILION, lw=1.2, zorder=2)
    ax.text(1.04, -0.62, "threshold", color=VERMILION, fontsize=8, ha="left", va="center")
    ax.set_xscale("log")
    ax.set_xlim(0.03, 3.5)
    ax.set_ylim(max(ypos.values()) + 0.6, -0.9)
    ax.set_yticks([ypos[k] for k in keys])
    ax.set_yticklabels([f"{k[0]}  {QTY_LABEL[k[1]]}" for k in keys], fontsize=8)
    ax.set_xlabel("Scorer error divided by its threshold (1 = limit of acceptance)")
    ax.set_xticks([0.05, 0.1, 0.2, 0.5, 1, 2])
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.grid(axis="x", which="major", color="#cccccc", lw=0.4)
    fig.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, 1.0),
        ncol=4,
        frameon=False,
        fontsize=7.5,
        handletextpad=0.2,
        columnspacing=1.0,
    )
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.subplots_adjust(left=0.36, right=0.98, bottom=0.12, top=0.92)
    save(fig, "fig_errors.pdf")


# --------------------------------------------------------------------------------------------
# Cost and time
# --------------------------------------------------------------------------------------------
STAGES = ["Planner", "Geometry", "Mesh", "Case Setup", "Solver Runner", "Analyst", "Critic"]
STAGE_COLOURS = [YELLOW, SKY, BLUE, ORANGE, VERMILION, GREEN, PURPLE]
STAGE_HATCH = ["", "..", "//", "\\\\", "xx", "--", "++"]


def fig_cost() -> None:
    cost = read_csv("cost.csv")
    fig = plt.figure(figsize=(WIDTH, 7.6 * CM))
    gs = fig.add_gridspec(
        1, 2, width_ratios=[1.05, 1], wspace=0.62, left=0.1, right=0.975, bottom=0.27, top=0.80
    )
    ax = fig.add_subplot(gs[0])
    mk = {
        "pass": ("o", "filled", "pass"),
        "completed_scorer_fail": ("s", "half", "completed, Scorer fail"),
        "failed_earlier": ("x", "none", "failed earlier"),
    }
    sercol = {"M2": BLUE, "M3": ORANGE}
    rng = np.random.default_rng(3)
    seen = set()
    for r in cost:
        xi = ALL_TASKS.index(r["task"]) + (-0.17 if r["series"] == "M2" else 0.17)
        xi += rng.uniform(-0.07, 0.07)
        marker, fill, label = mk[r["outcome_class"]]
        col = sercol[r["series"]]
        ax.plot(
            xi,
            float(r["cost_usd"]),
            ls="none",
            marker=marker,
            ms=5.5 if marker != "x" else 5.0,
            mfc=col if fill == "filled" else "white",
            mec=col,
            mew=0.9 if marker != "x" else 1.4,
            label=None if label in seen else label,
            zorder=3,
        )
        seen.add(label)
    ax.set_yscale("log")
    ax.set_ylim(0.012, 12)
    ax.set_xlim(-0.6, len(ALL_TASKS) - 0.4)
    ax.set_xticks(range(len(ALL_TASKS)))
    ax.set_xticklabels(ALL_TASKS, rotation=40, ha="right", fontsize=7.5)
    ax.set_ylabel("tracked model cost per run [USD]")
    ax.axvline(len(DEV_TASKS) - 0.5, color=GREY, lw=0.6, ls=":")
    ax.grid(axis="y", which="major", color="#cccccc", lw=0.4)
    handles, labels = ax.get_legend_handles_labels()
    from matplotlib.lines import Line2D

    handles += [
        Line2D([], [], ls="none", marker="o", mfc=BLUE, mec=BLUE, ms=5),
        Line2D([], [], ls="none", marker="o", mfc=ORANGE, mec=ORANGE, ms=5),
    ]
    labels += ["M2 (gpt-oss-120b)", "M3 (gpt-5.4)"]
    ax.legend(
        handles,
        labels,
        loc="lower left",
        bbox_to_anchor=(-0.02, 1.02),
        ncol=2,
        frameon=False,
        fontsize=6.8,
        handletextpad=0.3,
        labelspacing=0.3,
        columnspacing=0.8,
    )

    ax2 = fig.add_subplot(gs[1])
    st = read_csv("stage_seconds_m3.csv")
    runs = []
    for r in st:
        if r["run"] not in [x[0] for x in runs]:
            runs.append((r["run"], r["task"]))
    totals = np.zeros(len(STAGES))
    for i, (rid, _task) in enumerate(runs):
        sec = np.array(
            [
                sum(float(r["seconds"]) for r in st if r["run"] == rid and r["stage"] == s)
                for s in STAGES
            ]
        )
        totals += sec
        _stacked(ax2, i, sec / sec.sum() * 100)
    _stacked(ax2, len(runs) + 0.4, totals / totals.sum() * 100)
    ax2.set_yticks(list(range(len(runs))) + [len(runs) + 0.4])
    ax2.set_yticklabels([t for _, t in runs] + ["all seven runs"], fontsize=7.5)
    ax2.set_ylim(len(runs) + 0.95, -0.55)
    ax2.set_xlim(0, 100)
    ax2.set_xlabel("share of stage wall time [%]")
    ax2.axhline(len(runs) - 0.3, color="black", lw=0.5)
    for sp in ("top", "right"):
        ax2.spines[sp].set_visible(False)
    handles = [
        Rectangle((0, 0), 1, 1, fc=c, ec="black", lw=0.4, hatch=h)
        for c, h in zip(STAGE_COLOURS, STAGE_HATCH, strict=True)
    ]
    fig.legend(
        handles,
        STAGES,
        loc="lower right",
        ncol=4,
        frameon=False,
        fontsize=7,
        bbox_to_anchor=(0.99, 0.0),
        handlelength=1.3,
        columnspacing=0.8,
        handletextpad=0.4,
    )
    save(fig, "fig_cost.pdf")


def _stacked(ax, y: float, shares) -> None:
    left = 0.0
    for share, c, h in zip(shares, STAGE_COLOURS, STAGE_HATCH, strict=True):
        ax.barh(y, share, left=left, height=0.72, color=c, edgecolor="black", lw=0.4, hatch=h)
        left += share


# --------------------------------------------------------------------------------------------
# Cavity profiles
# --------------------------------------------------------------------------------------------
def ghia(case: str, name: str):
    path = ROOT / "benchmarks" / case / "reference" / f"{name}.csv"
    arr = np.loadtxt(path, delimiter=",", skiprows=1)
    return arr[:, 0], arr[:, 1]


def fig_cavity() -> None:
    data = read_json("cavity_profiles.json")
    fig, axs = plt.subplots(2, 2, figsize=(WIDTH, 11.5 * CM))
    for row, (case, re) in enumerate([("cavity-re100", 100), ("cavity-re1000", 1000)]):
        for col, name in enumerate(["u_vertical_centreline", "v_horizontal_centreline"]):
            ax = axs[row, col]
            gx, gv = ghia(case, name)
            m3, m4 = data[case]["M3"][name], data[case]["M4"][name]
            if col == 0:  # u along the vertical line: u on the abscissa
                ax.plot(m3["value"], m3["x"], color=ORANGE, lw=1.4, label="M3 (gpt-5.4)")
                ax.plot(m4["value"], m4["x"], color=GREEN, lw=1.2, ls="--", label="M4 declared")
                ax.plot(
                    gv,
                    gx,
                    ls="none",
                    marker="o",
                    ms=4,
                    mfc="white",
                    mec="black",
                    mew=0.8,
                    label="Ghia et al.",
                )
                ax.set_xlabel("$u / U_{lid}$")
                ax.set_ylabel("$y / L$")
            else:
                ax.plot(m3["x"], m3["value"], color=ORANGE, lw=1.4)
                ax.plot(m4["x"], m4["value"], color=GREEN, lw=1.2, ls="--")
                ax.plot(gx, gv, ls="none", marker="o", ms=4, mfc="white", mec="black", mew=0.8)
                ax.set_xlabel("$x / L$")
                ax.set_ylabel("$v / U_{lid}$")
            ax.grid(color="#dddddd", lw=0.4)
            ax.text(
                0.96,
                0.96 if col else 0.04,
                f"Re = {re}",
                transform=ax.transAxes,
                ha="right",
                va="top" if col else "bottom",
                fontsize=8.5,
                fontweight="bold",
            )
            panel_letter(ax, "(" + "abcd"[row * 2 + col] + ")", x=-0.0, y=1.01)
    axs[0, 1].legend(
        *axs[0, 0].get_legend_handles_labels(),
        loc="lower left",
        fontsize=7.5,
        frameon=True,
        edgecolor="#cccccc",
    )
    fig.tight_layout(h_pad=1.0, w_pad=1.2)
    save(fig, "fig_cavity.pdf")


# --------------------------------------------------------------------------------------------
# Cylinder, Re 100
# --------------------------------------------------------------------------------------------
def fig_cylinder() -> None:
    vor = read_json("cylinder_vorticity.json")
    om = np.array([[np.nan if v is None else v for v in row] for row in vor["omega"]], float)
    ny, nx = om.shape
    xs = vor["x0"] + vor["d"] * np.arange(nx)
    ys = vor["y0"] + vor["d"] * np.arange(ny)
    forces = np.loadtxt(DATA / "cylinder_forces.csv", delimiter=",", skiprows=1)
    fig = plt.figure(figsize=(WIDTH, 12.4 * CM))
    gs = fig.add_gridspec(
        2,
        2,
        height_ratios=[6.2, 3.9],
        hspace=0.5,
        wspace=0.3,
        left=0.075,
        right=0.94,
        top=0.95,
        bottom=0.085,
    )
    top = gs[0, :].subgridspec(1, 2, width_ratios=[1, 0.022], wspace=0.03)
    ax = fig.add_subplot(top[0])
    cax = fig.add_subplot(top[1])
    vmax = 3.0
    mesh = ax.pcolormesh(
        xs,
        ys,
        np.ma.masked_invalid(om),
        cmap="RdBu_r",
        vmin=-vmax,
        vmax=vmax,
        shading="nearest",
        rasterized=True,
    )
    ax.contour(xs, ys, np.nan_to_num(om), levels=[-1.0, 1.0], colors="black", linewidths=0.4)
    ax.add_patch(plt.Circle((0, 0), 0.5, fc="#888888", ec="black", lw=0.6, zorder=3))
    ax.set_aspect("equal")
    ax.set_xlim(xs[0] - vor["d"] / 2, xs[-1] + vor["d"] / 2)
    ax.set_ylim(ys[0] - vor["d"] / 2, ys[-1] + vor["d"] / 2)
    ax.set_xlabel("$x / D$")
    ax.set_ylabel("$y / D$")
    cb = fig.colorbar(mesh, cax=cax, extend="both")
    cb.set_label("$\\omega D / U$", fontsize=8)
    cb.ax.tick_params(labelsize=7)
    panel_letter(ax, "(a)", x=0.0, y=1.0)
    t, cd, cl = forces[:, 0], forces[:, 1], forces[:, 2]
    m = t >= 0.5
    for k, (y, lab, col) in enumerate([(cd, "$C_d$", BLUE), (cl, "$C_l$", VERMILION)]):
        axk = fig.add_subplot(gs[1, k])
        axk.plot(t[m], y[m], color=col, lw=0.9)
        axk.set_xlabel("time [s]")
        axk.set_ylabel(lab)
        axk.set_xlim(0, t[-1])
        axk.grid(color="#dddddd", lw=0.4)
        panel_letter(axk, "(" + "bc"[k] + ")", x=0.0, y=1.0)
        axk.set_ylim((1.15, 1.45) if k == 0 else (-0.5, 0.5))
    save(fig, "fig_cylinder.pdf")


# --------------------------------------------------------------------------------------------
# Backward-facing step
# --------------------------------------------------------------------------------------------
def fig_step() -> None:
    sf = read_json("step_streamfunction.json")
    gx, gy = np.array(sf["x"]), np.array(sf["y"])
    psi = np.array([[np.nan if v is None else v for v in row] for row in sf["psi"]], float)
    wall = np.loadtxt(DATA / "step_wall_shear.csv", delimiter=",", skiprows=1)
    x_r = read_json("step_reattachment.json")["x_r_over_h_from_wall_shear"]
    x_ref = 5.11
    fig = plt.figure(figsize=(WIDTH, 8.4 * CM))
    gs = fig.add_gridspec(
        2,
        1,
        height_ratios=[1.0, 1.35],
        hspace=0.55,
        left=0.075,
        right=0.985,
        top=0.93,
        bottom=0.115,
    )
    ax = fig.add_subplot(gs[0])
    # solid block under the inlet channel
    ax.add_patch(Rectangle((-2, 0), 2, 1, fc="#888888", ec="black", lw=0.6, zorder=3))
    pm = np.ma.masked_invalid(psi)
    ax.contourf(gx, gy, np.nan_to_num(psi, nan=1.0), levels=[-1, 0], colors=["#cfe3f3"], zorder=1)
    ax.contour(
        gx, gy, pm, levels=np.arange(0.1, 1.0, 0.1), colors="black", linewidths=0.5, zorder=2
    )
    ax.contour(
        gx,
        gy,
        pm,
        levels=[-0.05, -0.03, -0.01],
        colors=BLUE,
        linewidths=0.6,
        linestyles="dashed",
        zorder=2,
    )
    ax.contour(gx, gy, pm, levels=[0.0], colors=VERMILION, linewidths=1.2, zorder=2)
    ax.axvline(x_r, color=VERMILION, lw=0.8, ls=":")
    ax.set_aspect("equal")
    ax.set_xlim(-2, 10)
    ax.set_ylim(0, 2)
    ax.set_xlabel("$x / h$")
    ax.set_ylabel("$y / h$")
    ax.set_yticks([0, 1, 2])
    panel_letter(ax, "(a)", x=0.0, y=1.0)
    ax2 = fig.add_subplot(gs[1])
    ax2.plot(wall[:, 0], wall[:, 1], color="black", lw=1.1, label="M4 declared attempt")
    ax2.axhline(0, color=GREY, lw=0.6)
    ax2.axvline(x_r, color=VERMILION, lw=1.0, ls="-", label=f"reattachment, M4: {x_r:.3f} $h$")
    ax2.axvline(x_ref, color=BLUE, lw=1.0, ls="--", label=f"reference: {x_ref:.2f} $h$")
    ax2.set_xlim(0, 12)
    ax2.set_xlabel("$x / h$")
    ax2.set_ylabel("$\\tau_w \\,/\\, (\\mu U / h)$")
    ax2.grid(color="#dddddd", lw=0.4)
    ax2.legend(loc="lower right", fontsize=7.5, frameon=True, edgecolor="#cccccc")
    panel_letter(ax2, "(b)", x=0.0, y=1.0)
    save(fig, "fig_step.pdf")


# --------------------------------------------------------------------------------------------
# Pipe and flat plate profiles
# --------------------------------------------------------------------------------------------
def blasius():
    def rhs(_, y):
        return [y[1], y[2], -0.5 * y[0] * y[2]]

    sol = solve_ivp(rhs, [0, 10], [0, 0, 0.332057336215], dense_output=True, rtol=1e-10, atol=1e-12)
    eta = np.linspace(0, 9, 400)
    return eta, sol.sol(eta)[1]


def fig_profiles() -> None:
    pipe = np.loadtxt(DATA / "pipe_profile.csv", delimiter=",", skiprows=1)
    plate = np.loadtxt(DATA / "plate_profiles.csv", delimiter=",", skiprows=1)
    fig, (a, b) = plt.subplots(1, 2, figsize=(WIDTH, 6.8 * CM))
    r = np.linspace(0, 1, 200)
    a.plot(2 * (1 - r**2), r, color="black", lw=1.2, label="$2\\,(1 - r^2/R^2)$")
    a.plot(
        pipe[:, 1],
        pipe[:, 0],
        ls="none",
        marker="o",
        ms=3.6,
        mfc="white",
        mec=GREEN,
        mew=0.9,
        label="M4 declared attempt",
        markevery=2,
    )
    a.set_xlabel("$u / U_{mean}$")
    a.set_ylabel("$r / R$")
    a.set_xlim(0, 2.1)
    a.set_ylim(0, 1.02)
    a.legend(loc="upper right", fontsize=7.5, frameon=False)
    a.grid(color="#dddddd", lw=0.4)
    panel_letter(a, "(a)", x=0.0, y=1.0)
    eta, fp = blasius()
    b.plot(fp, eta, color="black", lw=1.2, label="Blasius")
    for x, mk, col in [(0.25, "o", BLUE), (0.5, "s", ORANGE), (0.75, "^", GREEN)]:
        s = plate[np.isclose(plate[:, 0], x)]
        b.plot(
            s[:, 2],
            s[:, 1],
            ls="none",
            marker=mk,
            ms=3.2,
            mfc="white",
            mec=col,
            mew=0.8,
            label=f"M4, $x$ = {x:g} m",
            markevery=2,
        )
    b.set_xlabel("$u / U$")
    b.set_ylabel("$\\eta = y\\,\\sqrt{U/(\\nu x)}$")
    b.set_xlim(0, 1.05)
    b.set_ylim(0, 8)
    b.legend(loc="upper left", fontsize=7.5, frameon=False)
    b.grid(color="#dddddd", lw=0.4)
    panel_letter(b, "(b)", x=0.0, y=1.0)
    fig.tight_layout(w_pad=2.0)
    save(fig, "fig_profiles.pdf")


def main() -> None:
    fig_pipeline()
    fig_outcomes()
    fig_errors()
    fig_cost()
    fig_cavity()
    fig_cylinder()
    fig_step()
    fig_profiles()


if __name__ == "__main__":
    main()
