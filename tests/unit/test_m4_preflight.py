"""scripts/m4/preflight.py: the B6 pre-flight check of the M4 blind folder and laptop runner.

Everything is built in ``tmp_path``: a complete blind folder, a runner export, a fake repository
working tree with task sources, and the git objects behind a fake ``git_show``/``git_ls``. The
``docker``/``az`` calls go to a fake runner, so no git, Docker or Azure is needed.
"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path, PureWindowsPath

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "m4" / "preflight.py"


def load():
    spec = importlib.util.spec_from_file_location("m4_preflight", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["m4_preflight"] = module
    spec.loader.exec_module(module)
    return module


pf = load()

COMMIT = "abc1234"
NOTES_REF = "v0.3.0"
NOTES_DIR = "src/cfdagent/knowledge/notes"
DEV_IDS = ("cavity-re100", "cavity-re1000", "pipe-re500", "cylinder-re20", "cylinder-re100")
GEN_IDS = ("step-re100", "flat-plate-re1e5")
NOTES = {"README.md": b"index\n", "a-note.md": b"note a\n", "b-note.md": b"note b\n"}
RUNNER_FILES = {
    "scripts/calibration_steps.py": b"print('steps')\n",
    "src/cfdagent/__init__.py": b"",
    "src/cfdagent/tools/__init__.py": b'"""tools"""\n',
}
ENV = (
    "# laptop configuration\n"
    "M4_STORAGE_ACCOUNT=account\n"
    "M4_RESOURCE_GROUP=group\n"
    "\n"
    "M4_VM=machine\n"
    "M4_LOCAL_IMAGE=m4-image:frozen\n"
    "M4_RUNNER_DIR=__RUNNER__\n"
)


class World:
    """A valid blind folder, runner, repository and home, plus the fakes that read them."""

    def __init__(self, root: Path):
        self.root = root
        self.repo = root / "repo"
        self.blind = root / "outer" / "m4-blind"
        self.runner = root / "m4-runner" / COMMIT
        self.home = root / "home"
        self.objects: dict[tuple[str, str], bytes] = {}
        self.calls: list[list[str]] = []
        self.returncodes: dict[str, int] = {}

        for task_id in DEV_IDS:
            self._write(self.repo / "benchmarks" / task_id / "task.md", f"{task_id} text\n")
        for task_id in GEN_IDS:
            path = self.repo / "benchmarks" / "generality" / task_id / "task.md"
            self._write(path, f"{task_id} text\n")
        for name, data in NOTES.items():
            self.objects[(NOTES_REF, f"{NOTES_DIR}/{name}")] = data
        self.objects[(COMMIT, "scripts/m4/m4.py")] = b"# helper\n"
        self.objects[(COMMIT, "scripts/m4/blind/README.md")] = b"# Blind README\n"
        self.objects[(COMMIT, "scripts/m4/blind/settings.json")] = b'{"permissions": {}}\n'
        listing = "# header\n\n" + "".join(f"{p}\n" for p in sorted(RUNNER_FILES))
        self.objects[(COMMIT, "scripts/m4/runner_files.txt")] = listing.encode()
        for path, data in RUNNER_FILES.items():
            self.objects[(COMMIT, path)] = data
            self._write(self.runner / path, data)

        self._write(self.blind / "README.md", self.objects[(COMMIT, "scripts/m4/blind/README.md")])
        self._write(self.blind / "ATTEMPTS.md", "| task | attempt |\n")
        settings = self.objects[(COMMIT, "scripts/m4/blind/settings.json")]
        self._write(self.blind / ".claude" / "settings.json", settings)
        for task_id in DEV_IDS + GEN_IDS:
            self._write(self.blind / "tasks" / task_id / "task.md", f"{task_id} text\n")
        for name, data in NOTES.items():
            if name != "README.md":
                self._write(self.blind / "notes" / name, data)
        self._write(self.blind / "tools" / "m4.py", self.objects[(COMMIT, "scripts/m4/m4.py")])
        self._write(self.blind / "tools" / "m4.env", ENV.replace("__RUNNER__", str(self.runner)))
        (self.blind / "work").mkdir()
        self.home.mkdir()

    @staticmethod
    def _write(path: Path, data: str | bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            data = data.encode()
        path.write_bytes(data)

    def git_show(self, repo, ref, path):
        assert Path(repo) == self.repo
        try:
            return self.objects[(ref, path)]
        except KeyError:
            raise LookupError(f"{ref}:{path}") from None

    def git_ls(self, repo, ref, directory):
        assert Path(repo) == self.repo
        prefix = directory.rstrip("/") + "/"
        return sorted(p for (r, p) in self.objects if r == ref and p.startswith(prefix))

    def run(self, args):
        self.calls.append(list(args))
        # PureWindowsPath splits both separators, so a full az.cmd path also yields "az".
        code = self.returncodes.get(PureWindowsPath(args[0]).stem, 0)
        return subprocess.CompletedProcess(args, code, "", "")

    def main(self, *extra: str) -> int:
        argv = ["--blind", str(self.blind), "--runner", str(self.runner), "--repo", str(self.repo)]
        argv += ["--home", str(self.home), *extra]
        return pf.main(argv, git_show=self.git_show, git_ls=self.git_ls, run=self.run)


@pytest.fixture
def world(tmp_path, monkeypatch):
    # The search for a parent CLAUDE.md stops at tmp_path, so the machine running the tests
    # (whose own directories may hold one) does not decide the result.
    real = pf.context_dirs
    monkeypatch.setattr(
        pf, "context_dirs", lambda folder: [d for d in real(folder) if d.is_relative_to(tmp_path)]
    )
    return World(tmp_path)


def outcome(world, capsys, *extra):
    code = world.main(*extra)
    out = capsys.readouterr().out
    return code, out


def fail_lines(out: str) -> list[str]:
    return [line for line in out.splitlines() if line.startswith("FAIL")]


def test_preflight_passes_on_the_allow_list(world, capsys):
    code, out = outcome(world, capsys)
    assert code == 0, out
    assert out.rstrip().splitlines()[-1] == "PREFLIGHT PASS"
    assert not fail_lines(out)
    for check in pf.CHECKS:
        assert f"PASS {check}" in out
    assert ["docker", "image", "inspect", "m4-image:frozen"] in world.calls
    assert any(call[1:] == ["account", "show", "-o", "none"] for call in world.calls)


def test_the_runner_commit_defaults_to_the_runner_directory_name(world, capsys):
    code, out = outcome(world, capsys, "--runner-commit", "other")
    assert code == 1
    assert "FAIL hashes" in out


def test_work_may_hold_task_directories(world, capsys):
    (world.blind / "work" / "cavity-re100" / "attempt-1").mkdir(parents=True)
    (world.blind / "work" / "cavity-re100" / "attempt-1" / "case.txt").write_text("benchmarks/\n")
    (world.blind / "work" / "pipe-re500").mkdir()
    code, out = outcome(world, capsys)
    assert code == 0, out
    assert "INFO work task directories: cavity-re100, pipe-re500" in out


@pytest.mark.parametrize(
    "extra",
    [
        "stray.txt",
        "CLAUDE.md",
        ".git/HEAD",
        "tools/__pycache__/m4.cpython-312.pyc",
        "notes/extra-note.md",
        "tasks/unknown-task/task.md",
        "work/loose-file.txt",
        "work/unknown-task/attempt-1/x.txt",
    ],
)
def test_preflight_fails_on_an_extra_file(world, capsys, extra):
    World._write(world.blind / extra, "x\n")
    code, out = outcome(world, capsys)
    assert code == 1
    assert out.rstrip().splitlines()[-1] == "PREFLIGHT FAIL"
    assert any(line.startswith("FAIL folder contents") for line in fail_lines(out)), out


def test_preflight_fails_on_a_missing_file(world, capsys):
    (world.blind / "notes" / "b-note.md").unlink()
    code, out = outcome(world, capsys)
    assert code == 1
    assert any("FAIL folder contents" in line and "b-note.md" in line for line in fail_lines(out))


@pytest.mark.parametrize(
    "target",
    [
        "blind:tasks/cavity-re100/task.md",
        "blind:tasks/flat-plate-re1e5/task.md",
        "blind:notes/a-note.md",
        "blind:tools/m4.py",
        "blind:README.md",
        "blind:.claude/settings.json",
        "runner:src/cfdagent/tools/__init__.py",
    ],
)
def test_preflight_fails_on_a_hash_mismatch(world, capsys, target):
    where, rel = target.split(":")
    base = world.blind if where == "blind" else world.runner
    with (base / rel).open("ab") as handle:
        handle.write(b"changed\n")
    code, out = outcome(world, capsys)
    assert code == 1
    assert any(line.startswith("FAIL hashes") and rel in line for line in fail_lines(out)), out


@pytest.mark.parametrize("rel", ["ATTEMPTS.md", "tools/m4.env"])
def test_preflight_fails_on_a_forbidden_string(world, capsys, rel):
    with (world.blind / rel).open("a", encoding="utf-8") as handle:
        handle.write("# see the handwritten solution\n")
    code, out = outcome(world, capsys)
    assert code == 1
    lines = [line for line in fail_lines(out) if line.startswith("FAIL forbidden strings")]
    assert any(rel in line and "handwritten" in line for line in lines), out


def test_preflight_fails_on_a_forbidden_string_in_the_runner(world, capsys):
    data = b"IMAGE = 'ghcr.io/x'\n"
    world.objects[(COMMIT, "scripts/calibration_steps.py")] = data
    (world.runner / "scripts" / "calibration_steps.py").write_bytes(data)
    code, out = outcome(world, capsys)
    assert code == 1
    lines = fail_lines(out)
    assert not any(line.startswith("FAIL hashes") for line in lines)
    assert any(
        line.startswith("FAIL forbidden strings")
        and "calibration_steps.py" in line
        and "ghcr.io" in line
        for line in lines
    ), out


def test_the_string_scan_skips_tasks(world, capsys):
    data = b"see benchmarks/ for the inputs\n"
    (world.repo / "benchmarks" / "cavity-re100" / "task.md").write_bytes(data)
    (world.blind / "tasks" / "cavity-re100" / "task.md").write_bytes(data)
    code, out = outcome(world, capsys)
    assert code == 0, out


@pytest.mark.parametrize(
    "extra", ["scripts/run_calibration.py", "src/cfdagent/__pycache__/x.cpython-312.pyc"]
)
def test_preflight_fails_on_an_extra_runner_file(world, capsys, extra):
    World._write(world.runner / extra, "x\n")
    code, out = outcome(world, capsys)
    assert code == 1
    assert any(line.startswith("FAIL hashes") and extra in line for line in fail_lines(out)), out


def test_preflight_fails_on_a_missing_runner_file(world, capsys):
    (world.runner / "src" / "cfdagent" / "__init__.py").unlink()
    code, out = outcome(world, capsys)
    assert code == 1
    assert any("src/cfdagent/__init__.py" in line for line in fail_lines(out)), out


def test_preflight_fails_on_a_settings_local_file(world, capsys):
    World._write(world.blind / ".claude" / "settings.local.json", "{}\n")
    code, out = outcome(world, capsys)
    assert code == 1
    assert any("settings.local.json" in line for line in fail_lines(out)), out


@pytest.mark.parametrize("where", ["outer", "root"])
def test_preflight_fails_on_a_parent_claude_md(world, capsys, where):
    parent = world.blind.parent if where == "outer" else world.root
    (parent / "CLAUDE.md").write_text("# instructions\n")
    code, out = outcome(world, capsys)
    assert code == 1
    assert any(
        line.startswith("FAIL loaded context") and "CLAUDE.md" in line for line in fail_lines(out)
    ), out


def test_preflight_fails_on_a_user_claude_md(world, capsys):
    World._write(world.home / ".claude" / "CLAUDE.md", "# user instructions\n")
    code, out = outcome(world, capsys)
    assert code == 1
    assert any(line.startswith("FAIL loaded context") for line in fail_lines(out)), out


@pytest.mark.parametrize(
    "line", ["M4_TASKS=cavity-re100\n", "SOMETHING=1\n", "not a key value line\n"]
)
def test_preflight_fails_on_an_m4_env_with_an_extra_key(world, capsys, line):
    with (world.blind / "tools" / "m4.env").open("a", encoding="utf-8") as handle:
        handle.write(line)
    code, out = outcome(world, capsys)
    assert code == 1
    assert any("m4.env" in fail for fail in fail_lines(out)), out


def test_preflight_fails_on_an_m4_env_with_a_missing_key(world, capsys):
    text = ENV.replace("M4_VM=machine\n", "")
    (world.blind / "tools" / "m4.env").write_text(text)
    code, out = outcome(world, capsys)
    assert code == 1
    assert any("m4.env" in fail and "M4_VM" in fail for fail in fail_lines(out)), out


@pytest.mark.parametrize("value", ["elsewhere", "relative/runner", "OTHER_ABSOLUTE"])
def test_preflight_fails_when_m4_runner_dir_is_not_the_scanned_runner(world, capsys, value):
    other = world.root / "other-runner"
    other.mkdir()
    replacement = str(other) if value == "OTHER_ABSOLUTE" else value
    text = ENV.replace("__RUNNER__", replacement)
    (world.blind / "tools" / "m4.env").write_text(text)
    code, out = outcome(world, capsys)
    assert code == 1
    assert any("M4_RUNNER_DIR" in fail for fail in fail_lines(out)), out


def test_preflight_fails_when_the_image_is_missing(world, capsys):
    world.returncodes["docker"] = 1
    code, out = outcome(world, capsys)
    assert code == 1
    assert any(
        line.startswith("FAIL ready to run") and "m4-image:frozen" in line
        for line in fail_lines(out)
    ), out


def test_preflight_fails_when_az_is_not_signed_in(world, capsys):
    world.returncodes["az"] = 1
    code, out = outcome(world, capsys)
    assert code == 1
    assert any(line.startswith("FAIL ready to run") for line in fail_lines(out)), out


def test_the_memory_slug_replaces_every_non_alphanumeric_character():
    assert pf.project_slug("C:\\Users\\X\\m4-blind") == "C--Users-X-m4-blind"
    assert pf.project_slug("C:\\Users\\X\\projects\\cfd") == "C--Users-X-projects-cfd"


def memory_dir(world) -> Path:
    return world.home / ".claude" / "projects" / pf.project_slug(str(world.blind.resolve()))


def test_preflight_lists_auto_memory_as_carry_over(world, capsys):
    memory = memory_dir(world)
    World._write(memory / "session-1.jsonl", "{}\n")
    World._write(memory / "session-1" / "subagents" / "agent-a.jsonl", "{}\n")
    World._write(memory / "memory" / "MEMORY.md", "- note\n")
    code, out = outcome(world, capsys)
    assert code == 0, out
    info = [line for line in out.splitlines() if line.startswith("INFO")]
    assert any("session-1.jsonl" in line for line in info), out
    assert any("memory/MEMORY.md" in line for line in info), out


def test_preflight_fails_on_other_files_in_auto_memory(world, capsys):
    World._write(memory_dir(world) / "notes.txt", "x\n")
    code, out = outcome(world, capsys)
    assert code == 1
    assert any(
        line.startswith("FAIL loaded context") and "notes.txt" in line for line in fail_lines(out)
    ), out


def test_preflight_lists_user_level_items_to_confirm(world, capsys):
    World._write(world.home / ".claude" / "agents" / "helper.md", "x\n")
    World._write(world.home / ".claude" / "settings.json", json.dumps({"hooks": {}}))
    code, out = outcome(world, capsys)
    assert code == 0, out
    confirm = [line for line in out.splitlines() if line.startswith("CONFIRM")]
    assert any("agents" in line and "helper.md" in line for line in confirm), out
    assert any("hooks" in line for line in confirm), out


def test_usage_errors_exit_with_2(world, capsys):
    with pytest.raises(SystemExit) as raised:
        pf.main(["--runner", str(world.runner)])
    assert raised.value.code == 2
    missing = ["--blind", str(world.root / "nowhere"), "--runner", str(world.runner)]
    with pytest.raises(SystemExit) as raised:
        pf.main([*missing, "--repo", str(world.repo)])
    assert raised.value.code == 2
