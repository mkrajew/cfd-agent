"""Pre-flight check of the M4 blind folder and laptop runner (plan B6).

Usage::

    python scripts/m4/preflight.py --blind <folder> --runner <runner-dir> --repo <repo>
        [--runner-commit <commit>] [--notes-ref v0.3.0] [--home <dir>]

It runs before and after every blind session. Five checks, each printed as ``PASS <check>`` or as
one ``FAIL <check>: <detail>`` line per failure; ``INFO`` lines list what is present and allowed,
``CONFIRM`` lines list user-level items for the coordinating session to check by hand. The last
line is ``PREFLIGHT PASS`` (exit 0) or ``PREFLIGHT FAIL`` (exit 1); usage errors exit 2.

1. folder contents: the blind folder holds exactly the B2 allow-list; ``work/`` holds only
   directories named by a task id.
2. hashes: the task texts equal their sources in the repository working tree, the notes equal
   ``<notes-ref>``, the tool, README and settings equal ``<runner-commit>``; ``tools/m4.env`` holds
   exactly the configuration keys; the runner holds exactly the files of ``runner_files.txt`` at
   ``<runner-commit>``, byte for byte.
3. forbidden strings: no file outside ``tasks/`` and ``work/``, and no runner file, holds a string
   of ``forbidden_strings.py``.
4. loaded context: no ``CLAUDE.md`` in the folder or a parent, none at user level, and an
   auto-memory directory with only transcripts and memory files (listed as carry-over).
5. ready to run: the local image of ``tools/m4.env`` exists and ``az account show`` succeeds.

The task sources are read as bytes by this script; nobody opens them. ``git``, ``docker`` and
``az`` are reached through injectable callables, so the unit tests need none of them.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath


def _load_forbidden_strings() -> tuple[str, ...]:
    path = Path(__file__).resolve().with_name("forbidden_strings.py")
    spec = importlib.util.spec_from_file_location("m4_forbidden_strings", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return tuple(module.FORBIDDEN_STRINGS)


FORBIDDEN_STRINGS = _load_forbidden_strings()

DEVELOPMENT_TASKS = (
    "cavity-re100",
    "cavity-re1000",
    "pipe-re500",
    "cylinder-re20",
    "cylinder-re100",
)
GENERALITY_TASKS = ("step-re100", "flat-plate-re1e5")
TASK_IDS = DEVELOPMENT_TASKS + GENERALITY_TASKS

NOTES_DIR = "src/cfdagent/knowledge/notes"
TOOL_SOURCES = {
    "tools/m4.py": "scripts/m4/m4.py",
    "README.md": "scripts/m4/blind/README.md",
    ".claude/settings.json": "scripts/m4/blind/settings.json",
}
RUNNER_LIST = "scripts/m4/runner_files.txt"
ENV_FILE = "tools/m4.env"
ENV_KEYS = ("M4_STORAGE_ACCOUNT", "M4_RESOURCE_GROUP", "M4_VM", "M4_LOCAL_IMAGE", "M4_RUNNER_DIR")
# Files Claude Code loads as instructions from the working directory and each parent.
INSTRUCTION_FILES = ("CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md")
USER_ITEMS = ("agents", "skills", "commands", "plugins")
AZ_FALLBACK = r"C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd"

CHECKS = ("folder contents", "hashes", "forbidden strings", "loaded context", "ready to run")

GitShow = Callable[[Path, str, str], bytes]
GitLs = Callable[[Path, str, str], list[str]]
Runner = Callable[[Sequence[str]], subprocess.CompletedProcess]


def default_git_show(repo: Path, ref: str, path: str) -> bytes:
    """``git -C <repo> show <ref>:<path>``; raises ``LookupError`` if git cannot show it."""
    done = subprocess.run(
        ["git", "-C", str(repo), "show", f"{ref}:{path}"], capture_output=True, check=False
    )
    if done.returncode != 0:
        raise LookupError(done.stderr.decode("utf-8", errors="replace").strip())
    return done.stdout


def default_git_ls(repo: Path, ref: str, directory: str) -> list[str]:
    """Repository paths of the entries of ``directory`` at ``ref`` (``git ls-tree``)."""
    done = subprocess.run(
        ["git", "-C", str(repo), "ls-tree", "-z", "--name-only", ref, f"{directory}/"],
        capture_output=True,
        check=False,
    )
    if done.returncode != 0:
        raise LookupError(done.stderr.decode("utf-8", errors="replace").strip())
    return [name for name in done.stdout.decode("utf-8").split("\0") if name]


def default_run(args: Sequence[str]) -> subprocess.CompletedProcess:
    return subprocess.run(list(args), capture_output=True, text=True, check=False, timeout=120)


def az_command() -> str:
    return shutil.which("az") or AZ_FALLBACK


def project_slug(folder: str) -> str:
    """The name of Claude Code's per-project directory for an absolute folder path."""
    return re.sub(r"[^A-Za-z0-9]", "-", folder)


def context_dirs(folder: Path) -> list[Path]:
    """The folder and every parent up to the filesystem root."""
    return [folder, *folder.parents]


@dataclass
class Inputs:
    blind: Path
    runner: Path
    repo: Path
    runner_commit: str
    notes_ref: str
    home: Path
    git_show: GitShow
    git_ls: GitLs
    run: Runner


@dataclass
class Result:
    failures: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # INFO and CONFIRM lines


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _tree(root: Path) -> tuple[set[str], set[str]]:
    """All files and directories under ``root`` as POSIX paths relative to it (hidden included)."""
    files: set[str] = set()
    dirs: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root):
        base = Path(dirpath).relative_to(root)
        for name in dirnames:
            dirs.add((base / name).as_posix())
        for name in filenames:
            files.add((base / name).as_posix())
    return files, dirs


def _ancestors(path: str) -> list[str]:
    parents = PurePosixPath(path).parents
    return [p.as_posix() for p in parents if p.as_posix() != "."]


def _notes(inputs: Inputs) -> tuple[list[str], list[str]]:
    """The note file names at the notes ref (without README.md), and any failure."""
    try:
        paths = inputs.git_ls(inputs.repo, inputs.notes_ref, NOTES_DIR)
    except (LookupError, OSError, subprocess.SubprocessError) as exc:
        return [], [f"cannot list {NOTES_DIR} at {inputs.notes_ref}: {exc}"]
    names = sorted(PurePosixPath(p).name for p in paths)
    return [name for name in names if name != "README.md"], []


def check_folder(inputs: Inputs, notes: list[str]) -> Result:
    result = Result()
    expected_files = {"README.md", "ATTEMPTS.md", ".claude/settings.json", ENV_FILE, "tools/m4.py"}
    expected_files |= {f"tasks/{task_id}/task.md" for task_id in TASK_IDS}
    expected_files |= {f"notes/{note}" for note in notes}
    expected_dirs = {".claude", "tasks", "notes", "tools", "work"}
    expected_dirs |= {f"tasks/{task_id}" for task_id in TASK_IDS}

    files, dirs = _tree(inputs.blind)
    unexpected_dirs: set[str] = set()
    work_tasks: list[str] = []
    for d in sorted(dirs):
        if any(a in unexpected_dirs for a in _ancestors(d)):
            continue
        parts = d.split("/")
        if parts[0] == "work" and len(parts) >= 2:
            if parts[1] in TASK_IDS:
                if len(parts) == 2:
                    work_tasks.append(parts[1])
                continue
        elif d in expected_dirs:
            continue
        unexpected_dirs.add(d)
        result.failures.append(f"unexpected directory {d}/")
    for f in sorted(files):
        if f in expected_files or any(a in unexpected_dirs for a in _ancestors(f)):
            continue
        parts = f.split("/")
        if parts[0] == "work" and len(parts) > 2 and parts[1] in TASK_IDS:
            continue
        where = " directly in work/" if parts[0] == "work" and len(parts) == 2 else ""
        result.failures.append(f"unexpected file {f}{where}")
    for f in sorted(expected_files - files):
        result.failures.append(f"missing file {f}")
    if "work" not in dirs:
        result.failures.append("missing directory work/")
    present = ", ".join(work_tasks) if work_tasks else "(none)"
    result.notes.append(f"INFO work task directories: {present}")
    return result


def parse_env(data: bytes) -> tuple[dict[str, str], list[str]]:
    """The keys of ``tools/m4.env`` and every problem with them."""
    values: dict[str, str] = {}
    problems: list[str] = []
    for number, raw in enumerate(data.decode("utf-8", errors="replace").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            problems.append(f"{ENV_FILE} line {number} is not KEY=VALUE")
        elif key not in ENV_KEYS:
            problems.append(f"{ENV_FILE} has an unexpected key {key}")
        elif key in values:
            problems.append(f"{ENV_FILE} sets {key} twice")
        else:
            values[key] = value.strip()
    for key in ENV_KEYS:
        if key not in values:
            problems.append(f"{ENV_FILE} lacks the key {key}")
    return values, problems


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def _show(inputs: Inputs, ref: str, path: str, result: Result) -> bytes | None:
    try:
        return inputs.git_show(inputs.repo, ref, path)
    except (LookupError, OSError, subprocess.SubprocessError) as exc:
        result.failures.append(f"cannot read {ref}:{path} from the repository: {exc}")
        return None


def _compare(name: str, actual: bytes | None, expected: bytes | None, result: Result) -> None:
    if expected is None:
        return
    if actual is None:
        result.failures.append(f"{name} is missing")
    elif _sha256(actual) != _sha256(expected):
        result.failures.append(f"{name} differs from its source (sha256 {_sha256(actual)[:12]})")


def runner_list(data: bytes) -> list[str]:
    lines = data.decode("utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.strip().startswith("#")]


def check_hashes(inputs: Inputs, notes: list[str]) -> Result:
    result = Result()
    for task_id in TASK_IDS:
        group = ("benchmarks",) if task_id in DEVELOPMENT_TASKS else ("benchmarks", "generality")
        source = _read(inputs.repo.joinpath(*group, task_id, "task.md"))
        if source is None:
            result.failures.append(f"the source of tasks/{task_id}/task.md is missing")
            continue
        rel = f"tasks/{task_id}/task.md"
        _compare(rel, _read(inputs.blind / rel), source, result)
    for note in notes:
        expected = _show(inputs, inputs.notes_ref, f"{NOTES_DIR}/{note}", result)
        _compare(f"notes/{note}", _read(inputs.blind / "notes" / note), expected, result)
    for rel, source_path in TOOL_SOURCES.items():
        expected = _show(inputs, inputs.runner_commit, source_path, result)
        _compare(rel, _read(inputs.blind / rel), expected, result)

    env = _read(inputs.blind / ENV_FILE)
    if env is None:
        result.failures.append(f"{ENV_FILE} is missing")
    else:
        values, problems = parse_env(env)
        result.failures.extend(problems)
        runner_dir = values.get("M4_RUNNER_DIR")
        if runner_dir is not None:
            # The helper mounts this directory and the README sends the session to it: it must be
            # the runner this check scanned.
            path = Path(runner_dir)
            if not path.is_absolute() or path.resolve() != Path(inputs.runner).resolve():
                result.failures.append(
                    f"{ENV_FILE} M4_RUNNER_DIR is not the scanned runner {inputs.runner}"
                )

    listing = _show(inputs, inputs.runner_commit, RUNNER_LIST, result)
    if listing is not None:
        listed = runner_list(listing)
        files, dirs = _tree(inputs.runner)
        allowed_dirs = {a for path in listed for a in _ancestors(path)}
        for f in sorted(files - set(listed)):
            result.failures.append(f"runner holds an unexpected file {f}")
        for d in sorted(dirs - allowed_dirs):
            if not any(f.startswith(d + "/") for f in files):
                result.failures.append(f"runner holds an unexpected directory {d}/")
        for path in listed:
            expected = _show(inputs, inputs.runner_commit, path, result)
            _compare(f"runner {path}", _read(inputs.runner / path), expected, result)
    return result


def _scan(name: str, data: bytes, result: Result) -> None:
    text = data.decode("utf-8", errors="replace")
    for forbidden in FORBIDDEN_STRINGS:
        if forbidden in text:
            result.failures.append(f"{name} contains {forbidden!r}")


def check_strings(inputs: Inputs) -> Result:
    result = Result()
    files, _ = _tree(inputs.blind)
    for rel in sorted(files):
        if rel.split("/")[0] in ("tasks", "work"):
            continue
        data = _read(inputs.blind / rel)
        if data is not None:
            _scan(rel, data, result)
    files, _ = _tree(inputs.runner)
    for rel in sorted(files):
        data = _read(inputs.runner / rel)
        if data is not None:
            _scan(f"runner {rel}", data, result)
    return result


def _memory_entries(memory: Path, result: Result) -> None:
    entries = sorted(memory.iterdir(), key=lambda p: p.name)
    transcripts = {p.stem for p in entries if p.is_file() and p.suffix == ".jsonl"}
    for entry in entries:
        if entry.is_file() and entry.suffix == ".jsonl":
            result.notes.append(f"INFO auto-memory carry-over: {entry.name}")
        elif entry.is_dir() and entry.name == "memory":
            files, _ = _tree(entry)
            for f in sorted(files):
                result.notes.append(f"INFO auto-memory carry-over: memory/{f}")
        elif entry.is_dir() and entry.name in transcripts:
            files, _ = _tree(entry)
            count = len(files)
            result.notes.append(f"INFO auto-memory carry-over: {entry.name}/ ({count} files)")
        else:
            result.failures.append(f"auto-memory {memory} holds an unexpected entry {entry.name}")


def _confirm_user_items(claude: Path, result: Result) -> None:
    for name in USER_ITEMS:
        directory = claude / name
        if directory.is_dir():
            entries = sorted(p.name for p in directory.iterdir())
            listed = ", ".join(entries) if entries else "(empty)"
            result.notes.append(f"CONFIRM {directory}: {listed}")
        else:
            result.notes.append(f"CONFIRM {directory}: absent")
    settings = claude / "settings.json"
    if not settings.is_file():
        result.notes.append(f"CONFIRM {settings}: absent")
        return
    try:
        data = json.loads(settings.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        result.notes.append(f"CONFIRM {settings}: not readable as JSON, check its hooks by hand")
        return
    has_hooks = isinstance(data, dict) and "hooks" in data
    result.notes.append(f"CONFIRM {settings}: {'has a' if has_hooks else 'no'} hooks key")


def check_context(inputs: Inputs) -> Result:
    result = Result()
    folder = inputs.blind.resolve()
    for directory in context_dirs(folder):
        for name in INSTRUCTION_FILES:
            if (directory / name).is_file():
                result.failures.append(f"{directory / name} would be loaded as instructions")
    claude = inputs.home / ".claude"
    if (claude / "CLAUDE.md").is_file():
        result.failures.append(f"user-level {claude / 'CLAUDE.md'} would be loaded")
    memory = claude / "projects" / project_slug(str(folder))
    if memory.is_dir():
        _memory_entries(memory, result)
    elif memory.exists():
        result.failures.append(f"auto-memory {memory} is not a directory")
    else:
        result.notes.append(f"INFO auto-memory {memory}: absent")
    _confirm_user_items(claude, result)
    return result


def _succeeds(inputs: Inputs, args: list[str]) -> str | None:
    """None when the command exits 0, else a short reason."""
    try:
        done = inputs.run(args)
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)
    if done.returncode != 0:
        return f"exit {done.returncode}"
    return None


def check_ready(inputs: Inputs) -> Result:
    result = Result()
    env = _read(inputs.blind / ENV_FILE)
    image = parse_env(env)[0].get("M4_LOCAL_IMAGE") if env is not None else None
    if not image:
        result.failures.append(f"no M4_LOCAL_IMAGE in {ENV_FILE}")
    else:
        reason = _succeeds(inputs, ["docker", "image", "inspect", image])
        if reason:
            result.failures.append(f"local image {image} not found ({reason})")
    reason = _succeeds(inputs, [az_command(), "account", "show", "-o", "none"])
    if reason:
        result.failures.append(f"az account show failed ({reason}); sign in with az login")
    return result


def preflight(inputs: Inputs) -> tuple[bool, list[str]]:
    """Run the five checks; return (passed, output lines)."""
    notes, note_failures = _notes(inputs)
    folder = check_folder(inputs, notes)
    folder.failures[:0] = note_failures
    results = [
        folder,
        check_hashes(inputs, notes),
        check_strings(inputs),
        check_context(inputs),
        check_ready(inputs),
    ]
    lines: list[str] = []
    for name, result in zip(CHECKS, results, strict=True):
        lines.extend(result.notes)
        if result.failures:
            lines.extend(f"FAIL {name}: {failure}" for failure in result.failures)
        else:
            lines.append(f"PASS {name}")
    passed = not any(result.failures for result in results)
    lines.append("PREFLIGHT PASS" if passed else "PREFLIGHT FAIL")
    return passed, lines


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="M4 blind folder pre-flight check (plan B6).")
    parser.add_argument("--blind", type=Path, required=True, help="the blind folder")
    parser.add_argument("--runner", type=Path, required=True, help="the laptop runner directory")
    parser.add_argument("--repo", type=Path, required=True, help="the repository working tree")
    parser.add_argument(
        "--runner-commit", help="commit of the runner export (default: the runner directory name)"
    )
    parser.add_argument("--notes-ref", default="v0.3.0", help="git ref of the knowledge notes")
    parser.add_argument("--home", type=Path, help="user home directory (default: Path.home())")
    return parser


def main(
    argv: Iterable[str] | None = None,
    *,
    git_show: GitShow = default_git_show,
    git_ls: GitLs = default_git_ls,
    run: Runner = default_run,
) -> int:
    parser = _parser()
    args = parser.parse_args(None if argv is None else list(argv))
    for option in ("blind", "runner", "repo"):
        if not getattr(args, option).is_dir():
            parser.error(f"--{option} {getattr(args, option)} is not a directory")
    inputs = Inputs(
        blind=args.blind.resolve(),
        runner=args.runner.resolve(),
        repo=args.repo.resolve(),
        runner_commit=args.runner_commit or args.runner.resolve().name,
        notes_ref=args.notes_ref,
        home=args.home if args.home is not None else Path.home(),
        git_show=git_show,
        git_ls=git_ls,
        run=run,
    )
    try:
        sys.stdout.reconfigure(errors="backslashreplace")
    except (AttributeError, ValueError):
        pass
    passed, lines = preflight(inputs)
    for line in lines:
        print(line)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
