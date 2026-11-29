"""The force function-object rules against the real function objects of the image.

Each row is one ``functions`` block of a tiny 2D case that takes a few time steps. The test looks
at the **output files**, not at the exit status: several defects only print a warning and let the
run finish. The run did what the dictionary asks for when every requested object wrote values that
are not all zero, no patch name went unmatched, the axes in the header of ``coefficient.dat`` are
the requested ones and, because the header of ``force.dat`` has no axes, the force components are
those of a reference run expressed in the requested axes. A row that is a defect must fail this
and be reported by ``check_case_consistency``; a valid row must pass it and not be reported. This
keeps ``tests/unit/test_function_objects.py`` tied to what OpenFOAM does.

``blockMesh`` makes the mesh: allowed for test fixtures only.
"""

import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "unit"))
from solver_cases import complete_case  # noqa: E402

from cfdagent.tools.case_check import check_case_consistency  # noqa: E402

pytestmark = pytest.mark.integration

# icoFoam takes the viscous stress from transportProperties, simpleFoam and pimpleFoam from the
# turbulence model.
SOLVERS = ("icoFoam", "simpleFoam", "pimpleFoam")

BLOCK_MESH = """FoamFile { version 2.0; format ascii; class dictionary; object blockMeshDict; }
convertToMeters 1;
vertices ((0 0 0) (1 0 0) (1 1 0) (0 1 0) (0 0 0.1) (1 0 0.1) (1 1 0.1) (0 1 0.1));
blocks (hex (0 1 2 3 4 5 6 7) (8 8 1) simpleGrading (1 1 1));
edges ();
boundary
(
    movingWall { type wall; inGroups (lidGroup); faces ((3 7 6 2)); }
    fixedWalls { type wall; faces ((0 4 7 3) (2 6 5 1) (1 5 4 0)); }
    frontAndBack { type empty; faces ((0 3 2 1) (4 5 6 7)); }
);
"""

# One frame for every form that gives axes: a rotation about z, so that each in-plane component
# of the force differs from the global one.
DRAG = (0.6, 0.8, 0.0)
SIDE = (0.0, 0.0, -1.0)
LIFT = (-0.8, 0.6, 0.0)
GLOBAL_FRAME = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def vec(v) -> str:
    return "(" + " ".join(f"{c:g}" for c in v) + ")"


PATCHES = "patches (fixedWalls);"
DENSITY = "rho rhoInf; rhoInf 2;"
WRITE = "writeControl timeStep; writeInterval 1;"
BASE = f"{PATCHES} {DENSITY} {WRITE}"
REF = "magUInf 1; lRef 1; Aref 0.1;"
COFR = "CofR (0.5 0.5 0.05);"
ORIGIN = "origin (0.5 0.5 0.05);"
LIFT_DRAG = f"liftDir {vec(LIFT)}; dragDir {vec(DRAG)};"
FORCES = f"{BASE} {COFR}"
COEFFS = f"{BASE} {REF} {COFR} {LIFT_DRAG}"
E1, E2, E3 = f"e1 {vec(DRAG)};", f"e2 {vec(SIDE)};", f"e3 {vec(LIFT)};"
AXIS, DIRECTION = f"axis {vec(LIFT)};", f"direction {vec(DRAG)};"
ROTATION = f"rotation {{ type axes; {E1} {E3} }}"
OLD_ROTATION = f"coordinateRotation {{ type axes; {E1} {E3} }}"
LIBS = "libs (forces);"


def obj(body: str, kind: str = "forces", name: str = "a", libs: str = LIBS) -> str:
    return f"{name} {{ type {kind}; {libs} {body} }}"


def coeffs(body: str = COEFFS, **kwargs) -> str:
    return obj(body, "forceCoeffs", **kwargs)


def functions(*entries: str) -> str:
    return "functions\n{\n" + "\n".join(entries) + "\n}\n"


SOLVER_INFO = "info { type solverInfo; libs (utilityFunctionObjects); fields (U p); }"
SAMPLE_SETS = (
    "line { type sets; libs (sampling); setFormat raw; fields (U); "
    "interpolationScheme cellPoint; sets ( s { type uniform; axis x; start (0 0.5 0.05); "
    "end (1 0.5 0.05); nPoints 3; } ); }"
)


@dataclass(frozen=True)
class Want:
    """What an object must write: the force on ``patches`` in ``frame``, or the header axes."""

    kind: str = "forces"
    patches: str = "fixedWalls"
    frame: tuple = GLOBAL_FRAME  # forces: the requested local axes
    drag: tuple = DRAG  # forceCoeffs: the requested header axes
    lift: tuple = LIFT


ROTATED = (DRAG, SIDE, LIFT)
WANT_F = {"a": Want()}
WANT_F_ROT = {"a": Want(frame=ROTATED)}
WANT_C = {"a": Want(kind="forceCoeffs")}


@dataclass(frozen=True)
class Row:
    label: str
    block: str  # the functions block
    want: dict = field(default_factory=lambda: dict(WANT_F))
    top: str = ""  # top-level entries of controlDict, outside ``functions``
    files: dict = field(default_factory=dict)  # further files of the case
    strip_groups: bool = False  # remove every inGroups entry of the mesh


def one(label, entry, want=None, **kwargs) -> Row:
    return Row(label, functions(entry), dict(want or WANT_F), **kwargs)


def without(text: str, part: str) -> str:
    assert part in text, f"{part!r} is not in the row it should be removed from"
    return text.replace(part, "")


def swapped(text: str, old: str, new: str) -> str:
    assert old in text, f"{old!r} is not in the row it should be changed in"
    return text.replace(old, new)


def with_patches(names: str) -> str:
    return swapped(FORCES, PATCHES, f"patches {names};")


def e_pair(*axes: str) -> str:
    return obj(f"{BASE} {ORIGIN} " + " ".join(axes))


def e_pair_c(*axes: str) -> str:
    return coeffs(f"{BASE} {REF} {ORIGIN} " + " ".join(axes))


INCLUDED = obj(FORCES)
STOCK = "caseDicts/postProcessing/forces/"
VALID = [
    one("forces CofR only", obj(FORCES)),
    one("coeffs CofR", coeffs(), WANT_C),
    one("coeffs CofR with pitchAxis", coeffs(f"{COEFFS} pitchAxis (0 0 1);"), WANT_C),
    one("coeffs CofR with unread pitchAxis", coeffs(f"{COEFFS} pitchAxis (1 0 0);"), WANT_C),
    one("forces CofR ignores lift and drag", obj(f"{FORCES} {LIFT_DRAG}")),
    one("forces origin e1 e2", e_pair(E1, E2), WANT_F_ROT),
    one("forces origin e2 e3", e_pair(E2, E3), WANT_F_ROT),
    one("forces origin e3 e1", e_pair(E3, E1), WANT_F_ROT),
    one("forces origin axis direction", e_pair(AXIS, DIRECTION), WANT_F_ROT),
    one("forces origin rotation", e_pair(ROTATION), WANT_F_ROT),
    one("forces rotation wins over a bad pair", e_pair(ROTATION, E1, "e2 (0 0 0);"), WANT_F_ROT),
    one("coeffs origin e1 e2", e_pair_c(E1, E2), WANT_C),
    one("coeffs origin e2 e3", e_pair_c(E2, E3), WANT_C),
    one("coeffs origin e3 e1", e_pair_c(E3, E1), WANT_C),
    one("coeffs origin axis direction", e_pair_c(AXIS, DIRECTION), WANT_C),
    one("coeffs origin rotation", e_pair_c(ROTATION), WANT_C),
    one(
        "forces coordinateSystem",
        obj(f"{BASE} coordinateSystem {{ {ORIGIN} {ROTATION} }}"),
        WANT_F_ROT,
    ),
    one(
        "coeffs coordinateSystem",
        coeffs(f"{BASE} {REF} coordinateSystem {{ {ORIGIN} {ROTATION} }}"),
        WANT_C,
    ),
    one(
        "coeffs coordinateSystem without origin wins over lift and drag",
        coeffs(f"{BASE} {REF} {COFR} liftDir (0 0 0); coordinateSystem {{ {ROTATION} }}"),
        WANT_C,
    ),
    Row("include", functions('#include "forceEntry"'), files={"system/forceEntry": INCLUDED}),
    one(
        "includeEtc stock forces",
        f'a {{ #includeEtc "{STOCK}forcesIncompressible"\n {PATCHES} rhoInf 2; {COFR} {WRITE} }}',
    ),
    one(
        "includeEtc stock coefficients",
        f'a {{ #includeEtc "{STOCK}forceCoeffsIncompressible.cfg"\n '
        f"{PATCHES} {REF} {COFR} {LIFT_DRAG} {WRITE} }}",
        WANT_C,
    ),
    Row("includeFunc beside an entry", functions("#includeFunc solverInfo(U,p)", obj(FORCES))),
    Row(
        "include after includeFunc",
        functions("#includeFunc solverInfo(U,p)", '#include "forceEntry"'),
        files={"system/forceEntry": INCLUDED},
    ),
    Row(
        "dollar entry",
        functions(obj(FORCES), "b { $a; patches (movingWall); }"),
        {"a": Want(), "b": Want(patches="movingWall")},
    ),
    one(
        "dollar values",
        obj(f"patches $body; rho rhoInf; rhoInf $density; CofR $centre; {WRITE}"),
        top="body (fixedWalls); density 2; centre (0.5 0.5 0.05);",
    ),
    one(
        "braced dollar values in lists",
        obj(f"patches (${{bodyName}}); rho rhoInf; rhoInf ${{density}}; {COFR} {WRITE}"),
        top="bodyName fixedWalls; density 2;",
    ),
    one("dollar in libs", obj(FORCES, libs="libs ($forceLib);"), top="forceLib forces;"),
    Row("disabled defective entry", functions(obj(FORCES), obj("enabled false;", name="off"))),
    one("patch group", obj(with_patches("(lidGroup)")), {"a": Want(patches="movingWall")}),
    one(
        "wall group",
        obj(with_patches("(wall)")),
        {"a": Want(patches="movingWall fixedWalls")},
    ),
    one(
        "wall group not written in the mesh",
        obj(with_patches("(wall)")),
        {"a": Want(patches="movingWall fixedWalls")},
        strip_groups=True,
    ),
    one("quoted regular expression", obj(with_patches('(".*edWalls")'))),
    one("libs shared object name", obj(FORCES, libs='libs ("libforces.so");')),
    one("libs bare file name", obj(FORCES, libs='libs ("forces.so");')),
    one("functionObjectLibs in the entry", obj(FORCES, libs="functionObjectLibs (forces);")),
    Row(
        "libs in an earlier force entry",
        functions(obj(FORCES, name="first"), obj(FORCES, libs="")),
        {"first": Want(), "a": Want()},
    ),
    Row(
        "libs in an earlier entry of another type",
        functions(
            "info { type solverInfo; libs (utilityFunctionObjects forces); fields (U); }",
            obj(FORCES, libs=""),
        ),
    ),
    Row("libs in functions", functions(LIBS, obj(FORCES, libs=""))),
    Row("libs in functions after the entry", functions(obj(FORCES, libs=""), LIBS)),
    one("libs at the top level", obj(FORCES, libs=""), top=LIBS),
    # an expansion needs no ``;`` before a closing brace or before a sub-dictionary
    *[
        Row(
            f"expansion without semicolon {written}",
            functions(f"a {{ type forces; {WRITE} {written} }}"),
            top=f"defaults {{ {LIBS} {FORCES} }}",
        )
        for written in ("$defaults", "${defaults}", "$:defaults")
    ],
    Row(
        "expansion before a sub-dictionary",
        functions(f"a {{ type forces; {WRITE} $defaults extra {{ count 1; }} }}"),
        top=f"defaults {{ {LIBS} {FORCES} }}",
    ),
    Row(
        "expansion at the end of functions supplies libs",
        functions(obj(FORCES, libs=""), "$shared"),
        top=f"shared {{ {LIBS} }}",
    ),
    Row(
        "expansion before functions supplies libs",
        functions(obj(FORCES, libs="")),
        top=f"shared {{ {LIBS} }}\n$shared",
    ),
    # the entry that follows an expansion without ``;`` is read
    *[
        Row(
            f"entry after an expansion {written}",
            functions(f"a {{ type forces; {LIBS} {written}\n{PATCHES} rhoInf 2; {COFR} {WRITE} }}"),
            top="common { rho rhoInf; }",
        )
        for written in ("$common", "${common}", "$:common")
    ],
    # the old name of ``rotation``
    one("forces coordinateRotation", e_pair(OLD_ROTATION), WANT_F_ROT),
    one("coeffs coordinateRotation", e_pair_c(OLD_ROTATION), WANT_C),
    one(
        "forces coordinateRotation wins over a bad pair",
        e_pair(OLD_ROTATION, E1, "e2 (0 0 0);"),
        WANT_F_ROT,
    ),
    # libraries that are linked with the forces library load it too
    *[
        one(f"libs {library}", obj(FORCES, libs=f"libs ({library});"))
        for library in ("sixDoFRigidBodyMotion", "sixDoFRigidBodyState", "rigidBodyMeshMotion")
    ],
    one("patch list of one repeated name", obj(with_patches("1{fixedWalls}"))),
    # OpenFOAM merges two blocks of one name
    Row("entry written in two blocks", functions(obj(FORCES), "a { type forces; log yes; }")),
    Row(
        "two functions blocks",
        functions(obj(FORCES)) + functions(coeffs(name="b", libs="")),
        {"a": Want(), "b": Want(kind="forceCoeffs")},
    ),
]


def _changes(label, text, kind, want, changes):
    """One defect row per change of a valid entry body: (what, old text, new text)."""
    return [
        one(f"{label} {what}", obj(swapped(text, old, new), kind), want)
        for what, old, new in changes
    ]


def _bad_number(name: str, good: str) -> list[tuple[str, str, str]]:
    entry = f"{name} {good};"
    return [
        (f"no {name}", entry, ""),
        (f"zero {name}", entry, f"{name} 0;"),
        (f"negative {name}", entry, f"{name} -{good};"),
    ]


DEFECTS = [
    *_changes("forces", FORCES, "forces", WANT_F, [("no patches", PATCHES, "")]),
    *_changes("coeffs", COEFFS, "forceCoeffs", WANT_C, [("no patches", PATCHES, "")]),
    one("empty patch list", obj(with_patches("()"))),
    one("unknown patch", obj(with_patches("(nothing)"))),
    one("one unknown patch of two", obj(with_patches("(fixedWalls nothing)"))),
    *_changes(
        "forces",
        FORCES,
        "forces",
        WANT_F,
        [
            ("no rho", "rho rhoInf; ", ""),
            ("rho of a field", "rho rhoInf;", "rho rho;"),
            *_bad_number("rhoInf", "2"),
        ],
    ),
    *_changes(
        "coeffs",
        COEFFS,
        "forceCoeffs",
        WANT_C,
        [
            ("no rho", "rho rhoInf; ", ""),
            *_bad_number("rhoInf", "2"),
            *_bad_number("magUInf", "1"),
            *_bad_number("lRef", "1"),
            *_bad_number("Aref", "0.1"),
            ("no liftDir", f"liftDir {vec(LIFT)};", ""),
            ("no dragDir", f"dragDir {vec(DRAG)};", ""),
            ("zero liftDir", f"liftDir {vec(LIFT)};", "liftDir (0 0 0);"),
            ("zero dragDir", f"dragDir {vec(DRAG)};", "dragDir (0 0 0);"),
            ("parallel lift and drag", f"liftDir {vec(LIFT)};", "liftDir (1.2 1.6 0);"),
            ("antiparallel lift and drag", f"liftDir {vec(LIFT)};", "liftDir (-0.6 -0.8 0);"),
        ],
    ),
    one("forces nothing to place the axes", obj(BASE)),
    one("coeffs lift and drag only", coeffs(f"{BASE} {REF} {LIFT_DRAG}"), WANT_C),
    one("forces origin without axes", e_pair(), WANT_F_ROT),
    one("forces origin with one axis", e_pair(E1), WANT_F_ROT),
    one("forces origin with half of two pairs", e_pair(E2, AXIS), WANT_F_ROT),
    one("coeffs origin lift and drag only", e_pair_c(LIFT_DRAG), WANT_C),
    one("forces axes without origin", obj(f"{BASE} {E1} {E2}"), WANT_F_ROT),
    one("forces rotation without origin", obj(f"{BASE} {ROTATION}"), WANT_F_ROT),
    one("coeffs axes without origin", coeffs(f"{BASE} {REF} {E1} {E3}"), WANT_C),
    *[
        one(f"forces {what}", e_pair(*axes), WANT_F_ROT)
        for what, axes in [
            ("zero e1", ("e1 (0 0 0);", E2)),
            ("zero e2", (E1, "e2 (0 0 0);")),
            ("zero e3", ("e3 (0 0 0);", E1)),
            ("zero axis", ("axis (0 0 0);", DIRECTION)),
            ("zero direction", (AXIS, "direction (0 0 0);")),
            ("parallel e1 e2", (E1, f"e2 {vec(DRAG)};")),
            ("parallel e2 e3", (E2, f"e3 {vec(SIDE)};")),
            ("parallel e3 e1", (E3, f"e1 {vec(LIFT)};")),
            ("parallel axis direction", (AXIS, f"direction {vec(LIFT)};")),
        ]
    ],
    one("coeffs parallel e1 e3", e_pair_c(E1, f"e3 {vec(DRAG)};"), WANT_C),
    one("forces no libs", obj(FORCES, libs="")),
    one("coeffs no libs", coeffs(libs=""), WANT_C),
    one("forces libs of another library", obj(FORCES, libs="libs (sampling);")),
    Row("no libs beside solverInfo", functions(SOLVER_INFO, obj(FORCES, libs=""))),
    Row("no libs beside sets", functions(SAMPLE_SETS, obj(FORCES, libs=""))),
    Row(
        "no libs beside fieldFunctionObjects",
        functions(
            swapped(
                SOLVER_INFO, "utilityFunctionObjects", "fieldFunctionObjects solverFunctionObjects"
            ),
            obj(FORCES, libs=""),
        ),
    ),
    Row(
        "libs only in a later entry",
        functions(obj(FORCES, libs=""), obj(FORCES, name="later")),
        {"a": Want(), "later": Want()},
    ),
    Row(
        "libs only in a disabled earlier entry",
        functions(obj(f"{FORCES} enabled false;", name="off"), obj(FORCES, libs="")),
    ),
    one(
        "functionObjectLibs at the top level",
        obj(FORCES, libs=""),
        top="functionObjectLibs (forces);",
    ),
    Row(
        "functionObjectLibs in functions",
        functions("functionObjectLibs (forces);", obj(FORCES, libs="")),
    ),
    # several defects in several entries: the unit tests check that all are named
    Row(
        "two defective entries",
        functions(
            obj(without(FORCES, "rho rhoInf; "), name="a"),
            coeffs(without(COEFFS, REF), name="b"),
        ),
        {"a": Want(), "b": Want(kind="forceCoeffs")},
    ),
]


@pytest.fixture(scope="module")
def mesh(tmp_path_factory) -> Path:
    """The ``constant/polyMesh`` of the tiny case, made once."""
    root = tmp_path_factory.mktemp("mesh")
    for name, text in complete_case("icoFoam").items():
        _write(root / name, text)
    _write(root / "system" / "blockMeshDict", BLOCK_MESH)
    done = subprocess.run(["blockMesh", "-case", str(root)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-800:]
    return root / "constant" / "polyMesh"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def run_row(root: Path, mesh: Path, solver: str, row: Row) -> str:
    """Write the case of ``row`` in ``root``, run ``solver`` and return its output."""
    files = complete_case(solver)
    files["system/controlDict"] += f"{row.top}\n{row.block}"
    files.update(row.files)
    for name, text in files.items():
        _write(root / name, text)
    shutil.copytree(mesh, root / "constant" / "polyMesh")
    if row.strip_groups:
        boundary = root / "constant" / "polyMesh" / "boundary"
        text, count = re.subn(r"\n\s*inGroups[^;]*;", "", boundary.read_text(encoding="utf-8"))
        assert count, "the mesh had no inGroups entry to remove"
        boundary.write_text(text, encoding="utf-8")
    done = subprocess.run([solver, "-case", str(root)], capture_output=True, text=True, timeout=300)
    return f"{done.stdout}{done.stderr}\n[exit status {done.returncode}]"


def _table(case: Path, name: str, file: str) -> tuple[list[str], np.ndarray]:
    """The comment lines and the rows of ``postProcessing/<name>/*/<file>``; empty if none."""
    paths = sorted((case / "postProcessing" / name).glob(f"*/{file}"))
    if not paths:
        return [], np.empty((0, 0))
    lines = paths[0].read_text(encoding="utf-8").splitlines()
    header = [line for line in lines if line.startswith("#")]
    rows = [line.split() for line in lines if line and not line.startswith("#")]
    return header, np.array(rows, dtype=float) if rows else np.empty((0, 0))


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    return v / np.linalg.norm(v)


@pytest.fixture(scope="module")
def reference(tmp_path_factory, mesh):
    """``(solver, patches) -> the force in global axes`` after the last step, one run each."""
    found: dict[tuple[str, str], np.ndarray] = {}

    def force(solver: str, patches: str) -> np.ndarray:
        if (solver, patches) not in found:
            root = tmp_path_factory.mktemp("reference")
            row = one("reference", obj(swapped(FORCES, PATCHES, f"patches ({patches});")))
            log = run_row(root, mesh, solver, row)
            _header, rows = _table(root, "a", "force.dat")
            assert rows.size, log[-1500:]
            found[solver, patches] = rows[-1, 1:4]
            assert np.abs(found[solver, patches][:2]).min() > 1e-9, "the reference proves nothing"
        return found[solver, patches]

    return force


def shortfalls(case: Path, log: str, solver: str, row: Row, reference) -> list[str]:
    """Why the run did not do what the dictionary of ``row`` asks for (empty: it did)."""
    found = []
    if "Cannot find any patch or group names matching" in log:
        found.append("a patch name matched nothing")
    for name, want in row.want.items():
        file = "coefficient.dat" if want.kind == "forceCoeffs" else "force.dat"
        header, rows = _table(case, name, file)
        if not rows.size:
            found.append(f"{name}: no {file}")
            continue
        if not np.abs(rows[:, 1:]).max() > 1e-12:
            found.append(f"{name}: {file} is all zeros")
            continue
        if rows.shape[0] < 3:
            found.append(f"{name}: {file} stops after {rows.shape[0]} rows")
        if want.kind == "forceCoeffs":
            # v2512 makes the side and pitch axes itself, as lift x drag
            side = np.cross(want.lift, want.drag)
            axes = {"dragDir": want.drag, "liftDir": want.lift, "sideDir": side}
            for key, wanted in {**axes, "pitchAxis": side}.items():
                match = re.search(rf"#\s*{key}\s*:\s*\(([^)]*)\)", "\n".join(header))
                assert match, f"no {key} in the header of coefficient.dat: {header}"
                written = _unit(match.group(1).split())
                if not np.allclose(written, _unit(wanted), atol=1e-5):
                    found.append(f"{name}: {key} is {written}, not {_unit(wanted)}")
        else:
            force = reference(solver, want.patches)
            expected = np.array([np.dot(_unit(axis), force) for axis in want.frame])
            if not np.allclose(rows[-1, 1:4], expected, rtol=1e-4, atol=1e-7):
                found.append(f"{name}: the force is {rows[-1, 1:4]}, not {expected}")
    return found


def reported(case: Path, solver: str) -> list[str]:
    errors = check_case_consistency(case, solver).errors
    assert all("function object `" in line for line in errors), errors  # the rest is complete
    return errors


def rows(table, defect: bool):
    for row in table:
        for solver in SOLVERS:
            kind = "defect" if defect else "valid"
            yield pytest.param(solver, row, defect, id=f"{kind}-{solver}-{row.label}")


@pytest.mark.parametrize(("solver", "row", "defect"), [*rows(VALID, False), *rows(DEFECTS, True)])
def test_v2512_agrees_with_the_force_check(tmp_path, mesh, reference, solver, row, defect):
    log = run_row(tmp_path, mesh, solver, row)
    short = shortfalls(tmp_path, log, solver, row, reference)
    if defect:
        assert short, f"v2512 did what was asked: not a defect, drop the rule\n{log[-1500:]}"
        assert reported(tmp_path, solver), f"v2512 falls short but the check is silent: {short}"
    else:
        assert not short, f"v2512 does not accept this form: {short}\n{log[-2000:]}"
        assert not reported(tmp_path, solver)


def test_v2512_turns_the_drag_direction_when_the_two_are_not_perpendicular(tmp_path, mesh):
    """What the knowledge note says about directions at another angle than 90 degrees: the lift
    direction is kept and the drag direction is turned, without a warning. The check does not
    judge perpendicularity."""
    row = one(
        "not perpendicular", coeffs(swapped(COEFFS, LIFT_DRAG, "liftDir (1 1 0); dragDir (1 0 0);"))
    )
    log = run_row(tmp_path, mesh, "icoFoam", row)
    header, rows_ = _table(tmp_path, "a", "coefficient.dat")
    assert rows_.size, log[-1500:]
    written = {}
    for key in ("liftDir", "dragDir"):
        match = re.search(rf"#\s*{key}\s*:\s*\(([^)]*)\)", "\n".join(header))
        written[key] = _unit(match.group(1).split())
    np.testing.assert_allclose(written["liftDir"], _unit((1, 1, 0)), atol=1e-5)
    np.testing.assert_allclose(written["dragDir"], _unit((1, -1, 0)), atol=1e-5)
    assert "FOAM Warning" not in log
    assert not reported(tmp_path, "icoFoam")
