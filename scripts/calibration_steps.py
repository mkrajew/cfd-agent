"""Run a fixture directory through the toolchain: the compute steps, nothing else.

Usage, inside the Docker image, from the directory that holds ``scripts/`` and ``src/``:

    python scripts/calibration_steps.py <fixture_dir> [--until mesh|trial] [--keep DIR] [--gate] \\
        [--n-procs N]

This script never loads the benchmark registry and holds no scoring code: it computes, and the
report says "not scored".

``<fixture_dir>`` holds ``geometry.py`` (a CadQuery script), ``mesh.py`` (a Gmsh script),
``case/`` (the OpenFOAM dictionaries), ``post.py`` and ``fixture.json``. ``fixture.json`` holds
``{"expected_bbox": [xmin, ymin, zmin, xmax, ymax, zmax]}``, which the geometry and mesh gates
need. The steps are the ones the pipeline stages use, through ``cfdagent.tools``: geometry,
geometry gate, mesh, conversion to OpenFOAM, patch types, mesh gate (``checkMesh``), copy of
``case/``, solver (named by ``application`` in the case ``controlDict``), then
``python post.py <case_dir> <work_dir>/quantities.json`` with the work directory as ``cwd``.

``--until mesh`` stops after the mesh gate. ``--until trial`` also copies ``case/`` and runs the
pipeline's set-up trial, ``cfdagent.tools.foam.trial_run(case_dir, solver, steps=3)``: about three
serial time steps in a scratch copy, every step written, the solver allow-list enforced. Neither
runs the solver itself or ``post.py``.

With ``--gate`` the solved case is also judged by the Solver Runner's convergence gate
(``cfdagent.tools.convergence``): steadiness for a steady plan, periodicity for a plan with
periodic outputs. ``fixture.json`` then also needs ``time_dependence`` ("steady" or "transient")
and ``periodic_outputs`` (true or false), and optionally ``dimensionality`` ("2D" by default,
"axisymmetric" or "3D"). With ``--until`` these entries are checked but the gate does not run.

Everything happens in a temporary directory that is removed afterwards unless ``--keep DIR`` is
given; with ``--keep`` the work directory, ``quantities.json`` included, stays in ``DIR``.

Exit status: 0 when every step succeeded and (with ``--gate``) the convergence gate passed; 1
otherwise; 2 for a usage error (missing fixture directory, ``fixture.json`` or a script,
``--gate`` without the plan entries, ``--n-procs`` outside 1 to 4).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

ROOT = Path(__file__).resolve().parents[1]
# Import the cfdagent next to this script, not a copy installed in the image (which may be stale).
sys.path.insert(0, str(ROOT / "src"))

SAMPLING_NAME = "postProcessing"
SOLVER_TIMEOUT_S = 3600.0  # a steady run takes minutes; a hang must not stall the caller
TRIAL_STEPS = 3
CONTROL_DICT = Path("system") / "controlDict"
QUANTITIES_FILE = "quantities.json"

Until = Literal["mesh", "trial"]
UNTIL_CHOICES: tuple[str, ...] = ("mesh", "trial")

_APPLICATION_RE = re.compile(r"^\s*application\s+(\w+)\s*;", re.MULTILINE)


class CalibrationUsageError(Exception):
    """The command line or the fixture directory is unusable (exit status 2)."""


class StepFailed(Exception):
    """A step failed; the message names the step and carries the reason or the log tail."""


@dataclass(kw_only=True)
class RunResult:
    """What the compute steps found.

    ``failure`` is set when a step did not succeed. ``until`` is the step the run was asked to
    stop after (None: every step). ``gate`` is the convergence gate (``--gate``): ok, errors,
    report.
    """

    wall_seconds: float = 0.0
    failure: str | None = None
    workdir: Path | None = None
    until: Until | None = None
    n_cells: int | None = None
    solver: str | None = None
    case_end_time: float | None = None
    end_time: float | None = None
    converged_at: float | None = None
    solver_wall_seconds: float | None = None
    final_residuals: dict[str, float] = field(default_factory=dict)
    last_initial_residuals: dict[str, float] = field(default_factory=dict)
    sample_times: dict[str, float] = field(default_factory=dict)
    gate: dict[str, Any] | None = None

    @property
    def gate_ok(self) -> bool:
        """True when no gate was asked for or the convergence gate passed."""
        return self.gate is None or bool(self.gate.get("ok"))

    @property
    def steps_ok(self) -> bool:
        """True when every step succeeded and the convergence gate (if run) passed."""
        return self.failure is None and self.gate_ok

    @property
    def ended_by_residual_control(self) -> bool:
        """True when the steady solver announced convergence before the iteration cap."""
        return (
            self.converged_at is not None
            and self.case_end_time is not None
            and self.converged_at < self.case_end_time
        )


def solver_name(control_dict_text: str) -> str:
    """The ``application`` entry of a controlDict text (the first one that is not commented)."""
    text = re.sub(r"//.*", "", control_dict_text)
    match = _APPLICATION_RE.search(text)
    if match is None:
        raise CalibrationUsageError(f"no 'application' entry in the case {CONTROL_DICT}")
    return match.group(1)


def fixture_settings(fixture_dir: Path) -> tuple[float, ...]:
    """The expected bounding box from ``fixture.json``; usage errors for anything unusable."""
    path = fixture_dir / "fixture.json"
    if not path.is_file():
        raise CalibrationUsageError(f"{path} is missing (needs {{'expected_bbox': [6 numbers]}})")
    try:
        bbox = json.loads(path.read_text(encoding="utf-8"))["expected_bbox"]
        values = tuple(float(v) for v in bbox)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise CalibrationUsageError(f"{path}: cannot read 'expected_bbox' ({exc})") from exc
    if len(values) != 6 or not all(math.isfinite(v) for v in values):
        raise CalibrationUsageError(
            f"{path}: 'expected_bbox' must be 6 finite numbers [xmin, ymin, zmin, xmax, ymax, zmax]"
        )
    return values


def gate_settings(fixture_dir: Path) -> tuple[str, bool, str]:
    """``(time_dependence, periodic_outputs, dimensionality)`` from ``fixture.json``: what the
    Planner would put in the CaseSpec. The first two are required (a usage error otherwise);
    ``dimensionality`` defaults to ``"2D"``."""
    path = fixture_dir / "fixture.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CalibrationUsageError(f"{path}: cannot read the plan entries ({exc})") from exc
    dependence = data.get("time_dependence") if isinstance(data, dict) else None
    periodic = data.get("periodic_outputs") if isinstance(data, dict) else None
    if dependence not in ("steady", "transient"):
        raise CalibrationUsageError(
            f'{path}: --gate needs \'time_dependence\' ("steady" or "transient"), got '
            f"{dependence!r}"
        )
    if not isinstance(periodic, bool):
        raise CalibrationUsageError(
            f"{path}: --gate needs 'periodic_outputs' (true or false), got {periodic!r}"
        )
    dimensionality = data.get("dimensionality", "2D")
    if dimensionality not in ("2D", "axisymmetric", "3D"):
        raise CalibrationUsageError(
            f'{path}: \'dimensionality\' must be "2D", "axisymmetric" or "3D", '
            f"got {dimensionality!r}"
        )
    return dependence, periodic, dimensionality


def check_fixture(fixture_dir: Path) -> tuple[float, ...]:
    """Validate the fixture directory; return the expected bounding box."""
    if not fixture_dir.is_dir():
        raise CalibrationUsageError(f"{fixture_dir} is not a directory")
    bbox = fixture_settings(fixture_dir)
    for name in ("geometry.py", "mesh.py", "post.py"):
        if not (fixture_dir / name).is_file():
            raise CalibrationUsageError(f"{fixture_dir / name} is missing")
    if not (fixture_dir / "case").is_dir():
        raise CalibrationUsageError(f"{fixture_dir / 'case'} is missing")
    return bbox


def check_until(until: str | None) -> None:
    if until is not None and until not in UNTIL_CHOICES:
        raise CalibrationUsageError(f"--until must be one of {', '.join(UNTIL_CHOICES)}")


def _tool_exceptions() -> tuple[type[BaseException], ...]:
    """What a tool raises for unusable input or a failed tool: a failed step, not a traceback."""
    from cfdagent.errors import AgentInputError, ToolFailure
    from cfdagent.manifest import ManifestError
    from cfdagent.tools.polymesh import MeshError
    from cfdagent.tools.process import ToolNotAllowed  # a solver outside the allow-list

    return (ValueError, MeshError, ManifestError, ToolFailure, AgentInputError, ToolNotAllowed)


def _call(step: str, function: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    try:
        return function(*args, **kwargs)
    except _tool_exceptions() as exc:
        raise StepFailed(f"{step}: {exc}") from exc


def _require(ok: bool, step: str, detail: str) -> None:
    if not ok:
        raise StepFailed(f"{step}: {detail}")


def sample_times(case_dir: Path) -> dict[str, float]:
    """Latest time directory of every function object under ``postProcessing``."""
    from cfdagent.tools.post import PostProcessingError, latest_time_dir

    times: dict[str, float] = {}
    root = case_dir / SAMPLING_NAME
    for directory in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
        try:
            times[directory.name] = float(latest_time_dir(directory).name)
        except PostProcessingError:
            continue
    return times


def run_steps(
    fixture_dir: Path,
    bbox: tuple[float, ...],
    workdir: Path,
    n_procs: int,
    result: RunResult,
    gate: tuple[str, bool, str] | None = None,
    until: Until | None = None,
) -> Path | None:
    """The pipeline steps; fill ``result`` as they go, raise ``StepFailed`` on a failure.

    Return the path of ``quantities.json`` after ``post.py``, or None when ``until`` stopped the
    run earlier.
    """
    from cfdagent.manifest import MANIFEST_FILE_NAME, BoundaryManifest
    from cfdagent.tools import convergence, foam, geometry, mesh, process

    made = _call(
        "geometry script", geometry.run_geometry_script, fixture_dir / "geometry.py", workdir
    )
    _require(made.ok, "geometry script", made.tail)
    geometry_gate = _call("geometry gate", geometry.check_geometry, workdir, bbox)
    _require(geometry_gate.ok, "geometry gate", "; ".join(geometry_gate.errors))

    meshed = _call("mesh script", mesh.run_mesh_script, fixture_dir / "mesh.py", workdir)
    _require(meshed.ok, "mesh script", meshed.tail)
    case_dir = workdir / "case"
    converted = _call("gmshToFoam", mesh.convert_to_foam, workdir / "mesh.msh", case_dir)
    _require(converted.ok, "gmshToFoam", converted.tail)
    manifest = _call("boundary manifest", BoundaryManifest.from_file, workdir / MANIFEST_FILE_NAME)
    _call("patch types", mesh.apply_patch_types, case_dir, manifest)
    mesh_gate = _call("mesh gate", mesh.check_mesh, case_dir, manifest, bbox)
    result.n_cells = getattr(mesh_gate.data, "n_cells", None)
    _require(mesh_gate.ok, "mesh gate", "; ".join(mesh_gate.errors))
    if until == "mesh":
        return None

    shutil.copytree(fixture_dir / "case", case_dir, dirs_exist_ok=True)
    try:
        control_dict = (case_dir / CONTROL_DICT).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise StepFailed(f"case: cannot read {CONTROL_DICT} ({exc})") from exc
    result.solver = solver_name(control_dict)
    if until == "trial":
        trial = _call("trial run", foam.trial_run, case_dir, result.solver, steps=TRIAL_STEPS)
        if not trial.ok:
            detail = "\n".join(filter(None, [trial.summary.failure_reason, trial.tool.tail]))
            raise StepFailed(f"trial run of {result.solver}: {detail}")
        return None

    started = time.monotonic()
    solved = _call(
        result.solver,
        foam.run_solver,
        case_dir,
        result.solver,
        n_procs=n_procs,
        timeout_s=SOLVER_TIMEOUT_S,
    )
    result.solver_wall_seconds = time.monotonic() - started
    summary = solved.summary
    result.case_end_time = solved.case_end_time
    result.end_time = summary.end_time
    result.converged_at = summary.converged_at
    result.final_residuals = dict(summary.final_residuals)
    result.last_initial_residuals = dict(summary.initial_residuals)
    _require(solved.ok, result.solver, solved.tool.tail)
    if gate is not None:
        dependence, periodic, dimensionality = gate
        gated = _call(
            "convergence gate",
            convergence.check_convergence,
            case_dir,
            result.solver,
            dependence,
            periodic,
            dimensionality=dimensionality,
        )
        result.gate = {"ok": gated.ok, "errors": list(gated.errors), "report": gated.data}

    quantities_path = workdir / QUANTITIES_FILE
    quantities_path.unlink(missing_ok=True)  # a file from an earlier run in a kept directory
    post = _call(
        "post.py",
        process.run_tool,
        ["python", str(fixture_dir / "post.py"), str(case_dir), str(quantities_path)],
        cwd=workdir,
        log_path=workdir / "post.log",
    )
    _require(post.ok, "post.py", post.tail)
    _require(quantities_path.is_file(), "post.py", f"exited cleanly but wrote no {QUANTITIES_FILE}")
    result.sample_times = sample_times(case_dir)
    return quantities_path


def execute(
    body: Callable[[Path], object],
    result: RunResult,
    *,
    keep_dir: Path | None = None,
    workdir: Path | None = None,
    src_root: Path = ROOT / "src",
) -> RunResult:
    """Call ``body(work_directory)``; record its time and a ``StepFailed`` in ``result``.

    The work happens in ``workdir`` if given (the caller owns it), else in ``keep_dir`` if given
    (kept), else in a temporary directory that is removed. Scripts run in subprocesses, so
    ``PYTHONPATH`` points at ``src_root`` meanwhile.
    """
    temporary = None
    if workdir is None and keep_dir is None:
        temporary = tempfile.TemporaryDirectory(prefix="cfdagent-calibration-")
    chosen = Path(workdir or keep_dir or temporary.name)  # type: ignore[union-attr]
    chosen.mkdir(parents=True, exist_ok=True)
    result.workdir = None if temporary else chosen.resolve()

    saved_path = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = os.pathsep.join(filter(None, [str(src_root), saved_path]))
    started = time.monotonic()
    try:
        body(chosen.resolve())
    except StepFailed as exc:
        result.failure = str(exc)
    finally:
        result.wall_seconds = time.monotonic() - started
        if saved_path is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = saved_path
        if temporary is not None:
            temporary.cleanup()
    return result


def compute(
    fixture_dir: Path,
    *,
    n_procs: int = 1,
    keep_dir: Path | None = None,
    workdir: Path | None = None,
    gate: bool = False,
    until: Until | None = None,
) -> RunResult:
    """Run the steps of one fixture directory, unscored.

    A failing step does not raise: it gives a result with ``failure`` set. Raises
    ``CalibrationUsageError`` for unusable inputs.
    """
    check_until(until)
    fixture_dir = Path(fixture_dir).resolve()  # scripts run with another working directory
    bbox = check_fixture(fixture_dir)
    plan = gate_settings(fixture_dir) if gate else None
    result = RunResult(until=until)
    return execute(
        lambda work: run_steps(fixture_dir, bbox, work, n_procs, result, plan, until),
        result,
        keep_dir=keep_dir,
        workdir=workdir,
    )


def fmt(value: Any, width: int = 0) -> str:
    if value is None:
        text = "-"
    elif isinstance(value, bool):
        text = "yes" if value else "no"
    elif isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        text = str(int(value))
    elif isinstance(value, float):
        text = f"{value:.4g}" if abs(value) >= 1e-4 or value == 0 else f"{value:.3e}"
    else:
        text = str(value)
    return text.ljust(width)


def _residuals(residuals: dict[str, float]) -> str:
    return ", ".join(f"{name} {value:.2e}" for name, value in residuals.items()) or "-"


def gate_lines(gate: dict[str, Any]) -> list[str]:
    """The convergence gate as report lines: the verdict, what each check found, the errors."""
    lines = [f"convergence gate: {'PASS' if gate.get('ok') else 'FAIL'}"]
    report = gate.get("report") or {}
    for name in ("steadiness", "periodicity"):
        part = report.get(name)
        if not isinstance(part, dict):
            continue
        how = part.get("criterion") or part.get("column")
        label = f"{name} ({how})" if how else name
        lines.append(f"  {label}: {'ok' if part.get('ok') else 'not ok'}: {part.get('details')}")
    lines += [f"  gate error: {error}" for error in gate.get("errors") or []]
    return lines


def failure_lines(result: RunResult, header: str = "FAILED STEP") -> list[str]:
    if not result.failure:
        return []
    return [header, *("  " + ln for ln in result.failure.splitlines()), ""]


def summary_lines(result: RunResult) -> list[str]:
    """The run summary: cells, solver, end time, residuals, sample times, gate, wall times."""
    wall = f"wall time: total {result.wall_seconds:.1f} s"
    if result.until == "mesh":
        return [f"cells: {fmt(result.n_cells)}", "stopped after the mesh gate (--until mesh)", wall]
    if result.until == "trial":
        return [
            f"cells: {fmt(result.n_cells)}",
            f"solver: {fmt(result.solver)}",
            f"stopped after the trial run ({TRIAL_STEPS} serial steps, --until trial)",
            wall,
        ]
    iterations = result.end_time if result.converged_at is None else result.converged_at
    return [
        f"cells: {fmt(result.n_cells)}",
        f"solver: {fmt(result.solver)}",
        f"end time / iterations: {fmt(iterations)} (cap: endTime {fmt(result.case_end_time)})",
        f"residualControl ended the run: {fmt(result.ended_by_residual_control)}",
        f"last initial residuals: {_residuals(result.last_initial_residuals)}",
        f"last final residuals: {_residuals(result.final_residuals)}",
        f"post-processing sample times: {fmt(result.sample_times)}",
        *(gate_lines(result.gate) if result.gate is not None else []),
        f"{wall}, solver {fmt(result.solver_wall_seconds)} s",
    ]


def format_report(result: RunResult) -> str:
    """The run summary of an unscored run as text."""
    verdict = "steps completed" if result.steps_ok else "steps failed"
    return "\n".join(
        [
            *failure_lines(result),
            *summary_lines(result),
            f"result: not scored (compute only; {verdict})",
        ]
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("fixture_dir", type=Path, help="fixture directory")
    parser.add_argument("--n-procs", type=int, default=1, help="MPI ranks, 1 to 4 (default 1)")
    parser.add_argument("--keep", type=Path, metavar="DIR", help="work in DIR and keep it")
    parser.add_argument(
        "--gate",
        action="store_true",
        help="also run the Solver Runner convergence gate (needs time_dependence and "
        "periodic_outputs in fixture.json)",
    )
    parser.add_argument(
        "--until",
        choices=UNTIL_CHOICES,
        help="stop after the mesh gate (mesh) or after a three-step serial trial run (trial)",
    )
    args = parser.parse_args(argv)
    try:
        if not 1 <= args.n_procs <= 4:
            raise CalibrationUsageError("--n-procs must be from 1 to 4")
        result = compute(
            args.fixture_dir,
            n_procs=args.n_procs,
            keep_dir=args.keep,
            gate=args.gate,
            until=args.until,
        )
    except CalibrationUsageError as exc:
        print(f"usage error: {exc}", file=sys.stderr)
        return 2
    print(format_report(result))
    if result.workdir is not None:
        print(f"work directory kept: {result.workdir}")
    return 0 if result.steps_ok else 1


if __name__ == "__main__":
    sys.exit(main())
