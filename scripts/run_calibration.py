"""Run a hand-written benchmark solution through the toolchain and score it.

Usage, inside the Docker image (from the repository root, bind-mounted at /work):

    python scripts/run_calibration.py tests/fixtures/handwritten/cavity_re1000 \\
        --benchmark cavity-re1000 [--n-procs N] [--keep DIR] [--gate] [--allow-generality]

Two more modes (M4 plan, Task 1):

    python scripts/run_calibration.py <fixture_dir> [--until mesh|trial] [--n-procs N] \\
        [--keep DIR] [--gate]
    python scripts/run_calibration.py --score QUANTITIES_JSON --benchmark <id> [--allow-generality]

Without ``--benchmark`` the run is compute-only: the steps of ``scripts/calibration_steps.py`` run
unscored, the benchmark registry is never loaded and ``cfdagent.bench`` is never imported;
``quantities.json`` stays in the work directory (kept with ``--keep``) and the report says
"not scored". ``--until mesh`` stops after the mesh gate, ``--until trial`` after a three-step
serial trial run of the copied case; both are compute-only. ``--score`` scores an existing
``quantities.json`` against a benchmark without computing anything; the report names the file and
its SHA-256.

A benchmark of the generality set is known only with ``--allow-generality`` (design 9.1): without
it the set is not even opened.

The fixture directory holds ``geometry.py``, ``mesh.py``, ``case/`` (the OpenFOAM dictionaries),
``post.py`` and ``fixture.json`` (``{"expected_bbox": [xmin, ymin, zmin, xmax, ymax, zmax]}``,
which the geometry and mesh gates need). The steps are the ones the pipeline stages use, through
``cfdagent.tools``: geometry, geometry gate, mesh, conversion to OpenFOAM, patch types, mesh gate,
copy of ``case/``, solver (named by ``application`` in the case ``controlDict``), ``post.py``,
then the deterministic Scorer against ``benchmarks/<id>``. Everything happens in a temporary
directory that is removed afterwards unless ``--keep DIR`` is given; nothing is written into the
repository.

With ``--gate`` the solved case is also judged by the Solver Runner's convergence gate
(``cfdagent.tools.convergence``, ADR-0006): steadiness for a steady plan, periodicity for a plan
with periodic outputs. ``fixture.json`` then also needs ``time_dependence`` ("steady" or
"transient") and ``periodic_outputs`` (true or false), the entries of the CaseSpec that the
gate reads, and optionally ``dimensionality`` ("2D" by default; "axisymmetric" leaves the swirl
residual of a wedge out of the steadiness check). A failed gate does not stop the run: the
Scorer still runs, and the report shows both.

The report lists, per criterion, the value, the reference, the error, the threshold and the
verdict. For a profile criterion value and reference are taken at the position of the largest
error (``at``). It also gives cells, solver, the end time or iteration count, whether
``residualControl`` ended a steady run, the last residuals and the wall times.

Exit status: 0 only if every step succeeded, every criterion passed and (with ``--gate``) the
convergence gate passed; 1 otherwise; 2 for a usage error (missing fixture directory or
``fixture.json``, unknown benchmark, ``--gate`` without the plan entries in ``fixture.json``).
Compute-only: 0 when every step succeeded and (with ``--gate``) the gate passed. Score-only: 0
when every criterion passed; 1 when one failed or the file is unusable (with the reason).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
# Import the cfdagent checked out next to this script, not a copy installed in the image (which is
# stale when the image was not rebuilt); pytest does the same through ``pythonpath = ["src"]``.
sys.path.insert(0, str(REPO_ROOT / "src"))
_SCRIPTS = str(Path(__file__).resolve().parent)
if _SCRIPTS not in sys.path:
    sys.path.append(_SCRIPTS)  # appended: the checked-out src/ stays first

import calibration_steps as steps  # noqa: E402  (needs the path set above)

CalibrationUsageError = steps.CalibrationUsageError
_StepFailed = steps.StepFailed
solver_name = steps.solver_name
_fixture_settings = steps.fixture_settings
_gate_settings = steps.gate_settings
_fmt = steps.fmt
_gate_lines = steps.gate_lines


@dataclass(kw_only=True)
class CalibrationResult(steps.RunResult):
    """The outcome of one calibration run, or of scoring a ``quantities.json`` (``--score``).

    ``criteria``: one dict per criterion with ``quantity``, ``passed``, ``error``, ``threshold``,
    ``reason`` and, when they could be found, ``at`` / ``value`` / ``reference`` (position of the
    largest error of a profile with the simulated and the reference value there). ``failure`` is
    set when a step did not succeed (or the scored file is unusable); then ``criteria`` is empty
    and ``passed`` is False. ``scored`` is False for a compute-only run (no benchmark): then
    ``criteria`` is empty and ``passed`` means nothing. ``quantities_file`` and
    ``quantities_sha256`` are set by score-only mode, which has no run data.
    """

    passed: bool = False
    criteria: list[dict[str, Any]] = field(default_factory=list)
    scored: bool = True
    quantities_file: Path | None = None
    quantities_sha256: str | None = None


def _read_reference(path: Path) -> tuple[list[float], list[float]]:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = [row for row in csv.reader(handle) if row][1:]  # header is x,value
    return [float(r[0]) for r in rows], [float(r[1]) for r in rows]


def profile_detail(profile: dict, reference_file: Path, normalise_by: float | None) -> dict | None:
    """Where a simulated profile differs most from its reference: ``at``, ``value``, ``reference``.

    Same comparison as the Scorer (the simulated profile linearly interpolated onto the reference
    abscissae); ``value`` is the interpolated simulated value at that position. None when the data
    cannot be read; the Scorer then reports the reason itself.
    """
    import numpy as np

    try:
        ref_x, ref_v = _read_reference(reference_file)
        sim_x = np.asarray(profile["x"], dtype=float)
        sim_v = np.asarray(profile["value"], dtype=float)
        order = np.argsort(sim_x, kind="stable")
        interpolated = np.interp(ref_x, sim_x[order], sim_v[order])
        difference = np.abs(interpolated - np.asarray(ref_v)) / (normalise_by or 1.0)
        worst = int(np.argmax(difference))
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None
    return {
        "at": float(ref_x[worst]),
        "value": float(interpolated[worst]),
        "reference": float(ref_v[worst]),
    }


def _criterion_rows(benchmark, score_result, quantities) -> list[dict[str, Any]]:
    rows = []
    for criterion, scored in zip(benchmark.criteria, score_result.criteria, strict=True):
        row: dict[str, Any] = {
            "quantity": scored.quantity,
            "passed": scored.passed,
            "error": scored.error,
            "threshold": scored.threshold,
            "reason": scored.reason,
        }
        value = quantities.get(criterion.quantity)
        if criterion.kind == "profile" and isinstance(value, dict):
            reference_file = benchmark.root / str(criterion.reference_file)
            row.update(profile_detail(value, reference_file, criterion.normalise_by) or {})
        elif criterion.kind == "scalar" and isinstance(value, int | float):
            row["value"] = float(value)
            if criterion.reference_value is not None:
                row["reference"] = criterion.reference_value
            elif criterion.reference_range is not None:
                low, high = criterion.reference_range
                row["reference"] = f"{low:g}..{high:g}"
        rows.append(row)
    return rows


def _load_benchmark(benchmark_id: str, repo_root: Path, allow_generality: bool = False):
    """The benchmark ``benchmark_id`` from the registry; usage errors for an unknown id."""
    from cfdagent.bench.registry import RegistryError, load_registry

    try:
        registry = load_registry(repo_root / "benchmarks", include_generality=allow_generality)
    except RegistryError as exc:
        raise CalibrationUsageError(f"cannot load the benchmarks: {exc}") from exc
    if benchmark_id not in registry:
        # The ids of the generality set are never listed (design 9.1).
        known = sorted(name for name, b in registry.items() if b.task_set == "development")
        raise CalibrationUsageError(
            f"unknown benchmark {benchmark_id!r}; known: {', '.join(known)}"
        )
    return registry[benchmark_id]


def _check_inputs(
    fixture_dir: Path, benchmark_id: str | None, repo_root: Path, allow_generality: bool = False
):
    """Validate the arguments; return ``(benchmark, expected_bbox)``.

    Without a benchmark id (compute-only) the registry is never loaded and the benchmark is None.
    """
    if not fixture_dir.is_dir():
        raise CalibrationUsageError(f"{fixture_dir} is not a directory")
    benchmark = None
    if benchmark_id is not None:
        benchmark = _load_benchmark(benchmark_id, repo_root, allow_generality)
    return benchmark, steps.check_fixture(fixture_dir)


def _score_into(result: CalibrationResult, benchmark, quantities: dict) -> None:
    from cfdagent.bench.scoring import score

    scored = score(benchmark, quantities)
    result.criteria = _criterion_rows(benchmark, scored, quantities)
    result.passed = scored.passed


def _parse_quantities(path: Path, data: bytes) -> dict:
    """The JSON object in ``data`` (read from ``path``); ``_StepFailed`` if it is not one."""
    try:
        quantities = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise _StepFailed(f"{path}: not a JSON file ({exc})") from exc
    if not isinstance(quantities, dict):
        raise _StepFailed(f"{path}: must hold a JSON object, got {type(quantities).__name__}")
    return quantities


def _run_steps(
    fixture_dir: Path,
    benchmark,
    bbox,
    workdir: Path,
    n_procs: int,
    result: CalibrationResult,
    gate_settings: tuple[str, bool, str] | None = None,
    until: steps.Until | None = None,
) -> None:
    """The pipeline steps, then the Scorer when there is a benchmark; fills ``result``, raises
    ``_StepFailed`` on a failure."""
    quantities_path = steps.run_steps(
        fixture_dir, bbox, workdir, n_procs, result, gate_settings, until
    )
    if benchmark is None or quantities_path is None:
        return
    try:
        data = quantities_path.read_bytes()
    except OSError as exc:
        raise _StepFailed(f"post.py: cannot read {quantities_path} ({exc})") from exc
    _score_into(result, benchmark, _parse_quantities(quantities_path, data))


def calibrate(
    fixture_dir: Path,
    benchmark_id: str | None,
    *,
    n_procs: int = 1,
    keep_dir: Path | None = None,
    workdir: Path | None = None,
    repo_root: Path = REPO_ROOT,
    gate: bool = False,
    allow_generality: bool = False,
    until: steps.Until | None = None,
) -> CalibrationResult:
    """Run one hand-written solution and score it.

    ``benchmark_id=None`` is compute-only: the registry is never loaded, every step runs, the
    Scorer is never called and ``result.scored`` is False. ``until="mesh"`` stops after the mesh
    gate, ``until="trial"`` after a three-step serial trial run of the copied case; both need
    ``benchmark_id=None``.

    With ``gate`` the solved case is also judged by the convergence gate (``result.gate``); the
    plan entries it needs come from ``fixture.json`` (``CalibrationUsageError`` if missing; with
    ``until`` they are checked, but the gate does not run).

    The work happens in ``workdir`` if given (the caller owns it), else in ``keep_dir`` if given
    (kept), else in a temporary directory that is removed. A failing step does not raise: it gives
    a result with ``failure`` set. Raises ``CalibrationUsageError`` for unusable inputs.
    """
    steps.check_until(until)
    if until is not None and benchmark_id is not None:
        raise CalibrationUsageError("--until runs the steps unscored; leave out --benchmark")
    fixture_dir = Path(fixture_dir).resolve()  # scripts run with another working directory
    benchmark, bbox = _check_inputs(fixture_dir, benchmark_id, Path(repo_root), allow_generality)
    gate_settings = _gate_settings(fixture_dir) if gate else None
    result = CalibrationResult(scored=benchmark is not None, until=until)
    steps.execute(
        lambda work: _run_steps(
            fixture_dir, benchmark, bbox, work, n_procs, result, gate_settings, until=until
        ),
        result,
        keep_dir=keep_dir,
        workdir=workdir,
        src_root=Path(repo_root) / "src",
    )
    if result.failure is not None:
        result.passed, result.criteria = False, []
    return result


def score_quantities(
    quantities_path: Path,
    benchmark_id: str,
    *,
    repo_root: Path = REPO_ROOT,
    allow_generality: bool = False,
) -> CalibrationResult:
    """Score an existing ``quantities.json`` against a benchmark, without computing anything.

    The result has the criteria, the file's path and SHA-256, and no run data. An unusable file
    (missing, unreadable, not a JSON object) gives a result with ``failure`` set. Raises
    ``CalibrationUsageError`` for an unknown benchmark.
    """
    benchmark = _load_benchmark(benchmark_id, Path(repo_root), allow_generality)
    path = Path(quantities_path).resolve()
    result = CalibrationResult(scored=True, quantities_file=path)
    try:
        data = path.read_bytes()
    except OSError as exc:
        result.failure = f"{path}: cannot read the file ({exc.strerror or exc})"
        return result
    result.quantities_sha256 = hashlib.sha256(data).hexdigest()
    try:
        quantities = _parse_quantities(path, data)
    except _StepFailed as exc:
        result.failure = str(exc)
        return result
    _score_into(result, benchmark, quantities)
    return result


def _criteria_lines(result: CalibrationResult) -> list[str]:
    """The criteria table, a note on profile columns and the reason of every failed criterion."""
    headers = ("criterion", "at", "value", "reference", "error", "threshold", "pass")
    keys = ("quantity", "at", "value", "reference", "error", "threshold", "passed")
    rows = [[_fmt(c.get(k)) for k in keys] for c in result.criteria]
    if not rows:
        return []
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    lines = ["  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)).rstrip()]
    lines += ["  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip() for r in rows]
    lines.append(
        "(profile criteria: 'at' is the position of the largest error; value and reference "
        "are the simulated and the reference value there)"
    )
    lines += [f"{c['quantity']}: {c.get('reason')}" for c in result.criteria if not c["passed"]]
    lines.append("")
    return lines


def format_report(result: CalibrationResult) -> str:
    """The table and the run summary as text.

    Compute-only: the run summary of ``calibration_steps`` ("not scored"). Score-only: the scored
    file and its SHA-256, then the table; no run summary.
    """
    if not result.scored:
        return steps.format_report(result)
    verdict = f"result: {'PASS' if result.passed else 'FAIL'}"
    if result.quantities_file is not None:
        return "\n".join(
            [
                f"scored file: {result.quantities_file}",
                f"sha256: {_fmt(result.quantities_sha256)}",
                "",
                *steps.failure_lines(result, "FAILED: the quantities file is unusable"),
                *_criteria_lines(result),
                verdict,
            ]
        )
    return "\n".join(
        [
            *steps.failure_lines(result),
            *_criteria_lines(result),
            *steps.summary_lines(result),
            verdict,
        ]
    )


def _check_score_arguments(args: argparse.Namespace) -> None:
    if args.benchmark is None:
        raise CalibrationUsageError("--score needs --benchmark")
    for given, option in (
        (args.fixture_dir is not None, "a fixture directory"),
        (args.until is not None, "--until"),
        (args.keep is not None, "--keep"),
        (args.gate, "--gate"),
        (args.n_procs is not None, "--n-procs"),
    ):
        if given:
            raise CalibrationUsageError(f"--score computes nothing; leave out {option}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("fixture_dir", type=Path, nargs="?", help="hand-written solution directory")
    parser.add_argument(
        "--benchmark", help="benchmark id, e.g. cavity-re1000 (leave out to compute only)"
    )
    parser.add_argument("--n-procs", type=int, help="MPI ranks, 1 to 4 (default 1)")
    parser.add_argument("--keep", type=Path, metavar="DIR", help="work in DIR and keep it")
    parser.add_argument(
        "--gate",
        action="store_true",
        help="also run the Solver Runner convergence gate (needs time_dependence and "
        "periodic_outputs in fixture.json)",
    )
    parser.add_argument(
        "--allow-generality",
        action="store_true",
        help="also know the generality set (its calibration before the frozen M3 runs)",
    )
    parser.add_argument(
        "--until",
        choices=steps.UNTIL_CHOICES,
        help="compute only, and stop after the mesh gate (mesh) or after a three-step serial "
        "trial run (trial); not with --benchmark",
    )
    parser.add_argument(
        "--score",
        type=Path,
        metavar="QUANTITIES_JSON",
        help="score this quantities.json against --benchmark without computing",
    )
    args = parser.parse_args(argv)
    try:
        if args.score is not None:
            _check_score_arguments(args)
            scored = score_quantities(
                args.score,
                args.benchmark,
                repo_root=REPO_ROOT,
                allow_generality=args.allow_generality,
            )
            print(format_report(scored))
            return 0 if scored.passed else 1
        if args.fixture_dir is None:
            raise CalibrationUsageError("give a fixture directory, or --score QUANTITIES_JSON")
        if args.until is not None and args.benchmark is not None:
            raise CalibrationUsageError("--until runs the steps unscored; leave out --benchmark")
        if args.allow_generality and args.benchmark is None:
            raise CalibrationUsageError("--allow-generality needs --benchmark")
        n_procs = 1 if args.n_procs is None else args.n_procs
        if not 1 <= n_procs <= 4:
            raise CalibrationUsageError("--n-procs must be from 1 to 4")
        result = calibrate(
            args.fixture_dir,
            args.benchmark,
            n_procs=n_procs,
            keep_dir=args.keep,
            gate=args.gate,
            allow_generality=args.allow_generality,
            until=args.until,
        )
    except CalibrationUsageError as exc:
        print(f"usage error: {exc}", file=sys.stderr)
        return 2
    print(format_report(result))
    if result.workdir is not None:
        print(f"work directory kept: {result.workdir}")
    if not result.scored:
        return 0 if result.steps_ok else 1
    return 0 if result.passed and result.gate_ok else 1


if __name__ == "__main__":
    sys.exit(main())
