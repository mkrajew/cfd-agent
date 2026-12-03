"""scripts/run_calibration.py: table, exit status, usage errors and solver-name extraction.

No Docker and no toolchain: the run itself is replaced by a fake ``calibrate``.
"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "run_calibration.py"


def load():
    spec = importlib.util.spec_from_file_location("run_calibration", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_calibration"] = module
    spec.loader.exec_module(module)
    return module


rc = load()

PASSING = {
    "quantity": "u_profile",
    "passed": True,
    "error": 0.0123,
    "threshold": 0.05,
    "reason": "within threshold",
    "at": 0.9766,
    "value": 0.6401,
    "reference": 0.6593,
}
FAILING = {
    "quantity": "v_profile",
    "passed": False,
    "error": 0.0712,
    "threshold": 0.05,
    "reason": "exceeds threshold",
    "at": 0.1,
    "value": -0.2,
    "reference": -0.27,
}


def result(*criteria, failure=None, **extra):
    return rc.CalibrationResult(
        passed=bool(criteria) and all(c["passed"] for c in criteria) and failure is None,
        criteria=list(criteria),
        wall_seconds=12.5,
        failure=failure,
        **extra,
    )


@pytest.fixture
def fixture_dir(tmp_path):
    directory = tmp_path / "fixture"
    directory.mkdir()
    (directory / "fixture.json").write_text(json.dumps({"expected_bbox": [0, 0, 0, 1, 1, 0.1]}))
    return directory


def test_solver_name_is_read_from_the_application_entry():
    text = "FoamFile { }\n// application icoFoam;\napplication     simpleFoam;  // steady\n"
    assert rc.solver_name(text) == "simpleFoam"


def test_solver_name_missing_is_an_error():
    with pytest.raises(rc.CalibrationUsageError, match="application"):
        rc.solver_name("FoamFile { }\nendTime 10;\n")


def test_report_has_one_row_per_criterion_with_all_columns():
    text = rc.format_report(
        result(
            PASSING,
            FAILING,
            n_cells=4096,
            solver="simpleFoam",
            case_end_time=5000.0,
            end_time=812.0,
            converged_at=812.0,
            solver_wall_seconds=30.2,
        )
    )
    for column in ("criterion", "value", "reference", "error", "threshold", "pass"):
        assert column in text
    row_u = next(line for line in text.splitlines() if "u_profile" in line)
    assert "0.0123" in row_u and "0.05" in row_u and "yes" in row_u.lower()
    assert "0.6401" in row_u and "0.6593" in row_u and "0.9766" in row_u
    row_v = next(line for line in text.splitlines() if "v_profile" in line)
    assert "no" in row_v.lower().split()[-1]
    assert "4096" in text and "simpleFoam" in text
    assert "residualControl" in text  # states whether residualControl ended the run
    assert "812" in text and "12.5" in text and "30.2" in text


def test_report_without_value_columns_says_so():
    bare = {"quantity": "q", "passed": True, "error": 0.01, "threshold": 0.05, "reason": "ok"}
    row = next(ln for ln in rc.format_report(result(bare)).splitlines() if ln.startswith("q "))
    cells = row.split()  # quantity, at, value, reference, error, threshold, pass
    assert cells[1:4] == ["-", "-", "-"]


def test_report_prints_the_reason_of_every_failed_criterion():
    odd = dict(FAILING, quantity="w_profile", reason="sim_x contains duplicate x values")
    text = rc.format_report(result(PASSING, FAILING, odd))
    assert "v_profile: exceeds threshold" in text
    assert "w_profile: sim_x contains duplicate x values" in text
    assert "u_profile: within threshold" not in text  # passing criteria need no explanation


def test_integer_valued_numbers_print_as_integers():
    assert rc._fmt(20000.0) == "20000"
    assert rc._fmt(0.5) == "0.5"


def test_report_shows_the_failed_step():
    text = rc.format_report(result(failure="solver: floating point exception"))
    assert "floating point exception" in text
    assert "FAILED" in text


def test_residual_control_ended_the_run_only_below_the_cap():
    assert result(PASSING, case_end_time=5000.0, converged_at=812.0).ended_by_residual_control
    assert not result(PASSING, case_end_time=5000.0, converged_at=None).ended_by_residual_control
    assert not result(PASSING, case_end_time=5000.0, converged_at=5000.0).ended_by_residual_control


@pytest.fixture
def fake_calibrate(monkeypatch):
    calls = []

    def install(outcome):
        def fake(fixture, benchmark_id, **kwargs):
            calls.append((fixture, benchmark_id, kwargs))
            return outcome

        monkeypatch.setattr(rc, "calibrate", fake)
        return calls

    return install


def test_exit_code_is_zero_only_when_every_criterion_passes(fixture_dir, fake_calibrate, capsys):
    calls = fake_calibrate(result(PASSING, PASSING))
    assert rc.main([str(fixture_dir), "--benchmark", "cavity-re100", "--n-procs", "2"]) == 0
    assert calls[0][2]["n_procs"] == 2
    assert "u_profile" in capsys.readouterr().out


def test_exit_code_is_one_when_a_criterion_fails(fixture_dir, fake_calibrate):
    fake_calibrate(result(PASSING, FAILING))
    assert rc.main([str(fixture_dir), "--benchmark", "cavity-re100"]) == 1


def test_exit_code_is_one_when_a_step_failed(fixture_dir, fake_calibrate):
    fake_calibrate(result(failure="mesh: gate failed"))
    assert rc.main([str(fixture_dir), "--benchmark", "cavity-re100"]) == 1


def fake_repository(tmp_path) -> Path:
    """A repository root with one development and one made-up generality benchmark."""
    for name, base in (
        ("demo-dev", tmp_path / "benchmarks"),
        ("demo-hidden", tmp_path / "benchmarks" / "generality"),
    ):
        directory = base / name
        directory.mkdir(parents=True)
        (directory / "task.md").write_text("# A demo task\n", encoding="utf-8")
        (directory / "benchmark.toml").write_text(
            f'id = "{name}"\nfamily = "demo"\ntask_file = "task.md"\ncitation = "Demo (1999)"\n\n'
            '[[criteria]]\nquantity = "q"\nkind = "scalar"\nmetric = "in_range"\n'
            "reference_range = [0.0, 1.0]\n",
            encoding="utf-8",
        )
    return tmp_path


def test_calibration_needs_allow_generality_for_a_generality_id(tmp_path, fixture_dir, monkeypatch):
    root = fake_repository(tmp_path)
    for name in ("geometry.py", "mesh.py", "post.py"):
        (fixture_dir / name).write_text("")
    (fixture_dir / "case").mkdir()
    scored = []

    def steps(directory, benchmark, *args, **kwargs):
        scored.append((benchmark.id, benchmark.task_set))

    monkeypatch.setattr(rc, "_run_steps", steps)
    with pytest.raises(rc.CalibrationUsageError, match="unknown benchmark 'demo-hidden'") as no:
        rc.calibrate(fixture_dir, "demo-hidden", repo_root=root)
    assert str(no.value).endswith("known: demo-dev")
    assert scored == []

    rc.calibrate(fixture_dir, "demo-hidden", repo_root=root, allow_generality=True)
    rc.calibrate(fixture_dir, "demo-dev", repo_root=root, allow_generality=True)
    assert scored == [("demo-hidden", "generality"), ("demo-dev", "development")]


def test_an_unknown_id_never_lists_the_generality_ids(tmp_path, fixture_dir):
    root = fake_repository(tmp_path)
    with pytest.raises(rc.CalibrationUsageError, match="unknown benchmark 'nope'") as no:
        rc.calibrate(fixture_dir, "nope", repo_root=root, allow_generality=True)
    assert "demo-dev" in str(no.value) and "demo-hidden" not in str(no.value)


def test_the_allow_generality_option_is_passed_to_calibrate(fixture_dir, fake_calibrate):
    calls = fake_calibrate(result(PASSING))
    rc.main([str(fixture_dir), "--benchmark", "cavity-re100"])
    rc.main([str(fixture_dir), "--benchmark", "cavity-re100", "--allow-generality"])
    assert [call[2]["allow_generality"] for call in calls] == [False, True]


def test_missing_fixture_directory_is_a_usage_error(tmp_path, capsys):
    assert rc.main([str(tmp_path / "nope"), "--benchmark", "cavity-re100"]) == 2
    assert "not a directory" in capsys.readouterr().err


def test_unknown_benchmark_is_a_usage_error(fixture_dir, capsys):
    assert rc.main([str(fixture_dir), "--benchmark", "no-such-case"]) == 2
    err = capsys.readouterr().err
    assert "no-such-case" in err and "cavity-re100" in err  # lists the known ids


def test_missing_fixture_json_is_a_usage_error(tmp_path, capsys):
    bare = tmp_path / "bare"
    bare.mkdir()
    assert rc.main([str(bare), "--benchmark", "cavity-re100"]) == 2
    assert "fixture.json" in capsys.readouterr().err


def test_fixture_json_without_a_valid_bbox_is_a_usage_error(tmp_path, capsys):
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "fixture.json").write_text(json.dumps({"expected_bbox": [0, 1]}))
    assert rc.main([str(bad), "--benchmark", "cavity-re100"]) == 2
    assert "expected_bbox" in capsys.readouterr().err


def test_profile_detail_locates_the_largest_error(tmp_path):
    reference = tmp_path / "ref.csv"
    reference.write_text("x,value\n0,0\n0.5,1\n1,0\n")
    detail = rc.profile_detail(
        {"x": [0.0, 0.5, 1.0], "value": [0.0, 0.75, 0.0]}, reference, normalise_by=1.0
    )
    assert detail == {"at": 0.5, "value": 0.75, "reference": 1.0}


def test_script_puts_the_repository_src_first_on_sys_path():
    """A stale installed ``cfdagent`` must not win over the checkout next to the script."""
    stale = Path(__file__).parent / "_not_a_package"  # never imported: only the name matters
    code = "\n".join(
        [
            "import importlib.util, sys",
            f"sys.path.insert(0, {str(stale)!r})",
            f"spec = importlib.util.spec_from_file_location('rc', {str(SCRIPT)!r})",
            "module = importlib.util.module_from_spec(spec)",
            "sys.modules['rc'] = module",
            "spec.loader.exec_module(module)",
            "import cfdagent",
            "print(sys.path[0]); print(cfdagent.__file__)",
        ]
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    assert Path(out[0]) == REPO / "src"
    assert (REPO / "src") in Path(out[1]).parents


def load_post():
    path = REPO / "tests" / "fixtures" / "handwritten" / "cavity_re1000" / "post.py"
    spec = importlib.util.spec_from_file_location("cavity_post", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_sample(case_dir, rows):
    """A raw ``sets`` file with columns y, Ux, Uy, Uz at time directory 20000."""
    sample_dir = case_dir / "postProcessing" / "centrelines" / "20000"
    sample_dir.mkdir(parents=True)
    text = "".join(f"{y} {ux} 0 0" + "\n" for y, ux in rows)
    (sample_dir / "verticalCentreline_U.xy").write_text("# y Ux Uy Uz" + "\n" + text)


def test_fixture_post_drops_exact_duplicate_rows_of_a_parallel_sample(tmp_path):
    """A point on a processor interface is written by both ranks; the profile keeps it once."""
    write_sample(tmp_path, [(0, 0), (0.5, 0.25), (0.5, 0.25), (1, 1)])
    profile = load_post().centreline_profile(tmp_path, "verticalCentreline", "y", "Ux")
    assert profile["x"] == [0.0, 0.5, 1.0]
    assert profile["value"] == [0.0, 0.25, 1.0]


def test_fixture_post_keeps_rows_with_equal_position_but_different_value(tmp_path):
    """Only exact duplicates go: a real disagreement must still reach the Scorer."""
    write_sample(tmp_path, [(0, 0), (0.5, 0.1), (0.5, 0.2)])
    profile = load_post().centreline_profile(tmp_path, "verticalCentreline", "y", "Ux")
    assert profile["x"] == [0.0, 0.5, 0.5]


# ------------------------------------------------------------------ --gate (ADR-0006, Task 12)

GATE_PASS = {
    "ok": True,
    "errors": [],
    "report": {
        "steadiness": {"ok": True, "criterion": "residual_control", "details": "stopped at 812"},
        "periodicity": None,
    },
}
GATE_FAIL = {
    "ok": False,
    "errors": ["steady state not reached: the drift of Cd is 4e-3"],
    "report": {
        "steadiness": {"ok": False, "criterion": "none", "details": "the drift of Cd is 4e-3"},
        "periodicity": None,
    },
}


def gated(outcome, gate):
    outcome.gate = gate
    return outcome


def test_gate_option_is_passed_to_calibrate(fixture_dir, fake_calibrate):
    calls = fake_calibrate(gated(result(PASSING), GATE_PASS))
    assert rc.main([str(fixture_dir), "--benchmark", "cavity-re100", "--gate"]) == 0
    assert calls[0][2]["gate"] is True
    fake_calibrate(result(PASSING))
    assert rc.main([str(fixture_dir), "--benchmark", "cavity-re100"]) == 0  # not asked: not run


def test_the_gate_is_off_by_default(fixture_dir, fake_calibrate):
    calls = fake_calibrate(result(PASSING))
    rc.main([str(fixture_dir), "--benchmark", "cavity-re100"])
    assert calls[0][2]["gate"] is False


def test_exit_code_is_one_when_the_gate_fails_although_the_scorer_passes(
    fixture_dir, fake_calibrate
):
    fake_calibrate(gated(result(PASSING), GATE_FAIL))
    assert rc.main([str(fixture_dir), "--benchmark", "cavity-re100", "--gate"]) == 1


def test_report_states_the_gate_verdict_and_what_it_found():
    passed = rc.format_report(gated(result(PASSING), GATE_PASS))
    assert "convergence gate: PASS" in passed and "residual_control" in passed
    failed = rc.format_report(gated(result(PASSING), GATE_FAIL))
    assert "convergence gate: FAIL" in failed and "drift of Cd" in failed
    assert "convergence gate" not in rc.format_report(result(PASSING))  # not requested


def test_gate_settings_are_read_from_fixture_json(tmp_path):
    (tmp_path / "fixture.json").write_text(
        json.dumps(
            {"expected_bbox": [0] * 6, "time_dependence": "steady", "periodic_outputs": False}
        )
    )
    assert rc._gate_settings(tmp_path) == ("steady", False, "2D")
    (tmp_path / "fixture.json").write_text(
        json.dumps(
            {"expected_bbox": [0] * 6, "time_dependence": "transient", "periodic_outputs": True}
        )
    )
    assert rc._gate_settings(tmp_path) == ("transient", True, "2D")


@pytest.mark.parametrize(
    "settings",
    [
        {},
        {"time_dependence": "steady"},
        {"periodic_outputs": False},
        {"time_dependence": "sometimes", "periodic_outputs": False},
        {"time_dependence": "steady", "periodic_outputs": "no"},
    ],
)
def test_gate_settings_are_required_and_checked(tmp_path, settings):
    (tmp_path / "fixture.json").write_text(json.dumps({"expected_bbox": [0] * 6, **settings}))
    with pytest.raises(rc.CalibrationUsageError, match="time_dependence|periodic_outputs"):
        rc._gate_settings(tmp_path)


def test_gate_without_plan_settings_is_a_usage_error(fixture_dir, capsys):
    for name in ("geometry.py", "mesh.py", "post.py"):
        (fixture_dir / name).write_text("")
    (fixture_dir / "case").mkdir()
    code = rc.main([str(fixture_dir), "--benchmark", "cavity-re100", "--gate"])
    assert code == 2
    assert "time_dependence" in capsys.readouterr().err


def test_gate_dimensionality_is_optional_and_checked(tmp_path):
    base = {"expected_bbox": [0] * 6, "time_dependence": "steady", "periodic_outputs": False}
    (tmp_path / "fixture.json").write_text(json.dumps({**base, "dimensionality": "axisymmetric"}))
    assert rc._gate_settings(tmp_path) == ("steady", False, "axisymmetric")
    (tmp_path / "fixture.json").write_text(json.dumps({**base, "dimensionality": "flat"}))
    with pytest.raises(rc.CalibrationUsageError, match="dimensionality"):
        rc._gate_settings(tmp_path)


# ------------------------------------- compute-only, --until and score-only (M4 plan, Task 1)

STEPS_SCRIPT = REPO / "scripts" / "calibration_steps.py"
FORBIDDEN_MODULE = REPO / "scripts" / "m4" / "forbidden_strings.py"


def load_forbidden_strings():
    spec = importlib.util.spec_from_file_location("forbidden_strings", FORBIDDEN_MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.FORBIDDEN_STRINGS


def full_fixture(directory: Path, **plan) -> Path:
    """A fixture directory with every entry the input checks need (contents never run)."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "fixture.json").write_text(
        json.dumps({"expected_bbox": [0, 0, 0, 1, 1, 0.1], **plan}), encoding="utf-8"
    )
    for name in ("geometry.py", "mesh.py", "post.py"):
        (directory / name).write_text("", encoding="utf-8")
    system = directory / "case" / "system"
    system.mkdir(parents=True)
    (system / "controlDict").write_text("application simpleFoam;\n", encoding="utf-8")
    return directory


@pytest.fixture
def full_fixture_dir(tmp_path):
    return full_fixture(tmp_path / "fixture", time_dependence="steady", periodic_outputs=False)


class FakeSteps:
    """Stands in for the cfdagent tools; records what ran, raises where asked."""

    def __init__(self):
        self.solver_calls = 0
        self.post_calls = 0
        self.trial_calls = []
        self.gate_calls = 0
        self.raises = {}
        self.post_writes = True  # False: post.py exits 0 without writing quantities.json
        self.gate_passes = True

    def raise_in(self, name, exc):
        self.raises[name] = exc

    def check(self, name):
        if name in self.raises:
            raise self.raises[name]


def _tool(ok=True, tail=""):
    from types import SimpleNamespace

    return SimpleNamespace(ok=ok, tail=tail)


@pytest.fixture
def fake_steps(monkeypatch):
    from types import SimpleNamespace

    import cfdagent.manifest
    import cfdagent.tools.convergence
    import cfdagent.tools.foam
    import cfdagent.tools.geometry
    import cfdagent.tools.mesh
    import cfdagent.tools.process

    fake = FakeSteps()
    gate_ok = SimpleNamespace(ok=True, errors=[], data=SimpleNamespace(n_cells=400))
    summary = SimpleNamespace(
        end_time=100.0, converged_at=None, final_residuals={}, initial_residuals={}
    )

    def tool(name, value):
        def call(*args, **kwargs):
            fake.check(name)
            return value

        return call

    def run_solver(case_dir, solver, **kwargs):
        fake.check("run_solver")
        fake.solver_calls += 1
        return SimpleNamespace(ok=True, tool=_tool(), summary=summary, case_end_time=100.0)

    def trial_run(case_dir, solver, steps=3, **kwargs):
        fake.check("trial_run")
        fake.trial_calls.append((Path(case_dir).name, solver, steps))
        return SimpleNamespace(ok=True, tool=_tool(), summary=summary, case_end_time=0.3)

    def run_tool(argv, cwd, log_path, **kwargs):
        fake.check("post.py")
        fake.post_calls += 1
        if fake.post_writes:
            Path(argv[-1]).write_text(json.dumps({"q": 0.5}), encoding="utf-8")
        return _tool()

    def check_convergence(*args, **kwargs):
        fake.gate_calls += 1
        errors = [] if fake.gate_passes else ["steady state not reached"]
        return SimpleNamespace(ok=fake.gate_passes, errors=errors, data={})

    patches = {
        (cfdagent.tools.geometry, "run_geometry_script"): tool("run_geometry_script", _tool()),
        (cfdagent.tools.geometry, "check_geometry"): tool("check_geometry", gate_ok),
        (cfdagent.tools.mesh, "run_mesh_script"): tool("run_mesh_script", _tool()),
        (cfdagent.tools.mesh, "convert_to_foam"): tool("convert_to_foam", _tool()),
        (cfdagent.tools.mesh, "apply_patch_types"): tool("apply_patch_types", None),
        (cfdagent.tools.mesh, "check_mesh"): tool("check_mesh", gate_ok),
        (cfdagent.tools.foam, "run_solver"): run_solver,
        (cfdagent.tools.foam, "trial_run"): trial_run,
        (cfdagent.tools.process, "run_tool"): run_tool,
        (cfdagent.tools.convergence, "check_convergence"): check_convergence,
    }
    for (module, name), value in patches.items():
        monkeypatch.setattr(module, name, value)
    monkeypatch.setattr(
        cfdagent.manifest.BoundaryManifest,
        "from_file",
        classmethod(lambda cls, path: (fake.check("manifest"), object())[1]),
    )
    return fake


def _raise_if_called(*args, **kwargs):
    raise AssertionError("the benchmark registry was loaded")


def test_compute_only_never_loads_the_registry(full_fixture_dir, monkeypatch, fake_steps):
    monkeypatch.setattr("cfdagent.bench.registry.load_registry", _raise_if_called)
    outcome = rc.calibrate(full_fixture_dir, None)
    assert outcome.scored is False and outcome.criteria == [] and outcome.failure is None
    assert fake_steps.solver_calls == 1 and fake_steps.post_calls == 1


def test_compute_only_keeps_quantities_in_the_kept_work_directory(
    full_fixture_dir, tmp_path, fake_steps
):
    outcome = rc.calibrate(full_fixture_dir, None, keep_dir=tmp_path / "kept")
    assert json.loads((tmp_path / "kept" / "quantities.json").read_text()) == {"q": 0.5}
    assert outcome.workdir == (tmp_path / "kept").resolve()


def test_compute_only_report_says_not_scored_and_has_no_criterion_columns(
    full_fixture_dir, fake_calibrate, capsys
):
    calls = fake_calibrate(rc.CalibrationResult(scored=False, solver="simpleFoam", n_cells=400))
    assert rc.main([str(full_fixture_dir)]) == 0
    assert calls[0][1] is None
    out = capsys.readouterr().out
    assert "not scored" in out and "threshold" not in out and "reference" not in out
    assert "simpleFoam" in out and "400" in out


def test_compute_only_exit_code_is_one_when_a_step_failed(full_fixture_dir, fake_calibrate):
    fake_calibrate(rc.CalibrationResult(scored=False, failure="mesh gate: 3 bad cells"))
    assert rc.main([str(full_fixture_dir)]) == 1


def test_compute_only_exit_code_is_one_when_the_gate_fails(full_fixture_dir, fake_calibrate):
    fake_calibrate(gated(rc.CalibrationResult(scored=False), GATE_FAIL))
    assert rc.main([str(full_fixture_dir), "--gate"]) == 1
    fake_calibrate(gated(rc.CalibrationResult(scored=False), GATE_PASS))
    assert rc.main([str(full_fixture_dir), "--gate"]) == 0


@pytest.mark.parametrize(
    ("name", "exc_name"),
    [
        ("apply_patch_types", "ManifestError"),
        ("check_mesh", "MeshError"),
        ("run_solver", "ToolFailure"),
        ("trial_run", "AgentInputError"),
        ("run_geometry_script", "ValueError"),
        ("trial_run", "ToolNotAllowed"),
        ("run_solver", "ToolNotAllowed"),
    ],
)
def test_a_tool_exception_is_a_failed_step_not_a_traceback(
    full_fixture_dir, fake_steps, name, exc_name
):
    from cfdagent.errors import AgentInputError, ToolFailure
    from cfdagent.manifest import ManifestError
    from cfdagent.tools.polymesh import MeshError
    from cfdagent.tools.process import ToolNotAllowed

    kinds = {
        "ManifestError": ManifestError,
        "MeshError": MeshError,
        "ToolFailure": ToolFailure,
        "AgentInputError": AgentInputError,
        "ValueError": ValueError,
        "ToolNotAllowed": ToolNotAllowed,
    }
    fake_steps.raise_in(name, kinds[exc_name]("no face for patch"))
    until = "trial" if name == "trial_run" else None
    outcome = rc.calibrate(full_fixture_dir, None, until=until)
    assert "no face for patch" in outcome.failure


def test_compute_only_fails_when_post_writes_no_quantities(full_fixture_dir, fake_steps):
    fake_steps.post_writes = False
    outcome = rc.calibrate(full_fixture_dir, None)
    assert outcome.failure is not None and outcome.failure.startswith("post.py")
    assert "quantities.json" in outcome.failure
    assert rc.steps.main([str(full_fixture_dir)]) == 1


def test_a_stale_quantities_file_in_a_kept_directory_never_counts(
    full_fixture_dir, tmp_path, fake_steps
):
    kept = tmp_path / "kept"
    kept.mkdir()
    (kept / "quantities.json").write_text(json.dumps({"q": 0.1}), encoding="utf-8")
    fake_steps.post_writes = False
    outcome = rc.calibrate(full_fixture_dir, None, keep_dir=kept)
    assert outcome.failure is not None and not (kept / "quantities.json").exists()


def test_a_case_without_a_control_dict_is_a_failed_step(full_fixture_dir, fake_steps):
    (full_fixture_dir / "case" / "system" / "controlDict").unlink()
    outcome = rc.calibrate(full_fixture_dir, None, until="trial")
    assert "controlDict" in outcome.failure and fake_steps.trial_calls == []


def test_the_scored_path_still_scores_after_the_steps(full_fixture_dir, tmp_path, fake_steps):
    root = registry_root(tmp_path / "repo")
    outcome = rc.calibrate(full_fixture_dir, "demo", repo_root=root, gate=True)
    assert outcome.scored is True and outcome.failure is None
    assert [c["quantity"] for c in outcome.criteria] == ["u", "q"]
    assert outcome.passed is False  # the fake post.py writes no profile "u"
    assert outcome.gate is not None and outcome.gate["ok"] is True


def test_calibration_steps_cli_exit_code_is_one_when_the_gate_fails(
    full_fixture_dir, fake_steps, capsys
):
    fake_steps.gate_passes = False
    assert rc.steps.main([str(full_fixture_dir), "--gate"]) == 1
    assert "convergence gate: FAIL" in capsys.readouterr().out


def test_calibration_steps_cli_until_mesh_checks_the_gate_entries(tmp_path, fake_steps, capsys):
    bare = full_fixture(tmp_path / "fixture")  # no time_dependence, no periodic_outputs
    assert rc.steps.main([str(bare), "--until", "mesh", "--gate"]) == 2
    assert "time_dependence" in capsys.readouterr().err
    assert fake_steps.post_calls == 0


def test_calibration_steps_cli_until_trial_runs_only_the_trial(full_fixture_dir, fake_steps):
    assert rc.steps.main([str(full_fixture_dir), "--until", "trial", "--gate"]) == 0
    assert fake_steps.trial_calls == [("case", "simpleFoam", 3)]
    assert fake_steps.solver_calls == 0 and fake_steps.post_calls == 0
    assert fake_steps.gate_calls == 0


def test_until_mesh_stops_after_the_mesh_gate(full_fixture_dir, fake_steps):
    outcome = rc.calibrate(full_fixture_dir, None, until="mesh")
    assert fake_steps.solver_calls == 0 and fake_steps.post_calls == 0
    assert fake_steps.trial_calls == []
    assert outcome.failure is None and outcome.n_cells == 400 and outcome.until == "mesh"


def test_until_trial_runs_trial_run_on_the_copied_case(full_fixture_dir, fake_steps):
    outcome = rc.calibrate(full_fixture_dir, None, until="trial")
    assert fake_steps.trial_calls == [("case", "simpleFoam", 3)]
    assert fake_steps.solver_calls == 0 and fake_steps.post_calls == 0
    assert outcome.failure is None and outcome.solver == "simpleFoam"


def test_until_never_runs_the_convergence_gate(full_fixture_dir, fake_steps):
    rc.calibrate(full_fixture_dir, None, until="trial", gate=True)
    assert fake_steps.gate_calls == 0


def test_a_failed_trial_is_a_failed_step(full_fixture_dir, fake_steps, monkeypatch):
    from types import SimpleNamespace

    import cfdagent.tools.foam

    summary = SimpleNamespace(failure_reason="FOAM fatal error: keyword div(phi,U) is undefined")
    monkeypatch.setattr(
        cfdagent.tools.foam,
        "trial_run",
        lambda *a, **k: SimpleNamespace(ok=False, tool=_tool(False, "tail"), summary=summary),
    )
    outcome = rc.calibrate(full_fixture_dir, None, until="trial")
    assert "div(phi,U)" in outcome.failure


def test_until_mesh_with_gate_validates_the_gate_entries(tmp_path, capsys):
    bare = full_fixture(tmp_path / "fixture")  # no time_dependence, no periodic_outputs
    assert rc.main([str(bare), "--until", "mesh", "--gate"]) == 2
    assert "time_dependence" in capsys.readouterr().err


def test_until_rejects_a_benchmark(full_fixture_dir, capsys):
    argv = [str(full_fixture_dir), "--until", "mesh", "--benchmark", "cavity-re100"]
    assert rc.main(argv) == 2
    assert "--until" in capsys.readouterr().err


def test_until_is_passed_to_calibrate(full_fixture_dir, fake_calibrate):
    calls = fake_calibrate(rc.CalibrationResult(scored=False, until="trial"))
    assert rc.main([str(full_fixture_dir), "--until", "trial"]) == 0
    assert calls[0][1] is None and calls[0][2]["until"] == "trial"


def test_compute_only_never_imports_cfdagent_bench(full_fixture_dir, fake_steps, monkeypatch):
    for name in [m for m in sys.modules if m.startswith("cfdagent.bench")]:
        monkeypatch.delitem(sys.modules, name)  # restored afterwards for the other tests
    rc.calibrate(full_fixture_dir, None)
    rc.calibrate(full_fixture_dir, None, until="mesh")
    rc.calibrate(full_fixture_dir, None, until="trial")
    assert not [m for m in sys.modules if m.startswith("cfdagent.bench")]


def test_calibration_steps_holds_no_forbidden_string():
    text = STEPS_SCRIPT.read_text(encoding="utf-8")
    assert not [s for s in load_forbidden_strings() if s in text]


def test_calibration_steps_never_imports_the_scorer():
    text = STEPS_SCRIPT.read_text(encoding="utf-8")
    assert "cfdagent.bench" not in text and "run_calibration" not in text


def test_calibration_steps_cli_runs_compute_only(full_fixture_dir, tmp_path, fake_steps, capsys):
    steps = rc.steps
    assert steps.main([str(full_fixture_dir), "--keep", str(tmp_path / "k"), "--gate"]) == 0
    out = capsys.readouterr().out
    assert "result: not scored" in out and "convergence gate: PASS" in out
    assert (tmp_path / "k" / "quantities.json").is_file()


def test_calibration_steps_cli_until_mesh_and_usage_errors(full_fixture_dir, fake_steps, capsys):
    steps = rc.steps
    assert steps.main([str(full_fixture_dir), "--until", "mesh"]) == 0
    assert "stopped after the mesh gate" in capsys.readouterr().out
    assert fake_steps.solver_calls == 0
    assert steps.main([str(full_fixture_dir), "--n-procs", "5"]) == 2
    assert steps.main([str(full_fixture_dir.parent / "nope")]) == 2


def test_calibration_steps_cli_exit_code_is_one_when_a_step_failed(full_fixture_dir, fake_steps):
    fake_steps.raise_in("check_mesh", ValueError("bad mesh"))
    assert rc.steps.main([str(full_fixture_dir)]) == 1


def test_calibration_steps_runs_standalone_without_the_repository_scripts(tmp_path):
    """Only the steps file and ``src/`` exist next to each other on the blind route's runner."""
    code = "\n".join(
        [
            "import importlib.util, sys",
            f"spec = importlib.util.spec_from_file_location('cs', {str(STEPS_SCRIPT)!r})",
            "module = importlib.util.module_from_spec(spec)",
            "sys.modules['cs'] = module",
            "spec.loader.exec_module(module)",
            "print(sys.path[0]); print('run_calibration' in sys.modules)",
        ]
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    assert Path(out[0]) == REPO / "src" and out[1] == "False"


def registry_root(tmp_path: Path) -> Path:
    """A repository root with one development benchmark ``demo`` (a profile and a scalar) and
    one generality benchmark ``demo-hidden``."""
    demo = tmp_path / "benchmarks" / "demo"
    (demo / "reference").mkdir(parents=True)
    (demo / "task.md").write_text("# A demo task\n", encoding="utf-8")
    (demo / "reference" / "u.csv").write_text("x,value\n0,0\n0.5,1\n1,0\n", encoding="utf-8")
    (demo / "benchmark.toml").write_text(
        'id = "demo"\nfamily = "demo"\ntask_file = "task.md"\ncitation = "Demo (1999)"\n\n'
        '[[criteria]]\nquantity = "u"\nkind = "profile"\nmetric = "max_abs_error"\n'
        'threshold = 0.05\nreference_file = "reference/u.csv"\nnormalise_by = 1.0\n\n'
        '[[criteria]]\nquantity = "q"\nkind = "scalar"\nmetric = "in_range"\n'
        "reference_range = [0.0, 1.0]\n",
        encoding="utf-8",
    )
    hidden = tmp_path / "benchmarks" / "generality" / "demo-hidden"
    hidden.mkdir(parents=True)
    (hidden / "task.md").write_text("# A hidden task\n", encoding="utf-8")
    (hidden / "benchmark.toml").write_text(
        'id = "demo-hidden"\nfamily = "demo"\ntask_file = "task.md"\ncitation = "Demo (1999)"\n\n'
        '[[criteria]]\nquantity = "q"\nkind = "scalar"\nmetric = "in_range"\n'
        "reference_range = [0.0, 1.0]\n",
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture
def registry_with_one_profile(tmp_path, monkeypatch):
    root = registry_root(tmp_path / "repo")
    monkeypatch.setattr(rc, "REPO_ROOT", root)
    return root


def write_quantities(path: Path, u_peak: float = 1.0, q: float = 0.5) -> Path:
    path.write_text(
        json.dumps({"u": {"x": [0.0, 0.5, 1.0], "value": [0.0, u_peak, 0.0]}, "q": q}),
        encoding="utf-8",
    )
    return path


def test_score_only_scores_a_quantities_file(tmp_path, registry_with_one_profile, capsys):
    q = write_quantities(tmp_path / "quantities.json")
    outcome = rc.score_quantities(q, "demo", repo_root=registry_with_one_profile)
    assert outcome.scored is True and outcome.passed is True
    assert [c["quantity"] for c in outcome.criteria] == ["u", "q"]
    assert outcome.n_cells is None and outcome.solver is None  # no run data
    assert rc.main(["--score", str(q), "--benchmark", "demo"]) == 0
    failing = write_quantities(tmp_path / "failing.json", u_peak=0.8)
    assert rc.main(["--score", str(failing), "--benchmark", "demo"]) == 1
    out = capsys.readouterr().out
    assert "u: " in out and "result: FAIL" in out


def test_score_only_prints_the_file_hash(tmp_path, registry_with_one_profile, capsys):
    import hashlib

    q = write_quantities(tmp_path / "quantities.json")
    rc.main(["--score", str(q), "--benchmark", "demo"])
    out = capsys.readouterr().out
    assert hashlib.sha256(q.read_bytes()).hexdigest() in out
    assert str(q.resolve()) in out


@pytest.mark.parametrize(
    "content", [None, b"{not json", b"[1, 2]", b"\xff\xfe"], ids=["missing", "bad", "list", "bytes"]
)
def test_score_only_with_an_unusable_file_exits_one_with_a_reason(
    tmp_path, registry_with_one_profile, capsys, content
):
    q = tmp_path / "quantities.json"
    if content is not None:
        q.write_bytes(content)
    assert rc.main(["--score", str(q), "--benchmark", "demo"]) == 1
    captured = capsys.readouterr()
    assert "FAILED" in captured.out and "Traceback" not in captured.out + captured.err
    assert "quantities.json" in captured.out


def test_score_only_needs_a_benchmark_and_no_fixture_dir(tmp_path, full_fixture_dir, capsys):
    q = write_quantities(tmp_path / "quantities.json")
    assert rc.main(["--score", str(q)]) == 2
    assert "--benchmark" in capsys.readouterr().err
    assert rc.main([str(full_fixture_dir), "--score", str(q), "--benchmark", "demo"]) == 2
    for extra in (["--gate"], ["--keep", str(tmp_path / "k")], ["--until", "mesh"]):
        assert rc.main(["--score", str(q), "--benchmark", "demo", *extra]) == 2
    assert rc.main(["--score", str(q), "--benchmark", "demo", "--n-procs", "2"]) == 2


def test_a_run_needs_a_fixture_dir(capsys):
    assert rc.main([]) == 2
    assert "fixture" in capsys.readouterr().err


def test_allow_generality_needs_a_benchmark(full_fixture_dir, capsys):
    assert rc.main([str(full_fixture_dir), "--allow-generality"]) == 2


def test_score_only_respects_allow_generality(tmp_path, registry_with_one_profile, capsys):
    q = write_quantities(tmp_path / "quantities.json")
    assert rc.main(["--score", str(q), "--benchmark", "demo-hidden"]) == 2
    err = capsys.readouterr().err
    assert "unknown benchmark 'demo-hidden'" in err and "demo-hidden" not in err.split("known:")[1]
    assert rc.main(["--score", str(q), "--benchmark", "demo-hidden", "--allow-generality"]) == 0
