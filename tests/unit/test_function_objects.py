"""The static check of ``forces`` and ``forceCoeffs`` entries (``tools/function_objects``).

Every rule here was confirmed against OpenFOAM ESI v2512 by
``tests/integration/test_function_objects_openfoam.py``; these tests need no OpenFOAM.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from solver_cases import BOUNDARY, complete_case

from cfdagent.tools.case_check import check_case_consistency, parse_dictionary
from cfdagent.tools.case_requirements import MONITOR_SKELETON, NEEDS
from cfdagent.tools.function_objects import INCOMPRESSIBLE_SOLVERS, force_problems

HANDWRITTEN = Path(__file__).parents[1] / "fixtures" / "handwritten"
PATCH_NAMES = frozenset({"movingWall", "fixedWalls", "frontAndBack", "bodyGroup", "wall"})

PATCHES = "patches (fixedWalls);"
DENSITY = "rho rhoInf; rhoInf 2;"
REF = "magUInf 1; lRef 1; Aref 0.1;"
COFR = "CofR (0 0 0);"
LIFT_DRAG = "liftDir (0 1 0); dragDir (1 0 0);"
ORIGIN = "origin (0 0 0);"
FORCES = f"{PATCHES} {DENSITY} {COFR}"
COEFFS = f"{PATCHES} {DENSITY} {REF} {COFR} {LIFT_DRAG}"
NO_AXES = f"{PATCHES} {DENSITY} {ORIGIN}"
LIBS = "libs (forces);"


def entry(body=FORCES, kind="forces", name="body", libs=LIBS):
    return f"{name} {{ type {kind}; {libs} {body} writeControl timeStep; }}"


def coeffs(body=COEFFS, **kwargs):
    return entry(body, "forceCoeffs", **kwargs)


def problems(tmp_path, *entries, top="", functions=None, solver="pimpleFoam", names=PATCH_NAMES):
    """The force problems of a controlDict with these ``functions`` entries."""
    body = "\n".join(entries) if functions is None else functions
    path = tmp_path / "system" / "controlDict"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"application {solver};\n{top}\nfunctions\n{{\n{body}\n}}\n", encoding="utf-8")
    return force_problems(tmp_path, solver, names, [])


def only(found: list[str]) -> str:
    assert len(found) == 1, found
    return found[0]


@pytest.mark.parametrize("solver", ["icoFoam", "simpleFoam", "pimpleFoam"])
def test_complete_entries_have_no_problem(tmp_path, solver):
    assert problems(tmp_path, entry(), coeffs(name="coeffs"), solver=solver) == []


def test_all_problems_are_reported_at_once(tmp_path):
    found = problems(
        tmp_path,
        entry(f"{COFR}", name="first", libs=""),
        coeffs(f"patches (nothing); {DENSITY} {COFR}", name="second", libs=""),
    )
    text = "\n".join(found)
    # first: libs, patches, rho, rhoInf; second: libs, patch, magUInf, lRef, Aref, liftDir, dragDir
    for wanted in ("`patches`", "`rho rhoInf;`", "`rhoInf`", "forces library"):
        assert any("`first`" in line and wanted in line for line in found), (wanted, text)
    for wanted in ("`nothing`", "`magUInf`", "`lRef`", "`Aref`", "liftDir", "dragDir"):
        assert any("`second`" in line and wanted in line for line in found), (wanted, text)


def test_a_message_names_file_object_type_and_shows_a_generic_skeleton(tmp_path):
    message = only(problems(tmp_path, coeffs(COEFFS.replace("lRef 1;", ""), name="myCoeffs")))
    assert message.startswith("system/controlDict: function object `myCoeffs` (forceCoeffs): ")
    for part in ("libs (forces);", "rho rhoInf; rhoInf <density>;", "CofR (<x> <y> <z>);"):
        assert part in message
    assert "liftDir (<x> <y> <z>);" in message and "lRef <length>;" in message
    assert "pitchAxis" not in message
    forces = only(problems(tmp_path, entry(FORCES.replace(COFR, ""))))
    assert "(forces)" in forces and "CofR (<x> <y> <z>);" in forces
    assert "liftDir" not in forces and "magUInf" not in forces  # `forces` needs neither


@pytest.mark.parametrize("make", [entry, coeffs])
def test_missing_patches_is_reported(tmp_path, make):
    body = COEFFS if make is coeffs else FORCES
    assert "`patches`" in only(problems(tmp_path, make(body.replace(PATCHES, ""))))
    empty = only(problems(tmp_path, make(body.replace(PATCHES, "patches ();"))))
    assert "`patches` is empty" in empty


@pytest.mark.parametrize("make", [entry, coeffs])
@pytest.mark.parametrize("old", ["rho rhoInf; ", "rhoInf 2;"])
def test_incompressible_forces_need_rho_rhoinf(tmp_path, make, old):
    body = COEFFS if make is coeffs else FORCES
    message = only(problems(tmp_path, make(body.replace(old, ""))))
    assert ("`rho rhoInf;`" if old.startswith("rho ") else "`rhoInf`") in message


def test_a_density_field_is_not_there_for_an_incompressible_solver(tmp_path):
    message = only(problems(tmp_path, entry(FORCES.replace("rho rhoInf;", "rho rho;"))))
    assert "`rho rhoInf;`" in message


def test_an_unknown_solver_is_not_judged(tmp_path):
    assert problems(tmp_path, entry("", libs=""), solver="rhoPimpleFoam") == []


@pytest.mark.parametrize(
    ("name", "good"), [("rhoInf", "2"), ("magUInf", "1"), ("lRef", "1"), ("Aref", "0.1")]
)
def test_reference_values_must_be_present_and_positive(tmp_path, name, good):
    for bad in ("", f"{name} 0;", f"{name} -{good};", f"{name} -1e-3;"):
        body = COEFFS.replace(f"{name} {good};", bad)
        assert body != COEFFS
        assert f"`{name}`" in only(problems(tmp_path, coeffs(body))), bad
    for fine in ("1e-3", "+2.5", "1000"):
        assert (
            problems(tmp_path, coeffs(COEFFS.replace(f"{name} {good};", f"{name} {fine};"))) == []
        )


def test_forces_need_no_coefficient_reference_values(tmp_path):
    assert problems(tmp_path, entry(f"{FORCES} lRef 0;")) == []


def test_cofr_form_needs_lift_and_drag_directions(tmp_path):
    for name in ("liftDir", "dragDir"):
        body = COEFFS.replace(f"{name} (0 1 0);", "").replace(f"{name} (1 0 0);", "")
        message = only(problems(tmp_path, coeffs(body)))
        assert f"`{name}`" in message and "CofR" in message
    assert problems(tmp_path, entry(FORCES)) == []  # `forces` needs nothing more
    assert problems(tmp_path, coeffs(f"{COEFFS} pitchAxis (1 0 0);")) == []  # never read


PAIRS = [("e1", "e2"), ("e2", "e3"), ("e3", "e1"), ("axis", "direction")]


@pytest.mark.parametrize("kind", ["forces", "forceCoeffs"])
@pytest.mark.parametrize(("first", "second"), PAIRS)
def test_origin_form_accepts_every_axis_pair(tmp_path, kind, first, second):
    body = f"{NO_AXES} {REF} {first} (1 0 0); {second} (0 1 0);"
    assert problems(tmp_path, entry(body, kind)) == []  # no liftDir or dragDir needed


@pytest.mark.parametrize("kind", ["forces", "forceCoeffs"])
def test_origin_form_needs_a_complete_axis_pair(tmp_path, kind):
    base = f"{NO_AXES} {REF}"
    for axes in ("", "e1 (1 0 0);", "e2 (1 0 0); axis (0 0 1);", LIFT_DRAG):
        message = only(problems(tmp_path, entry(f"{base} {axes}", kind)))
        assert "(e1, e2)" in message and "CofR" in message, axes
    no_origin = f"{PATCHES} {DENSITY} {REF} e1 (1 0 0); e2 (0 1 0);"
    assert "`origin`" in only(problems(tmp_path, entry(no_origin, kind)))
    rotation = "rotation { type axes; e1 (1 0 0); e3 (0 0 1); }"
    assert problems(tmp_path, entry(f"{base} {rotation}", kind)) == []
    only(problems(tmp_path, entry(f"{PATCHES} {DENSITY} {REF} {rotation}", kind)))


def test_neither_cofr_nor_origin_is_one_problem(tmp_path):
    message = only(problems(tmp_path, entry(f"{PATCHES} {DENSITY}")))
    assert "`CofR`" in message


def test_a_coordinate_system_wins_over_everything_else(tmp_path):
    system = "coordinateSystem { rotation { type axes; e1 (1 0 0); e3 (0 0 1); } }"
    body = f"{PATCHES} {DENSITY} {REF} {COFR} liftDir (0 0 0); {system}"
    assert problems(tmp_path, coeffs(body)) == []
    assert problems(tmp_path, coeffs(f"{PATCHES} {DENSITY} {REF} {system}")) == []


@pytest.mark.parametrize("name", ["liftDir", "dragDir"])
def test_zero_or_parallel_lift_and_drag_are_reported(tmp_path, name):
    body = COEFFS.replace(f"{name} (0 1 0);", f"{name} (0 0 0);").replace(
        f"{name} (1 0 0);", f"{name} (0 0 0);"
    )
    message = only(problems(tmp_path, coeffs(body)))
    assert f"`{name}`" in message and "zero length" in message


@pytest.mark.parametrize("lift", ["(2 0 0)", "(-1 0 0)", "(1e3 0 0)"])
def test_parallel_lift_and_drag_are_reported(tmp_path, lift):
    message = only(problems(tmp_path, coeffs(COEFFS.replace("(0 1 0)", lift))))
    assert "parallel" in message and "liftDir" in message and "dragDir" in message


@pytest.mark.parametrize(("first", "second"), PAIRS)
def test_zero_or_parallel_axes_are_reported(tmp_path, first, second):
    for a, b, word, named in (
        ("(0 0 0)", "(0 1 0)", "zero length", [first]),
        ("(1 0 0)", "(0 0 0)", "zero length", [second]),
        ("(0 1 1)", "(0 2 2)", "parallel", [first, second]),
        ("(0 1 1)", "(0 -1 -1)", "parallel", [first, second]),
    ):
        message = only(problems(tmp_path, entry(f"{NO_AXES} {first} {a}; {second} {b};")))
        assert word in message and all(f"`{name}`" in message for name in named), message


def test_only_the_pair_that_openfoam_reads_is_judged(tmp_path):
    good, bad = "e1 (1 0 0); e2 (0 1 0);", "axis (0 0 0); direction (0 0 0);"
    assert problems(tmp_path, entry(f"{NO_AXES} {good} {bad}")) == []
    rotation = "rotation { type axes; e1 (1 0 0); e3 (0 0 1); }"
    assert problems(tmp_path, entry(f"{NO_AXES} {rotation} e1 (1 0 0); e2 (0 0 0);")) == []
    # with CofR the axes are not read at all
    assert problems(tmp_path, entry(f"{FORCES} e1 (1 0 0); e2 (1 0 0);")) == []


def test_directions_that_are_not_perpendicular_are_not_a_problem_of_this_check(tmp_path):
    assert problems(tmp_path, coeffs(COEFFS.replace("(0 1 0)", "(1 1 0)"))) == []
    assert problems(tmp_path, entry(f"{NO_AXES} e1 (1 0 0); e2 (1 1e-3 0);")) == []


def test_unknown_patch_is_reported_but_groups_and_regex_are_accepted(tmp_path):
    for names in (
        "(movingWall fixedWalls)",
        "(bodyGroup)",
        "(wall)",
        '("body.*")',
        "1(fixedWalls)",
    ):
        assert problems(tmp_path, entry(FORCES.replace("(fixedWalls)", names))) == [], names
    message = only(problems(tmp_path, entry(FORCES.replace("(fixedWalls)", "(fixedWalls nose)"))))
    assert "`nose`" in message and "fixedWalls`" not in message.split("patches (")[0]
    both = only(problems(tmp_path, entry(FORCES.replace("(fixedWalls)", "(nose tail)"))))
    assert "`nose`" in both and "`tail`" in both


def test_without_mesh_names_patches_are_not_judged(tmp_path):
    assert problems(tmp_path, entry(FORCES.replace("(fixedWalls)", "(nose)")), names=()) == []


@pytest.mark.parametrize(
    "other",
    [
        "info { type solverInfo; libs (utilityFunctionObjects); fields (U); }",
        "line { type sets; libs (sampling); }",
        "avg { type fieldAverage; libs (fieldFunctionObjects); }",
    ],
)
def test_missing_forces_library_is_reported_beside_other_libraries(tmp_path, other):
    message = only(problems(tmp_path, other, entry(libs="")))
    assert "forces library" in message and "add `libs (forces);`" in message


@pytest.mark.parametrize(
    "libs",
    [
        "libs (forces);",
        'libs ("libforces.so");',
        'libs ("forces.so");',
        "libs (utilityFunctionObjects forces);",
        'libs ("/opt/somewhere/lib/libforces.so");',
        "functionObjectLibs (forces);",
        "libs 1(forces);",
        "libs (sixDoFRigidBodyMotion);",
        'libs ("libsixDoFRigidBodyState.so");',
        "libs (rigidBodyMeshMotion);",
    ],
)
def test_every_way_of_naming_the_library_in_the_entry(tmp_path, libs):
    assert problems(tmp_path, entry(libs=libs)) == []


@pytest.mark.parametrize("libs", ['libs ("libforcesExtra.so");', "libs (fieldFunctionObjects);"])
def test_a_similar_library_name_does_not_count(tmp_path, libs):
    only(problems(tmp_path, entry(libs=libs)))


def test_the_library_may_come_from_an_earlier_entry_functions_or_the_top_level(tmp_path):
    bare = entry(libs="")
    assert problems(tmp_path, entry(name="first"), bare) == []
    other = "info { type solverInfo; libs (utilityFunctionObjects forces); }"
    assert problems(tmp_path, other, bare) == []
    assert problems(tmp_path, LIBS, bare) == []
    assert problems(tmp_path, bare, LIBS) == []
    assert problems(tmp_path, bare, top=LIBS) == []
    only(problems(tmp_path, bare, entry(name="later")))  # loaded too late for the first
    only(problems(tmp_path, entry(f"{FORCES} enabled false;", name="off"), bare))
    only(problems(tmp_path, bare, top="functionObjectLibs (forces);"))
    only(problems(tmp_path, "functionObjectLibs (forces);", bare))


@pytest.mark.parametrize(
    "silence",
    [
        {"top": '#include "settings"'},
        {"top": '#includeEtc "caseDicts/settings"'},
        {"top": "#inputMode merge"},
        {"top": "$shared;"},
        {"functions": '#include "settings"\n' + entry("", libs="")},
        {"functions": '#includeEtc "caseDicts/settings"\n' + entry("", libs="")},
        {"functions": "#remove (other)\n" + entry("", libs="") + "\nother { }"},
        {"functions": "$shared;\n" + entry("", libs="")},
        {"functions": "${shared};\n" + entry("", libs="")},
        # an include that follows an includeFunc with arguments must still be seen
        {"functions": '#includeFunc solverInfo(U,p)\n#include "settings"\n' + entry("", libs="")},
        {"functions": '#includeFunc solverInfo (U p)\n#include "settings"\n' + entry("", libs="")},
        {"functions": '#includeFunc probes(p)(U)\n#includeEtc "x"\n' + entry("", libs="")},
    ],
    ids=lambda silence: " ".join(" ".join(silence.values()).split())[:60],
)
def test_unsure_forms_are_silent(tmp_path, silence):
    kwargs = dict(silence)
    if "functions" not in kwargs:
        assert problems(tmp_path, entry("", libs=""), **kwargs) == []
    else:
        assert problems(tmp_path, **kwargs) == []


@pytest.mark.parametrize(
    "body",
    [
        '#include "forceSettings"',
        '#includeEtc "caseDicts/postProcessing/forces/forcesIncompressible"',
        "$base;",
        "${base};",
        "$base; patches (nose);",
        "patches $body;",
        "patches ($body);",
        "patches (nose $body);",
        "patches (${body});",
        f'patches (nose); CofR #calc "vector(0, 0, 0)"; {DENSITY}',
        "rho $density;",
        "magUInf $speed;",
        "liftDir ($x 1 0);",
        "binData { direction $:dir; }",
        'binData { #include "bins" }',
        "enabled false;",
        "enabled no;",
        "enabled off;",
        "enabled $switch;",
        "directForceDensity true;",
        "directForceDensity yes;",
    ],
)
def test_an_unsure_entry_is_silent(tmp_path, body):
    assert problems(tmp_path, f"body {{ type forceCoeffs; {body} }}") == []


@pytest.mark.parametrize("kind", ["$kind", "${kind}", '#calc "word"'])
def test_a_macro_type_is_silent(tmp_path, kind):
    assert problems(tmp_path, f"body {{ type {kind}; }}") == []


@pytest.mark.parametrize("switch", ["enabled true;", "directForceDensity no;"])
def test_switches_that_change_nothing_do_not_silence(tmp_path, switch):
    only(problems(tmp_path, entry(f"{FORCES.replace(PATCHES, '')} {switch}")))


def test_a_disabled_entry_does_not_silence_its_neighbour(tmp_path):
    off = "off { type forces; enabled false; }"
    message = only(problems(tmp_path, off, entry(FORCES.replace(PATCHES, ""))))
    assert "`body`" in message


@pytest.mark.parametrize(
    "line", ["#includeFunc solverInfo", "#includeFunc solverInfo(U,p)", '#includeFunc "a(U)"']
)
def test_an_include_func_alone_does_not_silence_a_sibling_entry(tmp_path, line):
    message = only(problems(tmp_path, line, entry(FORCES.replace(PATCHES, ""))))
    assert "`patches`" in message
    # but it may load any library, so the rule about the library is silent
    assert problems(tmp_path, line, entry(libs="")) == []


@pytest.mark.parametrize(
    "silence",
    [
        {"top": 'extra { #include "settings" }'},
        {"functions": 'info { type solverInfo; #include "info" }\n' + entry(libs="")},
        {"top": "libs ($extra);"},
        {"top": 'libs ("$FOAM_USER_LIBBIN/libmine.so");'},
        {"top": "libs (${extra});"},
        {"functions": "libs $extra;\n" + entry(libs="")},
        {"functions": "other { type x; libs ($extra); }\n" + entry(libs="")},
    ],
    ids=lambda silence: " ".join(" ".join(silence.values()).split())[:60],
)
def test_the_library_rule_is_silent_when_a_library_may_be_hidden(tmp_path, silence):
    if "functions" in silence:
        assert problems(tmp_path, **silence) == []
    else:
        assert problems(tmp_path, entry(libs=""), **silence) == []


@pytest.mark.parametrize(
    "body",
    [
        "patches fixedWalls;",  # not a list
        "patches 1{fixedWalls};",
        "libs forces;",
        "patches ((fixedWalls));",
        "patches (wall.*);",
        "magUInf [0 1 -1 0 0 0 0] 1;",
        "magUInf fast;",
        "liftDir 1 0 0;",
        "liftDir (0 1);",
        "liftDir (a b c);",
    ],
)
def test_a_form_the_check_does_not_understand_is_accepted(tmp_path, body):
    key = body.split()[0]
    kept = " ".join(f"{line};" for line in COEFFS.split(";") if line and line.split()[0] != key)
    assert problems(tmp_path, coeffs(f"{kept} {body}")) == []


def test_blocks_of_one_name_are_merged_as_openfoam_does(tmp_path):
    assert problems(tmp_path, entry(), "body { type forces; log yes; }") == []
    second_block = "}" + chr(10) + "functions" + chr(10) + "{"
    assert problems(tmp_path, entry(name="a"), second_block, coeffs(name="b", libs="")) == []
    bare = entry(FORCES.replace(PATCHES, ""), name="b", libs="")
    found = problems(tmp_path, entry(name="a", libs=""), second_block, bare)
    assert len(found) == 3  # both blocks are judged: a (library), b (patches, library)


@pytest.mark.parametrize("written", ["$defaults", "${defaults}", "$:defaults"])
def test_an_expansion_without_a_semicolon_is_not_lost(tmp_path, written):
    assert problems(tmp_path, f"body {{ type forces; {written} }}") == []
    assert problems(tmp_path, f"body {{ type forces; {written} extra {{ n 1; }} }}") == []
    nested = f"body {{ type forces; extra {{ n 1; {written} }} }}"
    assert problems(tmp_path, nested) == []


def test_an_expansion_without_a_semicolon_may_supply_libraries(tmp_path):
    bare = entry(libs="")
    assert problems(tmp_path, bare, "$shared") == []
    assert problems(tmp_path, "$shared", "other { type probes; }", bare) == []
    assert problems(tmp_path, bare, top="$shared") == []  # before ``functions {``
    path = tmp_path / "system" / "controlDict"
    path.write_text(f"functions {{ {bare} }}\n$shared\n", encoding="utf-8")
    assert force_problems(tmp_path, "icoFoam", PATCH_NAMES, []) == []


@pytest.mark.parametrize("kind", ["forces", "forceCoeffs"])
def test_the_old_name_coordinate_rotation_is_read_as_rotation(tmp_path, kind):
    old = "coordinateRotation { type axes; e1 (1 0 0); e3 (0 0 1); }"
    body = f"{NO_AXES} {REF} {old}"
    assert problems(tmp_path, entry(body, kind)) == []
    assert problems(tmp_path, entry(f"{body} e1 (1 0 0); e2 (0 0 0);", kind)) == []
    without_origin = f"{PATCHES} {DENSITY} {REF} {old}"
    assert "`origin`" in only(problems(tmp_path, entry(without_origin, kind)))


@pytest.mark.parametrize("written", ["$a", "${a}", "$:a", "$a;", "${a};"])
def test_the_entry_after_an_expansion_is_kept(written):
    parsed = parse_dictionary(f"{written}\nname value;\nblock {{ {written}\n other 1; }}")
    assert parsed["name"] == ["value"] and parsed["block"]["other"] == ["1"]
    assert written.rstrip(";") in parsed and written.rstrip(";") in parsed["block"]


def test_an_expansion_that_names_a_block_stays_its_key():
    assert parse_dictionary("${name} { a 1; }")["${name}"] == {"a": ["1"]}


@pytest.mark.parametrize("written", ["$common", "${common}"])
def test_the_other_checks_see_the_entry_after_an_expansion(tmp_path, written):
    root = _consistency_case(tmp_path, entry())
    for name, key in (
        ("system/controlDict", "application "),
        ("system/controlDict", "endTime "),
        ("system/controlDict", "writeInterval "),
        ("system/fvSolution", "    pRefCell "),
    ):
        path = root / name
        text = path.read_text(encoding="utf-8")
        assert text.count(key) >= 1, key
        path.write_text(text.replace(key, f"{written}\n{key}", 1), encoding="utf-8")
    assert check_case_consistency(root, "icoFoam").errors == []


def test_without_any_axes_the_directions_of_the_cofr_form_are_reported_too(tmp_path):
    body = f"{PATCHES} {DENSITY} {REF} liftDir (0 0 0);"
    found = problems(tmp_path, coeffs(body))
    assert len(found) == 3, found  # no CofR, no dragDir, liftDir of zero length
    assert any("no `CofR`" in line for line in found)
    assert any("no `dragDir`" in line for line in found)
    assert any("`liftDir` has zero length" in line for line in found)
    # with axes beside, the origin is what is missing: the directions are not asked for
    only(problems(tmp_path, coeffs(f"{PATCHES} {DENSITY} {REF} e1 (1 0 0); e3 (0 0 1);")))


def test_repeated_blocks_are_merged_in_linear_time(tmp_path):
    text = "".join(f"a {{ k{i} 1; #x{i} y }}\n" for i in range(60_000))
    started = time.perf_counter()
    parsed = parse_dictionary(text)
    assert time.perf_counter() - started < 5.0  # copying at every repeat takes far longer
    assert len(parsed["a"]) == 60_001 and len(parsed["a"]["#"]) == 60_000


def test_other_function_object_types_are_ignored(tmp_path):
    others = [
        "a { type solverInfo; }",
        "b { type probes; }",
        "c { type forcesCompressibleLike; }",
        "d { libs (forces); }",
        LIBS,
    ]
    assert problems(tmp_path, *others) == []


@pytest.mark.parametrize("text", ["", "functions $shared;\n", "functions\n{\n"])
def test_a_control_dictionary_without_readable_functions_is_silent(tmp_path, text):
    path = tmp_path / "system" / "controlDict"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    assert force_problems(tmp_path, "icoFoam", PATCH_NAMES, []) == []
    assert force_problems(tmp_path / "nothing", "icoFoam", PATCH_NAMES, []) == []


def test_an_unreadable_control_dictionary_is_noted_once(tmp_path):
    path = tmp_path / "system" / "controlDict"
    path.parent.mkdir(parents=True)
    path.write_text("functions\n{\n", encoding="utf-8")
    skipped: list[str] = []
    force_problems(tmp_path, "icoFoam", PATCH_NAMES, skipped)
    force_problems(tmp_path, "icoFoam", PATCH_NAMES, skipped)
    assert len(skipped) == 1 and skipped[0].startswith("system/controlDict ")


@pytest.mark.parametrize(
    "text",
    [
        '#includeFunc solverInfo(U,p)\n#include "x"\n',
        '#includeFunc probes ( p (a) )\n#include "x"\n',
        '#includeFunc solverInfo\n#include "x"\n',
        'key value #include "x"\n;',
        '#remove (a)\n#include "x"\n',
    ],
)
def test_the_parser_records_every_directive(text):
    assert "#include" in parse_dictionary(text)["#"]


def test_the_parser_keeps_the_entry_after_an_include_func_with_arguments():
    parsed = parse_dictionary("#includeFunc probes(p)\nname value;\n")
    assert parsed["name"] == ["value"] and parsed["#"] == ["#includeFunc"]


def test_the_parser_reads_a_braced_variable_as_one_word():
    parsed = parse_dictionary("libs (${extra});\ncentre ${:point};\n")
    assert parsed["libs"] == ["(", "${extra}", ")"]
    assert parsed["centre"] == ["${:point}"]


@pytest.mark.parametrize(
    "case", sorted(HANDWRITTEN.glob("*/case")), ids=lambda path: path.parent.name
)
def test_handwritten_cases_have_no_force_problems(case):
    # the mesh of a hand-written case is made at calibration time: patch names are not judged here
    assert force_problems(case, _application(case), (), []) == []


def _application(case: Path) -> str:
    text = (case / "system" / "controlDict").read_text(encoding="utf-8")
    return parse_dictionary(text)["application"][0]


def test_the_handwritten_cases_include_force_entries():
    texts = [
        (case / "system" / "controlDict").read_text(encoding="utf-8")
        for case in HANDWRITTEN.glob("*/case")
    ]
    assert sum("forceCoeffs" in text for text in texts) >= 2  # the test above judges something


def _consistency_case(root: Path, functions: str, boundary: str = BOUNDARY) -> Path:
    files = complete_case("icoFoam")
    files["system/controlDict"] += f"functions\n{{\n{functions}\n}}\n"
    files["constant/polyMesh/boundary"] = boundary
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def test_the_solvers_judged_are_the_solvers_the_completeness_check_knows():
    assert INCOMPRESSIBLE_SOLVERS == frozenset(NEEDS)


def test_the_monitor_skeleton_passes_the_check_once_filled_in(tmp_path):
    filled = MONITOR_SKELETON.removeprefix("functions { ").removesuffix(" }")
    for placeholder, value in {
        "<name>": "monitor",
        "<patch>": "fixedWalls",
        "<density>": "1",
        "<speed>": "1",
        "<length>": "1",
        "<area>": "1",
    }.items():
        filled = filled.replace(placeholder, value)
    filled = filled.replace("liftDir (<x> <y> <z>)", "liftDir (0 1 0)")
    filled = filled.replace("dragDir (<x> <y> <z>)", "dragDir (1 0 0)")
    filled = filled.replace("(<x> <y> <z>)", "(0 0 0)")
    assert "<" not in filled
    for part in ("rho rhoInf;", "rhoInf 1;", "CofR (0 0 0);", "liftDir", "magUInf"):
        assert part in filled
    assert problems(tmp_path, filled) == []


def test_case_consistency_includes_force_problems(tmp_path):
    root = _consistency_case(tmp_path, entry(FORCES.replace("(fixedWalls)", "(nose)")))
    result = check_case_consistency(root, "icoFoam")
    assert not result.ok and "`nose`" in only(result.errors)
    assert "system/controlDict" not in result.data["passed"]


def test_case_consistency_knows_patches_groups_and_the_wall_group(tmp_path):
    grouped = BOUNDARY.replace(
        "inGroups List<word> 1(wall); nFaces 10", "inGroups 2(lid top); nFaces 10"
    )
    ok = _consistency_case(
        tmp_path / "ok", entry(FORCES.replace("(fixedWalls)", "(lid top wall movingWall)")), grouped
    )
    assert check_case_consistency(ok, "icoFoam").errors == []
    bare = BOUNDARY.replace("inGroups List<word> 1(wall); ", "")
    implicit = _consistency_case(
        tmp_path / "implicit", entry(FORCES.replace("(fixedWalls)", "(wall)")), bare
    )
    assert check_case_consistency(implicit, "icoFoam").errors == []
    no_walls = bare.replace("type wall;", "type patch;")
    none = _consistency_case(
        tmp_path / "none", entry(FORCES.replace("(fixedWalls)", "(wall)")), no_walls
    )
    assert any("`wall`" in line for line in check_case_consistency(none, "icoFoam").errors)
