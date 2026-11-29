"""``forces`` and ``forceCoeffs`` entries of ``system/controlDict``, judged before a run.

``force_problems`` is part of ``check_case_consistency``. OpenFOAM reports one defect of a force
function object at a time, and for some it only warns and writes nothing, zeros, or values for other
axes or patches than written. This check reports every problem of every entry together, with the
skeleton of a complete entry.

Each rule was confirmed on OpenFOAM ESI v2512 with ``icoFoam``, ``simpleFoam`` and ``pimpleFoam``;
``tests/integration/test_function_objects_openfoam.py`` repeats that run. How v2512 places the axes:

1. a ``coordinateSystem`` sub-dictionary wins over everything else;
2. otherwise, with ``CofR``: ``forceCoeffs`` takes its axes from ``liftDir`` and ``dragDir``,
   ``forces`` needs nothing more;
3. otherwise: ``origin`` plus ``rotation`` or the first complete pair of ``AXIS_PAIRS``;
   ``liftDir`` and ``dragDir`` are not read.

``pitchAxis`` is not read; ``coordinateRotation`` is the old name of ``rotation``. The forces
library, or one linked with it, is loaded by ``libs`` (or ``functionObjectLibs``) in the entry or
in an earlier enabled one, or by ``libs`` in ``functions`` or at the top level of the file; the
old keyword ``functionObjectLibs`` works only inside an entry.

The check is conservative: it accepts every form it does not understand. It is silent where an
``#include`` or another directive (``#includeFunc`` adds its own object and silences only the
library rule) or a ``$`` expansion may supply or change what it would judge, for a disabled entry
and for ``directForceDensity``. The values inside a ``coordinateSystem`` or ``rotation``
sub-dictionary and whether two directions are perpendicular are not judged.

Container-side module (``case_check`` calls it); host-side code does not import it.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterator
from pathlib import Path
from typing import Any

from cfdagent.tools import case_check as cc

# The solvers without a density field: the force needs ``rho rhoInf`` (``case_requirements.NEEDS``).
INCOMPRESSIBLE_SOLVERS = frozenset({"icoFoam", "simpleFoam", "pimpleFoam"})
FORCE_TYPES = ("forces", "forceCoeffs")
# The forces library and the libraries of the image that are linked with it, so load it too.
FORCE_LIBRARIES = frozenset(
    {"forces", "sixDoFRigidBodyMotion", "sixDoFRigidBodyState", "rigidBodyMeshMotion"}
)
ENTRY_LIBRARY_KEYS = ("libs", "functionObjectLibs")
AXIS_PAIRS = (("e1", "e2"), ("e2", "e3"), ("e3", "e1"), ("axis", "direction"))
ROTATION_KEYS = ("rotation", "coordinateRotation")  # the second is the old name
# Characters that may make an unquoted patch word a pattern: such a word is not judged.
_PATTERN_CHARS = frozenset("*?+[]{}|^\\.")
_PARALLEL = 1e-9  # the sine of the angle below which two directions count as parallel
_CONTROL = "system/controlDict"

FORCES_SKELETON = (
    "type forces; libs (forces); patches (<patch>); rho rhoInf; rhoInf <density>; "
    "CofR (<x> <y> <z>);"
)
FORCE_COEFFS_SKELETON = (
    "type forceCoeffs; libs (forces); patches (<patch>); rho rhoInf; rhoInf <density>; "
    "CofR (<x> <y> <z>); liftDir (<x> <y> <z>); dragDir (<x> <y> <z>); magUInf <speed>; "
    "lRef <length>; Aref <area>;"
)
SKELETONS = {"forces": FORCES_SKELETON, "forceCoeffs": FORCE_COEFFS_SKELETON}
POSITIVE_VALUES = {
    "forces": (("rhoInf", "the density"),),
    "forceCoeffs": (
        ("rhoInf", "the density"),
        ("magUInf", "the reference speed"),
        ("lRef", "the reference length"),
        ("Aref", "the reference area"),
    ),
}


def _walk(block: cc.Dictionary) -> Iterator[tuple[str, Any]]:
    """Every ``(key, value)`` of ``block`` and of its sub-dictionaries."""
    for key, value in block.items():
        yield key, value
        if isinstance(value, dict):
            yield from _walk(value)


def _holds_macro(block: cc.Dictionary) -> bool:
    """A directive or a ``$`` expansion as an entry or inside a value, at any depth."""
    for key, value in _walk(block):
        if key == cc.DIRECTIVES or "$" in key:
            return True
        if isinstance(value, list) and any("$" in t or t.startswith("#") for t in value):
            return True
    return False


def _may_supply_entries(block: cc.Dictionary) -> bool:
    """True when a directive (other than ``#includeFunc``, which only adds an object of its own)
    or a ``$`` entry of this level may add to or change what the level holds."""
    directives = block.get(cc.DIRECTIVES, [])
    return any(d != "#includeFunc" for d in directives) or any("$" in key for key in block)


def _library_may_be_hidden(control: cc.Dictionary) -> bool:
    """True when the list of loaded libraries cannot be read from the file."""
    for key, value in _walk(control):
        if key == cc.DIRECTIVES or "$" in key:
            return True
        if key in ENTRY_LIBRARY_KEYS and isinstance(value, list):
            if any("$" in token for token in value):
                return True
    return False


def _names_the_library(value: Any) -> bool:
    """True if a ``libs`` value names a library of ``FORCE_LIBRARIES``: quotes, a path, a ``lib``
    prefix and an extension do not matter."""
    if not isinstance(value, list):
        return False
    names = (cc._unquote(token).rsplit("/", 1)[-1] for token in value)
    return any(name.removeprefix("lib").split(".")[0] in FORCE_LIBRARIES for name in names)


def _switch(entry: cc.Dictionary, key: str) -> str:
    return (cc._word(entry.get(key)) or "").lower()


def _patch_problems(entry: cc.Dictionary, patch_names: Collection[str]) -> list[str]:
    if "patches" not in entry:
        return ["no `patches`: list the wall patches the force acts on"]
    tokens = entry["patches"]
    if not isinstance(tokens, list):
        return []
    if tokens and tokens[0].isdigit():
        tokens = tokens[1:]  # the optional length before a list
    if len(tokens) < 2 or tokens[0] != "(" or tokens[-1] != ")":
        return []
    names = tokens[1:-1]
    if "(" in names or ")" in names:
        return []
    if not names:
        return ["`patches` is empty, so the force would be zero"]
    if not patch_names:
        return []  # the mesh was not read: ``check_case_consistency`` says so itself
    unknown = [
        name
        for name in names
        if not name.startswith('"')  # a quoted name is a regular expression
        and not _PATTERN_CHARS.intersection(name)
        and name not in patch_names
    ]
    if not unknown:
        return []
    listed = ", ".join(f"`{name}`" for name in unknown)
    return [
        f"`patches` names {listed}, which is no patch and no patch group of "
        "constant/polyMesh/boundary (OpenFOAM only warns and leaves it out of the force)"
    ]


def _density_problems(entry: cc.Dictionary) -> list[str]:
    value = entry.get("rho")
    if value is not None and (not isinstance(value, list) or len(value) != 1):
        return []
    if value is not None and cc._word(value) == "rhoInf":
        return []
    return [
        "needs `rho rhoInf;`: an incompressible solver has no density field, so the density is "
        "the number `rhoInf`"
    ]


def _value_problems(entry: cc.Dictionary, kind: str) -> list[str]:
    problems = []
    for name, meaning in POSITIVE_VALUES[kind]:
        if name not in entry:
            problems.append(f"no `{name}` ({meaning})")
            continue
        value = entry[name]
        number = cc._number(value) if isinstance(value, list) and len(value) == 1 else None
        if number is not None and number <= 0:
            problems.append(f"`{name}` ({meaning}) must be above zero")
    return problems


def _vector(value: Any) -> tuple[float, ...] | None:
    """The three numbers of ``( x y z )``, or ``None`` for any other form."""
    if not isinstance(value, list) or len(value) != 5 or (value[0], value[4]) != ("(", ")"):
        return None
    try:
        return tuple(float(token) for token in value[1:4])
    except ValueError:
        return None


def _direction_problems(entry: cc.Dictionary, first: str, second: str) -> list[str]:
    """Two directions that must span a plane: present, neither of zero length, not parallel."""
    vectors = {name: _vector(entry.get(name)) for name in (first, second)}
    problems = [
        f"`{name}` has zero length"
        for name, vector in vectors.items()
        if vector is not None and math.hypot(*vector) == 0
    ]
    a, b = vectors[first], vectors[second]
    if problems or a is None or b is None:
        return problems
    cross = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    if math.hypot(*cross) <= _PARALLEL * math.hypot(*a) * math.hypot(*b):
        problems.append(
            f"`{first}` and `{second}` are parallel, so they define no axes (OpenFOAM would "
            "choose other ones)"
        )
    return problems


def _lift_drag_problems(entry: cc.Dictionary) -> list[str]:
    """What ``forceCoeffs`` with ``CofR`` needs of ``liftDir`` and ``dragDir``."""
    missing = [
        f"no `{name}`: with `CofR`, the axes come from `liftDir` and `dragDir`"
        for name in ("liftDir", "dragDir")
        if name not in entry
    ]
    return missing + _direction_problems(entry, "liftDir", "dragDir")


def _axis_problems(entry: cc.Dictionary, kind: str) -> list[str]:
    if "coordinateSystem" in entry:
        return []
    if "CofR" in entry:
        if kind != "forceCoeffs":
            return []
        return _lift_drag_problems(entry)
    pair = next((p for p in AXIS_PAIRS if p[0] in entry and p[1] in entry), None)
    rotation = any(key in entry for key in ROTATION_KEYS)
    if "origin" not in entry:
        given = " (`origin` is missing beside the axes)" if pair or rotation else ""
        unread = ""
        if kind == "forceCoeffs" and ("liftDir" in entry or "dragDir" in entry):
            unread = "; without `CofR`, `liftDir` and `dragDir` are not read"
        found = [f"no `CofR` (the centre of rotation){given}{unread}"]
        if kind == "forceCoeffs" and not (pair or rotation):
            found += _lift_drag_problems(entry)  # no axes at all: ``CofR`` will need these
        return found
    if rotation:
        return []  # ``rotation`` wins over an axis pair; what it holds is not judged
    if pair is None:
        pairs = ", ".join(f"({a}, {b})" for a, b in AXIS_PAIRS)
        return [
            f"`origin` without `CofR` needs `rotation` or one complete pair of axes {pairs}; "
            "`liftDir` and `dragDir` are not read in this form, so use `CofR` instead"
        ]
    return _direction_problems(entry, *pair)


def force_problems(
    case_dir: Path, solver: str, patch_names: Collection[str], skipped: list[str]
) -> list[str]:
    """Every problem of every ``forces`` and ``forceCoeffs`` entry of ``system/controlDict``.

    ``patch_names`` holds the patch names and group names of the mesh (with ``wall`` when a patch
    is of type wall); empty means the mesh is not known and patch names are not judged. Nothing is
    judged for a solver outside ``INCOMPRESSIBLE_SOLVERS``. A note about an unreadable file is
    added to ``skipped``.
    """
    path = Path(case_dir) / "system" / "controlDict"
    if solver not in INCOMPRESSIBLE_SOLVERS or not path.is_file():
        return []
    notes: list[str] = []
    control = cc._read(path, _CONTROL, notes)
    skipped.extend(note for note in notes if note not in skipped)
    functions = control.get("functions") if control is not None else None
    if not isinstance(functions, dict):
        return []
    if _may_supply_entries(control) or _may_supply_entries(functions):
        return []
    check_library = not _library_may_be_hidden(control)
    loaded = _names_the_library(control.get("libs")) or _names_the_library(functions.get("libs"))
    # the library of a later entry comes too late: the entries are created in their order
    problems: list[str] = []
    for name, entry in functions.items():
        if not isinstance(entry, dict):
            continue
        disabled = _switch(entry, "enabled") in cc._OFF
        if not disabled:
            loaded = loaded or any(_names_the_library(entry.get(k)) for k in ENTRY_LIBRARY_KEYS)
        kind = cc._word(entry.get("type"))
        if disabled or kind not in FORCE_TYPES or _holds_macro(entry):
            continue
        if _switch(entry, "directForceDensity") in cc._ON:
            continue
        found = _patch_problems(entry, patch_names)
        found += _density_problems(entry)
        found += _value_problems(entry, kind)
        found += _axis_problems(entry, kind)
        if check_library and not loaded:
            found.append(
                "nothing loads the forces library (the `libs` of another function object, such "
                "as `solverInfo`, does not), so OpenFOAM drops this object with a warning; add "
                "`libs (forces);` to this entry"
            )
        problems += [
            f"{_CONTROL}: function object `{name}` ({kind}): {what}; a complete entry has "
            f'"{SKELETONS[kind]}"'
            for what in found
        ]
    return problems
