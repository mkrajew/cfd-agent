"""The completeness part of ``check_case_consistency``: the files and entries a solver reads.

The rules were taken from running the solvers of the image with one item removed at a time
(``tests/integration/test_solver_requirements.py`` repeats that run, so the unit rules cannot drift
from OpenFOAM). The unit tests here need no OpenFOAM.
"""

from __future__ import annotations

import re

import pytest
from solver_cases import BOUNDARY, REMOVALS, SOLVERS, complete_case

from cfdagent.tools.case_check import check_case_consistency

# What the message must name for each removal (a substring).
KEYWORD = {
    "constant/transportProperties missing": "constant/transportProperties",
    "nu missing": "`nu`",
    "transportModel missing": "transportModel",
    "constant/turbulenceProperties missing": "constant/turbulenceProperties",
    "simulationType missing": "simulationType",
    "system/fvSchemes missing": "system/fvSchemes",
    "system/fvSolution missing": "system/fvSolution",
    "ddtSchemes missing": "ddtSchemes",
    "gradSchemes missing": "gradSchemes",
    "divSchemes missing": "divSchemes",
    "laplacianSchemes missing": "laplacianSchemes",
    "div(phi,U) missing": "div(phi,U)",
    "viscous div missing": "nuEff",
    "solvers missing": "`solvers`",
    "solver p missing": "entry for: p",
    "solver pFinal missing": "pFinal",
    "solver U missing": "entry for: U",
    "solver UFinal missing": "UFinal",
    "pRefCell missing": "pRefCell",
    "pRefValue missing": "pRefValue",
}


def write_case(root, solver, mutate=None):
    """A complete case of ``solver`` in ``root``; ``mutate`` may change the files (dict)."""
    files = complete_case(solver)
    if mutate is not None:
        mutate(files)
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    boundary = root / "constant" / "polyMesh" / "boundary"
    boundary.parent.mkdir(parents=True, exist_ok=True)
    boundary.write_text(BOUNDARY, encoding="utf-8")
    return root


def errors_of(root, solver):
    result = check_case_consistency(root, solver)
    assert result.ok == (result.errors == [])
    return result.errors


@pytest.mark.parametrize("solver", SOLVERS)
def test_a_complete_case_has_no_problem(tmp_path, solver):
    assert errors_of(write_case(tmp_path, solver), solver) == []


def removal_params():
    for label, rel, edit, solvers in REMOVALS:
        for solver in SOLVERS:
            if solver in solvers:
                yield pytest.param(label, rel, edit, solver, id=f"{solver}-{label}")


@pytest.mark.parametrize(("label", "rel", "edit", "solver"), list(removal_params()))
def test_each_missing_item_is_reported_by_name(tmp_path, label, rel, edit, solver):
    def mutate(files):
        if edit is None:
            del files[rel]
        else:
            files[rel] = edit(files[rel])

    errors = errors_of(write_case(tmp_path, solver, mutate), solver)
    assert any(KEYWORD[label] in e for e in errors), (label, errors)
    assert len(errors) == 1, errors  # one cause, one message


def test_items_a_solver_does_not_read_are_not_demanded(tmp_path):
    # simpleFoam is steady: no ddtSchemes; icoFoam has no turbulence model and no viscous divergence
    def steady(files):
        files["system/fvSchemes"] = files["system/fvSchemes"].replace(
            "ddtSchemes\n{\n    default steadyState;\n}\n", ""
        )

    assert errors_of(write_case(tmp_path / "a", "simpleFoam", steady), "simpleFoam") == []
    ico = write_case(tmp_path / "b", "icoFoam")
    assert not (ico / "constant" / "turbulenceProperties").exists()
    assert errors_of(ico, "icoFoam") == []


def test_all_missing_items_are_reported_together(tmp_path):
    def mutate(files):
        del files["constant/turbulenceProperties"]
        transport = files["constant/transportProperties"]
        files["constant/transportProperties"] = transport.replace("transportModel Newtonian;\n", "")
        schemes = files["system/fvSchemes"]
        divergence = "    div(phi,U) bounded Gauss linearUpwind grad(U);\n"
        files["system/fvSchemes"] = schemes.replace(divergence, "")
        solution = files["system/fvSolution"]
        files["system/fvSolution"] = solution.replace("    pRefCell 0;\n", "")

    errors = errors_of(write_case(tmp_path, "simpleFoam", mutate), "simpleFoam")
    joined = "\n".join(errors)
    for word in ("turbulenceProperties", "transportModel", "div(phi,U)", "pRefCell"):
        assert word in joined, (word, errors)


# ------------------------------------------------------------------ what is not reported


def test_a_default_scheme_stands_in_for_a_missing_divergence_entry(tmp_path):
    def mutate(files):
        files["system/fvSchemes"] = (
            files["system/fvSchemes"]
            .replace("    default none;\n", "    default Gauss linear;\n")
            .replace("    div(phi,U) Gauss linear;\n", "")
        )

    assert errors_of(write_case(tmp_path, "icoFoam", mutate), "icoFoam") == []


def test_a_commented_out_divergence_entry_does_not_count(tmp_path):
    def mutate(files):
        files["system/fvSchemes"] = files["system/fvSchemes"].replace(
            "    div(phi,U) Gauss linear;\n", "    // div(phi,U) Gauss linear;\n"
        )

    errors = errors_of(write_case(tmp_path, "icoFoam", mutate), "icoFoam")
    assert any("div(phi,U)" in e for e in errors)


def test_a_regular_expression_key_covers_the_final_solvers(tmp_path):
    def mutate(files):
        text = files["system/fvSolution"]
        start, end = text.index("    pFinal"), text.index("    U\n")
        text = text[:start] + text[end:]
        files["system/fvSolution"] = text.replace("    p\n", '    "(p|pFinal)"\n', 1)

    assert errors_of(write_case(tmp_path, "icoFoam", mutate), "icoFoam") == []


def test_an_include_may_supply_what_is_missing(tmp_path):
    def mutate(files):
        files["system/fvSolution"] = files["system/fvSolution"].replace(
            "solvers\n{", '#include "solverSettings"\nsolvers\n{', 1
        )
        files["system/fvSolution"] = files["system/fvSolution"].replace("    pRefCell 0;\n", "")

    assert errors_of(write_case(tmp_path, "icoFoam", mutate), "icoFoam") == []


def test_a_pressure_level_fixed_by_a_boundary_condition_needs_no_reference_cell(tmp_path):
    def mutate(files):
        files["0/p"] = files["0/p"].replace(
            "fixedWalls { type zeroGradient; }", "fixedWalls { type fixedValue; value uniform 0; }"
        )
        files["system/fvSolution"] = files["system/fvSolution"].replace(
            "    pRefCell 0;\n    pRefValue 0;\n", ""
        )

    assert errors_of(write_case(tmp_path, "icoFoam", mutate), "icoFoam") == []


def test_a_reference_point_replaces_the_reference_cell(tmp_path):
    def mutate(files):
        files["system/fvSolution"] = files["system/fvSolution"].replace(
            "    pRefCell 0;\n", "    pRefPoint (0.5 0.5 0.05);\n"
        )

    assert errors_of(write_case(tmp_path, "icoFoam", mutate), "icoFoam") == []


def test_a_transport_model_other_than_newtonian_needs_no_plain_nu(tmp_path):
    def mutate(files):
        files["constant/transportProperties"] = files["constant/transportProperties"].replace(
            "transportModel Newtonian;\nnu [0 2 -1 0 0 0 0] 0.01;\n",
            "transportModel CrossPowerLaw;\nCrossPowerLawCoeffs { nu0 1; nuInf 1; m 1; n 1; }\n",
        )

    assert errors_of(write_case(tmp_path, "simpleFoam", mutate), "simpleFoam") == []


def test_a_solver_outside_the_known_three_gets_no_completeness_demands(tmp_path):
    root = write_case(tmp_path, "icoFoam")
    (root / "system" / "fvSchemes").unlink()
    errors = errors_of(root, "rhoPimpleFoam")
    assert not any("fvSchemes" in e for e in errors)  # only the `application` mismatch remains


# ------------------------------------------------------------------ relaxationFactors placement

NESTED = (
    "    relaxationFactors\n    {\n        fields { p 0.3; }\n        equations { U 0.7; }\n    }\n"
)
ALGORITHM = {"icoFoam": "PISO", "simpleFoam": "SIMPLE", "pimpleFoam": "PIMPLE"}


def with_nested_relaxation(*, keep_top_level=False, extra=""):
    """Put ``relaxationFactors`` inside the algorithm dictionary (and drop the top-level one)."""

    def mutate(files):
        text = files["system/fvSolution"]
        if not keep_top_level and "\nrelaxationFactors" in text:
            text = text[: text.index("\nrelaxationFactors") + 1]
        text = text.replace("    pRefValue 0;\n}\n", f"    pRefValue 0;\n{NESTED}{extra}}}\n", 1)
        assert NESTED in text
        files["system/fvSolution"] = text

    return mutate


@pytest.mark.parametrize("solver", SOLVERS)
def test_relaxation_factors_inside_the_algorithm_dictionary_are_reported(tmp_path, solver):
    root = write_case(tmp_path, solver, with_nested_relaxation())
    (message,) = errors_of(root, solver)
    assert "system/fvSolution" in message and f"`{ALGORITHM[solver]}`" in message
    assert "relaxationFactors" in message and "top-level" in message
    assert "equations" in message and "ignores" in message  # the shape and why it matters
    assert '"relaxationFactors { fields { p <factor>; } equations { U <factor>; } }"' in message
    assert "0.3" not in message and "0.7" not in message  # no values: placeholders only


def test_nested_relaxation_factors_are_harmless_when_a_top_level_dictionary_exists(tmp_path):
    mutate = with_nested_relaxation(keep_top_level=True)
    assert errors_of(write_case(tmp_path, "simpleFoam", mutate), "simpleFoam") == []


def test_a_directive_in_the_algorithm_dictionary_silences_the_relaxation_check(tmp_path):
    mutate = with_nested_relaxation(extra='    #include "more"\n')
    assert errors_of(write_case(tmp_path, "simpleFoam", mutate), "simpleFoam") == []


def test_a_top_level_directive_silences_the_relaxation_check(tmp_path):
    def mutate(files):
        with_nested_relaxation()(files)
        files["system/fvSolution"] += '#include "relaxation"\n'

    assert errors_of(write_case(tmp_path, "simpleFoam", mutate), "simpleFoam") == []


def test_a_relaxation_factors_entry_outside_the_algorithm_dictionary_is_not_judged(tmp_path):
    def mutate(files):  # only the algorithm dictionary of the solver is looked at
        files["system/fvSolution"] = files["system/fvSolution"].replace(
            "    U\n    {\n", "    U\n    {\n        relaxationFactors { x 1; }\n", 1
        )

    assert errors_of(write_case(tmp_path, "icoFoam", mutate), "icoFoam") == []


# ------------------------------------------------------------------ the shape of a uniform value


def test_a_scalar_where_a_vector_is_needed_is_reported(tmp_path):
    def mutate(files):
        files["0/U"] = files["0/U"].replace("value uniform (1 0 0)", "value uniform 1")

    errors = errors_of(write_case(tmp_path, "icoFoam", mutate), "icoFoam")
    assert len(errors) == 1 and "0/U" in errors[0] and "vector" in errors[0]


def test_a_vector_internal_field_given_as_a_number_is_reported(tmp_path):
    def mutate(files):
        files["0/U"] = files["0/U"].replace(
            "internalField uniform (0 0 0)", "internalField uniform 0"
        )

    errors = errors_of(write_case(tmp_path, "icoFoam", mutate), "icoFoam")
    assert len(errors) == 1 and "0/U" in errors[0] and "internalField" in errors[0]


def test_a_vector_where_a_scalar_is_needed_is_reported(tmp_path):
    def mutate(files):
        files["0/p"] = files["0/p"].replace(
            "internalField uniform 0", "internalField uniform (0 0 0)"
        )

    errors = errors_of(write_case(tmp_path, "icoFoam", mutate), "icoFoam")
    assert len(errors) == 1 and "0/p" in errors[0] and "scalar" in errors[0]


def test_a_macro_in_place_of_a_value_is_not_judged(tmp_path):
    def mutate(files):
        files["0/U"] = files["0/U"].replace("value uniform (1 0 0)", "value $internalField")
        files["0/p"] = files["0/p"].replace(
            "internalField uniform 0", "internalField uniform $pInit"
        )

    assert errors_of(write_case(tmp_path, "icoFoam", mutate), "icoFoam") == []


def test_nested_relaxation_in_a_dictionary_the_solver_does_not_read_is_not_judged(tmp_path):
    def mutate(files):  # a PISO dictionary in a simpleFoam case is never read
        with_nested_relaxation()(files)
        text = files["system/fvSolution"]
        files["system/fvSolution"] = (
            text.replace("SIMPLE\n{", "PISO\n{", 1)
            + "SIMPLE\n{\n    consistent yes;\n    pRefCell 0;\n    pRefValue 0;\n}\n"
        )

    assert errors_of(write_case(tmp_path, "simpleFoam", mutate), "simpleFoam") == []


# ------------------------------------------------------------------ directive messages


SKELETON = re.compile(r'(?:add|create it with) "[^"]*;[^"]*"')


@pytest.mark.parametrize(("label", "rel", "edit", "solver"), list(removal_params()))
def test_every_missing_item_names_its_file_and_shows_a_skeleton(tmp_path, label, rel, edit, solver):
    def mutate(files):
        if edit is None:
            del files[rel]
        else:
            files[rel] = edit(files[rel])

    (error,) = errors_of(write_case(tmp_path, solver, mutate), solver)
    assert error.startswith(f"{rel}: "), error  # the file to create or edit comes first
    assert SKELETON.search(error), error  # and the minimal entry in quotes


def test_a_skeleton_is_a_generic_requirement_and_never_a_case_value(tmp_path):
    def mutate(files):
        del files["system/fvSolution"]
        del files["system/fvSchemes"]
        del files["constant/transportProperties"]

    errors = errors_of(write_case(tmp_path, "pimpleFoam", mutate), "pimpleFoam")
    text = "\n".join(errors)
    assert "<value>" in text and "<tolerance>" in text and "<convection scheme>" in text
    assert "Euler" in text and "pFinal" in text and "UFinal" in text and "PIMPLE" in text
    steady = errors_of(write_case(tmp_path / "s", "simpleFoam", mutate), "simpleFoam")
    joined = "\n".join(steady)
    assert "SIMPLE {" in joined and "PIMPLE" not in joined and "ddtSchemes" not in joined


def test_no_skeleton_carries_a_mesh_dependent_value(tmp_path):
    def mutate(files):
        del files["system/fvSolution"]

    for solver in SOLVERS:
        (error,) = errors_of(write_case(tmp_path / solver, solver, mutate), solver)
        assert "nNonOrthogonalCorrectors <" in error  # a placeholder, never a number


def test_a_missing_steady_fvsolution_skeleton_has_under_relaxation(tmp_path):
    def mutate(files):
        del files["system/fvSolution"]

    (error,) = errors_of(write_case(tmp_path / "s", "simpleFoam", mutate), "simpleFoam")
    assert "relaxationFactors { fields { p <factor>; } equations { U <factor>; } }" in error
    assert "residualControl" in error and "optional" in error
    (transient,) = errors_of(write_case(tmp_path / "t", "pimpleFoam", mutate), "pimpleFoam")
    assert "relaxationFactors" not in transient and "residualControl" not in transient
    assert len(SKELETON.findall(error)) == 1  # one quoted skeleton, not several fragments


def test_a_missing_scheme_or_solution_file_says_a_turbulence_model_needs_more(tmp_path):
    def laminar_without_files(files):
        del files["system/fvSchemes"]
        del files["system/fvSolution"]

    def turbulent_without_files(files):
        laminar_without_files(files)
        files["constant/turbulenceProperties"] = files["constant/turbulenceProperties"].replace(
            "laminar", "RAS"
        )

    def unknown_without_files(files):
        laminar_without_files(files)
        del files["constant/turbulenceProperties"]

    for label, mutate, expected in (
        ("lam", laminar_without_files, False),
        ("ras", turbulent_without_files, True),
        ("unk", unknown_without_files, True),
    ):
        errors = errors_of(write_case(tmp_path / label, "simpleFoam", mutate), "simpleFoam")
        named = [e for e in errors if e.startswith(("system/fvSchemes", "system/fvSolution"))]
        assert len(named) == 2
        for error in named:
            assert ("momentum and pressure entries only" in error) is expected, error
    ico = errors_of(write_case(tmp_path / "ico", "icoFoam", laminar_without_files), "icoFoam")
    assert not any("momentum and pressure" in e for e in ico)  # icoFoam has no turbulence model


def test_the_missing_final_solver_message_has_one_skeleton_and_no_pattern_advice(tmp_path):
    def mutate(files):
        text = files["system/fvSolution"]
        start, end = text.index("    pFinal"), text.index("    U\n")
        files["system/fvSolution"] = text[:start] + text[end:]

    (error,) = errors_of(write_case(tmp_path, "icoFoam", mutate), "icoFoam")
    assert "pFinal { $p; relTol 0; }" in error
    assert "(p|pFinal)" not in error and error.count('"') == 2


# ------------------------------------------------------------------ a steady case needs a stopping
# criterion (ADR-0006, decision 8)

CRITERION = "a steady case needs"


def with_residual_control(files, algorithm, body="p 1e-5; U 1e-5;"):
    solution = files["system/fvSolution"]
    old = f"{algorithm}\n{{\n"
    assert old in solution
    files["system/fvSolution"] = solution.replace(
        old, f"{old}    residualControl {{ {body} }}\n", 1
    )


# What a force entry needs to be complete (``function_objects``); other types ignore it.
FORCE_SETTINGS = (
    "patches (movingWall); rho rhoInf; rhoInf 1; CofR (0 0 0); liftDir (0 1 0); "
    "dragDir (1 0 0); magUInf 1; lRef 1; Aref 1;"
)


def with_function_object(files, kind="forceCoeffs", name="coeffs"):
    files["system/controlDict"] += (
        f"functions\n{{\n    {name}\n    {{\n        type {kind};\n"
        f"        libs (forces);\n        {FORCE_SETTINGS}\n"
        "        writeControl timeStep;\n    }\n}\n"
    )


def steady_errors(root, solver, mutate=None, time_dependence="steady"):
    write_case(root, solver, mutate)
    result = check_case_consistency(root, solver, time_dependence)
    assert result.ok == (result.errors == [])
    return result.errors


def test_steady_case_without_criterion_fails_completeness(tmp_path):
    errors = steady_errors(tmp_path, "simpleFoam")
    assert len(errors) == 1 and CRITERION in errors[0]
    assert "system/fvSolution" in errors[0]  # names the file
    assert "residualControl" in errors[0] and "SIMPLE" in errors[0]  # and the skeleton
    assert "<" in errors[0]  # values of the case are placeholders


def test_a_steady_case_with_residual_control_passes_completeness(tmp_path):
    assert steady_errors(tmp_path, "simpleFoam", lambda f: with_residual_control(f, "SIMPLE")) == []


def test_an_empty_residual_control_is_not_a_criterion(tmp_path):
    def mutate(files):
        with_residual_control(files, "SIMPLE", body="")

    errors = steady_errors(tmp_path, "simpleFoam", mutate)
    assert len(errors) == 1 and CRITERION in errors[0]


def test_the_criterion_is_only_demanded_when_the_plan_says_steady(tmp_path):
    assert steady_errors(tmp_path, "simpleFoam", time_dependence="transient") == []
    assert check_case_consistency(tmp_path, "simpleFoam").ok  # and not when the plan is unknown


def test_a_steady_case_on_a_transient_solver_may_monitor_a_quantity_instead(tmp_path):
    for solver in ("icoFoam", "pimpleFoam"):
        root = tmp_path / solver
        errors = steady_errors(root, solver)
        assert len(errors) == 1 and CRITERION in errors[0], solver
        assert "function object" in errors[0] and "forceCoeffs" in errors[0]
        monitored = steady_errors(root / "m", solver, lambda f: with_function_object(f))
        assert monitored == [], solver


def test_residual_control_in_the_pimple_dictionary_is_not_a_stopping_criterion(tmp_path):
    """It only ends the outer loop of a time step: the run goes on to endTime, and the gate then
    needs a monitored quantity, so completeness asks for one."""

    def mutate(files):
        with_residual_control(files, "PIMPLE")

    errors = steady_errors(tmp_path, "pimpleFoam", mutate)
    assert len(errors) == 1 and CRITERION in errors[0] and "function object" in errors[0]


def test_residual_control_of_a_steady_solver_cannot_be_replaced_by_a_monitor(tmp_path):
    errors = steady_errors(tmp_path, "simpleFoam", lambda f: with_function_object(f))
    assert len(errors) == 1 and CRITERION in errors[0]


@pytest.mark.parametrize("kind", ["solverInfo", "residuals", "sets", "surfaces", "fieldAverage"])
def test_a_function_object_that_monitors_nothing_physical_is_not_a_criterion(tmp_path, kind):
    errors = steady_errors(tmp_path, "icoFoam", lambda f: with_function_object(f, kind))
    assert len(errors) == 1 and CRITERION in errors[0]


@pytest.mark.parametrize("kind", ["forces", "forceCoeffs", "probes", "volFieldValue"])
def test_every_time_history_function_object_is_a_monitor(tmp_path, kind):
    assert steady_errors(tmp_path, "icoFoam", lambda f: with_function_object(f, kind)) == []


def test_an_include_may_supply_the_criterion(tmp_path):
    def mutate(files):
        files["system/fvSolution"] += '#include "criteria"\n'

    assert steady_errors(tmp_path, "simpleFoam", mutate) == []  # not judged: it cannot be sure


def test_an_include_func_may_supply_a_monitor(tmp_path):
    def mutate(files):
        files["system/controlDict"] += "functions\n{\n    #includeFunc probes(p)\n}\n"

    assert steady_errors(tmp_path, "icoFoam", mutate) == []


def test_the_steady_criterion_is_reported_with_the_other_problems(tmp_path):
    def mutate(files):
        files["system/fvSchemes"] = files["system/fvSchemes"].replace(
            "laplacianSchemes\n{\n    default Gauss linear corrected;\n}\n", ""
        )

    errors = steady_errors(tmp_path, "simpleFoam", mutate)
    assert len(errors) == 2
    assert any("laplacianSchemes" in e for e in errors) and any(CRITERION in e for e in errors)


# ------------------------------------------------------------------ a wrapper around the entries


def wrap_body(text, wrapper):
    """``text`` with everything after its FoamFile header inside ``wrapper { ... }``."""
    header, _, body = text.partition("}\n")
    return f"{header}}}\n{wrapper}\n{{\n{body}}}\n"


def test_schemes_wrapped_in_another_dictionary_are_reported_as_nested(tmp_path):
    def mutate(files):
        files["system/fvSchemes"] = wrap_body(files["system/fvSchemes"], "schemes")

    errors = errors_of(write_case(tmp_path, "simpleFoam", mutate), "simpleFoam")
    for name in ("gradSchemes", "divSchemes", "laplacianSchemes"):
        assert (
            f"system/fvSchemes: {name} is inside 'schemes {{ }}'; OpenFOAM reads it only at the "
            "top level of the file: remove the wrapping dictionary"
        ) in errors
    assert not any("missing" in e for e in errors)
    assert len(errors) == 3  # one message per required dictionary, nothing else


def test_a_scheme_missing_everywhere_keeps_the_plain_message(tmp_path):
    def mutate(files):
        files["system/fvSchemes"] = wrap_body(files["system/fvSchemes"], "schemes").replace(
            "gradSchemes\n{\n    default Gauss linear;\n}\n", ""
        )

    errors = errors_of(write_case(tmp_path, "simpleFoam", mutate), "simpleFoam")
    assert any(e.startswith("system/fvSchemes: missing gradSchemes; add ") for e in errors)
    assert not any("gradSchemes is inside" in e for e in errors)
    assert any("divSchemes is inside 'schemes { }'" in e for e in errors)


def test_solvers_wrapped_in_another_dictionary_are_reported_as_nested(tmp_path):
    def mutate(files):
        files["system/fvSolution"] = wrap_body(files["system/fvSolution"], "solution")

    errors = errors_of(write_case(tmp_path, "icoFoam", mutate), "icoFoam")
    assert (
        "system/fvSolution: solvers is inside 'solution { }'; OpenFOAM reads it only at the "
        "top level of the file: remove the wrapping dictionary"
    ) in errors
    assert not any("missing `solvers`" in e for e in errors)


def test_a_pison_dictionary_has_no_residual_control(tmp_path):
    def mutate(files):
        with_residual_control(files, "PISO")

    errors = steady_errors(tmp_path, "icoFoam", mutate)
    assert len(errors) == 1 and CRITERION in errors[0] and "function object" in errors[0]
