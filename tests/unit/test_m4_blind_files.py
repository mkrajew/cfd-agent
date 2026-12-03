"""The files copied into the M4 blind folder: README, attempt-log template and settings (B4, B6)."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

M4_DIR = Path(__file__).resolve().parents[2] / "scripts" / "m4"
BLIND = M4_DIR / "blind"
README = (BLIND / "README.md").read_text(encoding="utf-8")
TEMPLATE = (BLIND / "ATTEMPTS.template.md").read_text(encoding="utf-8")
SETTINGS_TEXT = (BLIND / "settings.json").read_text(encoding="utf-8")
SETTINGS = json.loads(SETTINGS_TEXT)


def forbidden_strings() -> tuple[str, ...]:
    spec = importlib.util.spec_from_file_location("forbidden", M4_DIR / "forbidden_strings.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module.FORBIDDEN_STRINGS


@pytest.mark.parametrize("name", ["README.md", "ATTEMPTS.template.md", "settings.json"])
def test_blind_files_hold_no_forbidden_string(name):
    text = (BLIND / name).read_text(encoding="utf-8")
    assert not [s for s in forbidden_strings() if s in text]


@pytest.mark.parametrize("name", ["README.md", "ATTEMPTS.template.md", "settings.json"])
def test_blind_files_name_no_profile_path_or_reference_word(name):
    text = (BLIND / name).read_text(encoding="utf-8")
    assert not re.search(r"[A-Za-z]:\\|/Users/|/home/", text)
    assert "benchmark" not in text.lower()
    assert "reference value" not in text.lower()


def test_readme_documents_every_helper_command():
    for command in ("local", "submit", "status", "fetch", "post", "archive", "tutorials"):
        assert f"`{command} " in README or f"`{command}`" in README, command
    assert "--until mesh" in README and "--until trial" in README


def test_readme_states_the_rules_of_the_protocol():
    for phrase in (
        "three computations per task",
        "counts once it has started on the VM",
        "Decide yourself, following the README.",
        "Comparison with external values (not used for decisions)",
        "estimates.md",
        "No other flow computation on the laptop",
        "60 minutes",
        "icoFoam",
        "non-orthogonality at most 70",
    ):
        assert phrase in README, phrase
    for redo_class in ("failure", "convergence", "conservation", "resolution", "set-up error"):
        assert f"**{redo_class}:**" in README
    assert "**implausibility:**" in README


def test_readme_gives_the_measured_throughput():
    assert "__THROUGHPUT__" not in README
    assert re.search(r"cells × steps per second", README)


def test_attempts_template_has_the_recording_columns():
    header = next(line for line in TEMPLATE.splitlines() if line.startswith("| Task"))
    for column in (
        "Attempt",
        "Submitted (UTC)",
        "Finished (UTC)",
        "Ranks",
        "Cells",
        "Solver",
        "End time or iterations",
        "Convergence gate",
        "Wall time",
        "Outcome",
        "Physical checks",
        "Reason for the next attempt",
        "Post-processing fixes",
        "Declared",
    ):
        assert column in header, column


def test_settings_deny_the_backstop_list():
    deny = set(SETTINGS["permissions"]["deny"])
    for rule in ("WebFetch", "WebSearch", "mcp__*", "ListAgents", "SendMessage"):
        assert rule in deny
    for prefix in ("az", "gh", "git", "ssh", "scp", "docker", "curl", "wget", "pip"):
        assert f"Bash({prefix} *)" in deny and f"PowerShell({prefix} *)" in deny
    for prefix in ("Invoke-WebRequest", "Invoke-RestMethod", "iwr", "irm"):
        assert f"PowerShell({prefix} *)" in deny
    for place in ("~/projects/cfd/**", "~/.claude/**", "~/AppData/Local/Claude-Data/**"):
        assert f"Read({place})" in deny and f"Edit({place})" in deny
    for own in ("/tools/**", "/README.md", "/.claude/**", "~/m4-runner/**"):
        assert f"Edit({own})" in deny


def test_settings_allow_only_the_helper_the_folder_and_the_runner():
    allow = SETTINGS["permissions"]["allow"]
    assert set(allow) == {
        "Bash(python tools/m4.py *)",
        "PowerShell(python tools/m4.py *)",
        "Read(/**)",
        "Edit(/work/**)",
        "Edit(/ATTEMPTS.md)",
        "Read(~/m4-runner/**)",
    }
