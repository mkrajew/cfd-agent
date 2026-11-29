"""The Analyst prompt documents ``cfdagent.tools.foam_results``; that text must not drift."""

import inspect
import json
import re
import shutil
from pathlib import Path

import numpy as np
import pytest
from foam_fixtures import write_box_case, write_field

from cfdagent.prompts import load_prompt
from cfdagent.quantities import validate_quantities
from cfdagent.tools import foam_results

LOGS = Path(__file__).parents[1] / "fixtures" / "logs"


def _section() -> str:
    text = load_prompt("analyst").text
    start = text.index("## Reading the case: `cfdagent.tools.foam_results`")
    return text[start : text.index("\n## ", start + 5)]


def test_the_prompt_names_only_things_the_module_has():
    section = _section()
    attributes = set(re.findall(r"`case\.(\w+)", section))
    assert attributes >= {
        "times",
        "latest_time",
        "list_fields",
        "read_field",
        "cell_centres",
        "cell_volumes",
        "n_cells",
        "bounds",
        "is_2d",
        "patches",
        "read_patch_field",
        "sample_line",
    }
    for name in attributes:
        assert hasattr(foam_results.FoamCase, name), name
    for name in re.findall(r"`(\w+)\(\"case\"\)", section):
        assert hasattr(foam_results, name), name
    for name in ("load_case", "read_solver_log", "list_times", "latest_time", "LineSample"):
        assert name in section or name == "LineSample", name
    for name in ("solver", "n_time_steps", "last_time", "completed", "converged_at"):
        assert f".{name}" in section and name in foam_results.SolverLog.__dataclass_fields__
    for name in ("drop_outside", "inside", "cell"):
        assert name in section
    for name in ("type", "n_faces", "face_centres", "face_areas", "owner_cells"):
        assert name in foam_results.Patch.__dataclass_fields__ and f".{name}" in section
    assert "PyVista" in section  # the warning against opening the case with it


def test_the_prompt_names_the_series_helpers_and_their_keywords():
    section = _section()
    for name in ("read_function_object", "dominant_frequency", "period_average"):
        assert f"`{name}(" in section or f"= {name}(" in section, name
        assert callable(getattr(foam_results, name)), name
    assert "FunctionObjectTable" in section
    assert inspect.isclass(foam_results.FunctionObjectTable)
    assert ".column(" in section and callable(foam_results.FunctionObjectTable.column)
    for helper, keyword in (
        ("read_function_object", "file"),
        ("dominant_frequency", "skip_fraction"),
        ("period_average", "n_periods"),
    ):
        parameters = inspect.signature(getattr(foam_results, helper)).parameters
        assert keyword in parameters, (helper, keyword)
        assert f"{keyword}=" in section, keyword
    # the import line of the helpers must import names that exist
    imported = re.findall(r"from cfdagent\.tools\.foam_results import ([\w, ]+)", section)
    names = {name.strip() for line in imported for name in line.split(",")}
    assert {"read_function_object", "dominant_frequency", "period_average"} <= names
    for name in names:
        assert hasattr(foam_results, name), name


def _run_skeleton(tmp_path, monkeypatch, times, log_text=None):
    """Run the code example of the prompt on a small box case with fields at ``times``; ``log_text``
    replaces the converged ``simpleFoam`` log (time step 1). Returns the script's namespace."""
    section = _section()
    code = re.search(r"```python\n(.*?)```", section, re.DOTALL).group(1)
    root = write_box_case(tmp_path, shape=(8, 6, 1), size=(2.0, 1.0, 0.1))
    case = foam_results.load_case(root)
    patches = {n: p for n, p in case.patches.items() if p.type != "empty"}
    empty = {n: ("empty", None) for n, p in case.patches.items() if p.type == "empty"}
    for number, time in enumerate(times):
        x = case.cell_centres
        scale = 1.0 - 0.1 * (len(times) - 1 - number)  # every write differs from the others
        write_field(
            root,
            time,
            "U",
            scale * np.stack([x[:, 0], x[:, 1], 0 * x[:, 0]], axis=1),
            {**{n: ("fixedValue", ("uniform", [0.0, 0.0, 0.0])) for n in patches}, **empty},
        )
        write_field(
            root,
            time,
            "phi",
            np.zeros(82),
            {**{n: ("calculated", np.zeros(p.n_faces)) for n, p in patches.items()}, **empty},
            cls="surfaceScalarField",
        )
    if log_text is None:
        shutil.copy(LOGS / "simpleFoam_converged.log", root / "log.simpleFoam")
    else:
        (root / "log.simpleFoam").write_text(log_text, encoding="utf-8")
    monkeypatch.chdir(root.parent)
    namespace = {
        "FIELD": "U",
        "START": (0.1, 0.1),
        "END": (1.9, 0.9),
        "L_REF": 1.0,
        "U_REF": 2.0,
        "OUTPUT_NAME": "profile",
    }
    exec(compile(code, "<prompt skeleton>", "exec"), namespace)  # noqa: S102
    namespace["root"] = root
    return namespace


def test_the_prompt_skeleton_runs_on_a_case(tmp_path, monkeypatch):
    namespace = _run_skeleton(tmp_path, monkeypatch, ("100", "200"))
    root = namespace["root"]
    data = validate_quantities(json.loads((root.parent / "quantities.json").read_text()))
    assert len(data["profile"]["x"]) == 200
    assert data["profile"]["x"] == sorted(data["profile"]["x"])
    assert np.isfinite(namespace["change"]) and namespace["change"] > 0
    assert namespace["log"].converged_at == 47
    assert sum(namespace["flux"].values()) == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("times", "log_times", "pair"),
    [
        # a run ended by residualControl: the last two writes are one iteration apart
        (("2000", "2900", "2901"), ("2900", "2901"), (2000, 2901)),
        (("100", "200", "300"), ("299", "300"), (200, 300)),  # exactly 100 apart
        (("2", "2.5", "3"), ("2.995", "3"), (2.5, 3)),  # marched in time: 100 steps of 0.005 s
        (("2900", "2901"), ("2900", "2901"), None),
        (("0", "500"), ("499", "500"), None),  # time 0 is the initial condition
        (("100", "200"), ("200",), None),  # the log does not give the step
    ],
)
def test_the_prompt_skeleton_compares_two_write_times_far_enough_apart(
    tmp_path, monkeypatch, capsys, times, log_times, pair
):
    solve = "smoothSolver:  Solving for Ux, Initial residual = 1e-06, Final residual = 1e-08, "
    log_text = "".join(f"Time = {time}\n\n{solve}No Iterations 1\n\n" for time in log_times)
    log_text += "End\n"
    namespace = _run_skeleton(tmp_path, monkeypatch, times, log_text)
    printed = capsys.readouterr().out
    if pair is None:
        assert namespace["change"] is None
        assert "steadiness cannot be judged from the write times" in printed
    else:
        assert (namespace["t_prev"], namespace["t_last"]) == pair
        assert namespace["change"] > 0
        assert f"change between t={pair[0]:g} and t={pair[1]:g}" in printed
