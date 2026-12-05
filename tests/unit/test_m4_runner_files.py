"""scripts/m4/runner_files.txt: the laptop runner export of the M4 blind arm (plan B1, B6).

The list holds only what the compute, mesh-only and trial paths of ``calibration_steps.py``
import. These tests check that every listed file exists, that the scoring code and the excluded
packages stay out, that no listed file holds a forbidden string, and that the list is closed under
its own ``cfdagent`` imports (module-level and function-level).
"""

import ast
import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
LIST_FILE = REPO / "scripts" / "m4" / "runner_files.txt"
SRC = REPO / "src"

EXCLUDED_PREFIXES = (
    "src/cfdagent/bench/",
    "src/cfdagent/cli.py",
    "src/cfdagent/agents/",
    "src/cfdagent/prompts/",
    "src/cfdagent/knowledge/",
    "src/cfdagent/orchestrator.py",
    "src/cfdagent/storage/",
    "src/cfdagent/llm/",
    "benchmarks/",
)


def _forbidden_strings() -> tuple[str, ...]:
    path = REPO / "scripts" / "m4" / "forbidden_strings.py"
    spec = importlib.util.spec_from_file_location("m4_forbidden_strings", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["m4_forbidden_strings"] = module
    spec.loader.exec_module(module)
    return module.FORBIDDEN_STRINGS


def listed() -> list[str]:
    lines = LIST_FILE.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def test_the_list_is_not_empty_and_has_no_duplicates():
    paths = listed()
    assert paths
    assert len(paths) == len(set(paths))


def test_every_listed_path_exists_and_is_a_posix_relative_path():
    for path in listed():
        assert "\\" not in path and not path.startswith("/"), path
        assert (REPO / path).is_file(), path


def test_the_compute_steps_are_listed_and_the_scoring_script_is_not():
    paths = listed()
    assert "scripts/calibration_steps.py" in paths
    assert "scripts/run_calibration.py" not in paths


def test_nothing_from_the_excluded_packages_is_listed():
    for path in listed():
        assert not path.startswith(EXCLUDED_PREFIXES), path


@pytest.mark.parametrize("path", listed() if LIST_FILE.exists() else [])
def test_no_listed_file_holds_a_forbidden_string(path):
    text = (REPO / path).read_bytes().decode("utf-8", errors="replace")
    for forbidden in _forbidden_strings():
        assert forbidden not in text, f"{path} contains {forbidden!r}"


def _module_file(name: str) -> Path | None:
    base = SRC.joinpath(*name.split("."))
    if (base / "__init__.py").is_file():
        return base / "__init__.py"
    if base.with_suffix(".py").is_file():
        return base.with_suffix(".py")
    return None


def _package_parts(path: Path) -> list[str]:
    """The package a source file under ``src/`` belongs to, as dotted parts."""
    # For a module the last part is its own name, for a package it is ``__init__``: drop either.
    return list(path.relative_to(SRC).with_suffix("").parts)[:-1]


def _imported_cfdagent_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                package = _package_parts(path)
                base = package[: len(package) - (node.level - 1)]
                module = ".".join(base + ([node.module] if node.module else []))
            else:
                module = node.module or ""
            names.add(module)
            # ``from pkg import name`` may import a submodule ``pkg.name``.
            names.update(f"{module}.{alias.name}" for alias in node.names)
    return {name for name in names if name.split(".")[0] == "cfdagent"}


def test_the_list_is_closed_under_its_cfdagent_imports():
    paths = set(listed())
    missing: set[str] = set()
    for path in paths:
        if not path.endswith(".py"):
            continue
        for module in _imported_cfdagent_modules(REPO / path):
            parts = module.split(".")
            # Every package on the way is imported too (its __init__.py runs).
            for i in range(1, len(parts) + 1):
                file = _module_file(".".join(parts[:i]))
                if file is None:
                    continue  # a name imported from a module, not a submodule
                rel = file.relative_to(REPO).as_posix()
                if rel not in paths:
                    missing.add(f"{rel} (imported by {path})")
    assert not missing, sorted(missing)
