"""The helper of the blind work: local checks, computations on the VM, results and archive.

Usage, from the folder that holds ``tools/``, ``tasks/`` and ``work/``:

    python tools/m4.py local   <task> <attempt> [--until mesh|trial]
    python tools/m4.py submit  <task> <attempt> [--n-procs N]
    python tools/m4.py status  <task> <attempt>
    python tools/m4.py fetch   <task> <attempt>
    python tools/m4.py post    <task> <attempt>
    python tools/m4.py archive <task> <attempt>
    python tools/m4.py tutorials [PATH]

``<task>`` is a task id (a directory name under ``tasks/``) and ``<attempt>`` is 1, 2 or 3. Each
attempt lives in ``work/<task>/attempt-<n>/``: ``fixture/`` (written by you), ``local/`` (the
local checks), ``result/`` (the fetched computation), ``post/`` (post-processing reruns) and
``analysis/`` (your notes and plots).

The fixture is ``geometry.py``, ``mesh.py``, ``post.py``, ``fixture.json`` and ``case/`` (with
``0/``, ``constant/``, ``system/`` and ``system/controlDict``). ``local`` and ``submit`` check it
first: the files and directories exist, ``application`` names icoFoam, simpleFoam or pimpleFoam,
no dictionary holds code (``#codeStream``, ``#calc``, ``systemCall``, ``coded`` boundary
conditions), there are no symbolic links, and ``fixture.json`` holds ``expected_bbox`` (six
finite numbers, min below max on each axis), ``time_dependence`` ("steady" or "transient"),
``periodic_outputs`` (true or false) and optionally ``dimensionality`` ("2D", "axisymmetric" or
"3D"). For ``submit``, a ``case/system/decomposeParDict`` must have ``numberOfSubdomains`` equal
to ``--n-procs``. A fixture that fails the check is never sent, so no attempt is used.

Commands:

- ``local``: in the local image, without network, runs geometry, the geometry check, the mesh,
  the conversion, patch types and ``checkMesh`` (``--until mesh``, the default), or those and the
  three-step serial set-up trial (``--until trial``). It never runs the solver itself.
- ``submit``: one computation on the VM: the whole fixture with the convergence gate and a
  60-minute solver limit, on 1 to 4 ranks (``--n-procs``, default 1). A computation counts once
  the VM has started it (its ``status.json`` exists), whether it fails or not. At most three per
  task, one at a time, and only while the VM-time budget allows; a refusal says why.
- ``status``: prints the VM's record of the computation. A start with no result after 2 hours
  counts as used and is for the owner to look at.
- ``fetch``: downloads the result into ``result/`` and unpacks it, checks the SHA-256 of
  ``quantities.json`` against the record, then deallocates the VM when nothing else is running.
- ``post``: reruns ``fixture/post.py`` in the local image on ``result/work/case`` into
  ``post/quantities.json`` and logs the hashes in ``post/post_fixes.jsonl``. No solver runs; it is
  not a computation.
- ``archive``: uploads the attempt directory (without ``result/`` and ``local/``), the plain files
  of ``work/<task>/`` and ``ATTEMPTS.md``.
- ``tutorials [PATH]``: reads the OpenFOAM tutorials of the local image (``$FOAM_TUTORIALS``).
  ``PATH`` is relative to that directory (default: the directory itself); a directory is listed
  two levels deep, a file is printed. It takes no task or attempt.

Exit status: 0 on success, 1 for a refusal or a failure (with a one-line reason), 2 for a usage
or configuration error.

Configuration: ``tools/m4.env`` next to this script, ``KEY=VALUE`` lines (``#`` comments and blank
lines allowed): ``M4_STORAGE_ACCOUNT``, ``M4_RESOURCE_GROUP``, ``M4_VM``, ``M4_LOCAL_IMAGE``,
``M4_RUNNER_DIR`` (required), ``M4_TASKS`` (comma-separated task ids replacing the default list)
and ``M4_AZ`` (path of the az executable), both optional.

Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

CONTAINER = "m4-blind"
DEFAULT_TASKS = (
    "cavity-re100",
    "cavity-re1000",
    "pipe-re500",
    "cylinder-re20",
    "cylinder-re100",
    "step-re100",
    "flat-plate-re1e5",
)
TASK_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
RECORD_PATH = re.compile(r"([a-z0-9][a-z0-9-]{0,39})/attempt-([1-3])/(status|fetch)\.json")
MAX_ATTEMPTS = 3
MAX_N_PROCS = 4
UNTIL_CHOICES = ("mesh", "trial")
SOLVERS = ("icoFoam", "simpleFoam", "pimpleFoam")
DIMENSIONALITIES = ("2D", "axisymmetric", "3D")
TIME_DEPENDENCES = ("steady", "transient")
FIXTURE_FILES = ("geometry.py", "mesh.py", "post.py", "fixture.json")
DICTIONARY_CODE = ("#codeStream", "#calc", "systemCall")
CODED = re.compile(r"\bcoded\w*")
VM_SCRIPT = "/opt/m4-runner/bin/m4_compute.sh"
AZ_DEFAULT = r"C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
TUTORIAL_PATH = re.compile(r"[A-Za-z0-9_.+-]+(/[A-Za-z0-9_.+-]+)*")
TUTORIAL_SCRIPT = (
    'cd "$FOAM_TUTORIALS" && if [ -d "$1" ]; then find "$1" -maxdepth 2 | sort; '
    'else cat -- "$1"; fi'
)

# VM-time budget guard, in seconds.
STALE_AFTER_S = 2 * 3600  # a start with no result after this long no longer counts as running
OVERHEAD_S = 600  # VM start, run-command and upload of each computation
IDLE_TAIL_S = 1800  # idle VM time when fetch did not deallocate
STALE_CHARGE_S = 4200  # a stale or unreadable record
SOLVER_LIMIT_S = 3600  # charged when a finished record holds no wall time
NEW_RESERVE_S = 4200  # reserved for the computation being submitted
UNSTARTED_TASK_RESERVE_S = 4320  # 1.2 h kept for each task with no computation yet
BUDGET_LIMIT_S = 19 * 3600

MAX_FIXTURE_BYTES = 50 * 1024 * 1024
MAX_ARCHIVE_BYTES = 200 * 1024 * 1024

CONFIG_PATTERNS = {
    "M4_STORAGE_ACCOUNT": re.compile(r"[a-z0-9]{3,24}"),
    "M4_RESOURCE_GROUP": re.compile(r"[-\w.()]{1,90}"),
    "M4_VM": re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}"),
    "M4_LOCAL_IMAGE": re.compile(r"[a-z0-9][a-z0-9._/:-]*"),
}
CONFIG_KEYS = (*CONFIG_PATTERNS, "M4_RUNNER_DIR", "M4_TASKS", "M4_AZ")

Runner = Callable[..., subprocess.CompletedProcess]


class UsageError(Exception):
    """A configuration error: exit status 2."""


class Refusal(Exception):
    """A rule or a check refuses the command: exit status 1."""


class AzError(Exception):
    """An az call failed: exit status 1, with az's own error text."""


def run_command(args: list[str], *, capture: bool) -> subprocess.CompletedProcess[str]:
    """Run one command without a shell; capture its output only when asked."""
    return subprocess.run(
        args, text=True, capture_output=capture, check=False, encoding="utf-8", errors="replace"
    )


def utc_now() -> datetime:
    return datetime.now(UTC)


# --- configuration --------------------------------------------------------------------------


def load_config(path: Path) -> dict[str, str]:
    """Read and check ``tools/m4.env``; any problem is a ``UsageError``."""
    path = Path(path)
    if not path.is_file():
        raise UsageError(f"configuration file {path} is missing")
    config: dict[str, str] = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or key not in CONFIG_KEYS:
            raise UsageError(f"{path.name} line {number}: expected KEY=VALUE with a known key")
        config[key] = value
    for key, pattern in CONFIG_PATTERNS.items():
        if key not in config:
            raise UsageError(f"{path.name}: {key} is missing")
        if not pattern.fullmatch(config[key]):
            raise UsageError(f"{path.name}: {key} has an invalid value")
    runner = config.get("M4_RUNNER_DIR", "")
    if not runner or not Path(runner).is_absolute() or not Path(runner).is_dir():
        raise UsageError(f"{path.name}: M4_RUNNER_DIR must be an existing absolute directory")
    if "M4_TASKS" in config:
        ids = [t.strip() for t in config["M4_TASKS"].split(",")]
        if not ids or not all(TASK_ID.fullmatch(t) for t in ids):
            raise UsageError(f"{path.name}: M4_TASKS must be comma-separated task ids")
    if "M4_AZ" in config and not config["M4_AZ"]:
        raise UsageError(f"{path.name}: M4_AZ is empty")
    return config


def task_ids(config: dict[str, str]) -> tuple[str, ...]:
    if "M4_TASKS" in config:
        return tuple(t.strip() for t in config["M4_TASKS"].split(","))
    return DEFAULT_TASKS


def find_az(config: dict[str, str]) -> str:
    """``M4_AZ``, else ``az`` on the PATH, else the default Windows install, else an error."""
    if config.get("M4_AZ"):
        candidate = config["M4_AZ"]
        if Path(candidate).is_file():
            return candidate
        found = shutil.which(candidate)
        if found:
            return found
        raise UsageError(f"M4_AZ={candidate} is not an executable file")
    found = shutil.which("az")
    if found:
        return found
    if Path(AZ_DEFAULT).is_file():
        return AZ_DEFAULT
    raise UsageError("the az command was not found; set M4_AZ in tools/m4.env")


@dataclass
class Context:
    root: Path
    config: dict[str, str]
    run: Runner
    now: Callable[[], datetime]
    _az: str | None = field(default=None, repr=False)

    @property
    def az(self) -> str:
        if self._az is None:
            self._az = find_az(self.config)
        return self._az

    @property
    def runner_dir(self) -> Path:
        return Path(self.config["M4_RUNNER_DIR"])

    @property
    def image(self) -> str:
        return self.config["M4_LOCAL_IMAGE"]

    def attempt_dir(self, task: str, n: int) -> Path:
        return self.root / "work" / task / f"attempt-{n}"

    def az_call(self, args: list[str], what: str) -> subprocess.CompletedProcess[str]:
        result = self.run([self.az, *args], capture=True)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip() or "no error text"
            raise AzError(f"az {what} failed: {detail}")
        return result


# --- time -----------------------------------------------------------------------------------


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime(TIME_FORMAT)


def parse_stamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, TIME_FORMAT).replace(tzinfo=UTC)
    except ValueError:
        return None


def start_age(ctx: Context, status: dict) -> float | None:
    """Seconds since the record's start, or None when the start time is unreadable."""
    started = parse_stamp(status.get("started_utc"))
    return None if started is None else (ctx.now() - started).total_seconds()


def is_running(ctx: Context, status: dict) -> bool:
    """Started less than two hours ago (an unreadable start time counts as stale)."""
    if status.get("state") != "started":
        return False
    age = start_age(ctx, status)
    return age is not None and age < STALE_AFTER_S


# --- storage --------------------------------------------------------------------------------


def storage(ctx: Context, verb: str, *extra: str) -> subprocess.CompletedProcess[str]:
    args = [
        "storage",
        "blob",
        verb,
        "--auth-mode",
        "login",
        "--account-name",
        ctx.config["M4_STORAGE_ACCOUNT"],
        *extra,
        "--only-show-errors",
    ]
    return ctx.az_call(args, f"storage blob {verb}")


def blob_names(ctx: Context, prefix: str) -> set[str]:
    result = storage(ctx, "list", "--container-name", CONTAINER, "--prefix", prefix, "-o", "json")
    try:
        listing = json.loads(result.stdout or "[]")
    except ValueError as exc:
        raise AzError(f"az storage blob list returned unreadable output ({exc})") from exc
    return {item["name"] for item in listing if isinstance(item, dict) and "name" in item}


def download(ctx: Context, name: str, file: Path) -> None:
    storage(
        ctx, "download", "--container-name", CONTAINER, "--name", name, "--file", str(file),
        "-o", "none",
    )  # fmt: skip


def upload(ctx: Context, name: str, file: Path) -> None:
    storage(
        ctx, "upload", "--container-name", CONTAINER, "--name", name, "--file", str(file),
        "--overwrite", "-o", "none",
    )  # fmt: skip


def read_json_object(path: Path) -> dict:
    """The JSON object in ``path``; an unreadable file gives an empty dict."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def read_records(ctx: Context) -> dict[tuple[str, int], dict]:
    """Every ``status.json`` and ``fetch.json`` of the container, keyed by (task, attempt).

    Each value is ``{"status": dict | None, "fetch": dict | None}``. Only paths of the exact form
    ``<task>/attempt-<n>/<name>.json`` count: the download pattern's ``*`` also crosses ``/``.
    """
    records: dict[tuple[str, int], dict] = {}
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for kind in ("status", "fetch"):
            storage(
                ctx, "download-batch", "--source", CONTAINER, "--destination", str(base),
                "--pattern", f"*/attempt-?/{kind}.json", "-o", "none",
            )  # fmt: skip
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            match = RECORD_PATH.fullmatch(path.relative_to(base).as_posix())
            if not match:
                continue
            record = records.setdefault((match[1], int(match[2])), {"status": None, "fetch": None})
            record[match[3]] = read_json_object(path)
    return records


def read_status(ctx: Context, task: str, n: int) -> tuple[set[str], dict | None]:
    """The blob names of the attempt and its ``status.json`` (None when it does not exist)."""
    prefix = f"{task}/attempt-{n}/"
    names = {name.removeprefix(prefix) for name in blob_names(ctx, prefix)}
    if "status.json" not in names:
        return names, None
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "status.json"
        download(ctx, prefix + "status.json", target)
        status = read_json_object(target)
    if not status:
        raise Refusal(f"{task} attempt {n}: status.json is unreadable; tell the owner")
    return names, status


# --- the VM ---------------------------------------------------------------------------------


def vm_args(ctx: Context, *verb: str) -> list[str]:
    return ["vm", *verb, "-g", ctx.config["M4_RESOURCE_GROUP"], "-n", ctx.config["M4_VM"]]


def ensure_vm_running(ctx: Context) -> None:
    result = ctx.az_call([*vm_args(ctx, "get-instance-view"), "-o", "json"], "vm get-instance-view")
    try:
        view = json.loads(result.stdout or "{}")
        statuses = view.get("instanceView", {}).get("statuses", [])
        codes = [s.get("code", "") for s in statuses if isinstance(s, dict)]
    except (ValueError, AttributeError) as exc:
        raise AzError(f"az vm get-instance-view returned unreadable output ({exc})") from exc
    power = next((c for c in codes if c.startswith("PowerState/")), "PowerState/unknown")
    if power != "PowerState/running":
        print(f"the VM is {power.removeprefix('PowerState/')}: starting it")
        ctx.az_call([*vm_args(ctx, "start"), "-o", "none"], "vm start")


def release_vm(ctx: Context) -> bool:
    """Deallocate the VM unless a computation is running; True when deallocation was requested."""
    records = read_records(ctx)
    for (task, n), record in sorted(records.items()):
        if record["status"] is not None and is_running(ctx, record["status"]):
            print(f"VM left running: {task} attempt {n} is still computing")
            return False
    result = ctx.run([ctx.az, *vm_args(ctx, "deallocate"), "--no-wait", "-o", "none"], capture=True)
    if result.returncode != 0:
        detail = (result.stderr or "").strip() or "no error text"
        print(f"VM deallocation failed: {detail}; the VM may still be running", file=sys.stderr)
        return False
    print("VM deallocation requested")
    return True


def run_command_message(stdout: str) -> str:
    try:
        value = json.loads(stdout or "{}").get("value", [])
        return "\n".join(str(item.get("message", "")) for item in value if isinstance(item, dict))
    except (ValueError, AttributeError):
        return stdout or ""


# --- fixture --------------------------------------------------------------------------------


def strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", " ", text)


def check_fixture_json(path: Path) -> list[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"fixture.json: not readable JSON ({exc})"]
    if not isinstance(data, dict):
        return ["fixture.json: must be a JSON object"]
    problems = []
    bbox = data.get("expected_bbox")
    numbers = (
        isinstance(bbox, list)
        and len(bbox) == 6
        and all(isinstance(v, int | float) and not isinstance(v, bool) for v in bbox)
        and all(math.isfinite(v) for v in bbox)
    )
    if not numbers:
        problems.append(
            "fixture.json: expected_bbox must be 6 finite numbers "
            "[xmin, ymin, zmin, xmax, ymax, zmax]"
        )
    else:
        for i, axis in enumerate("xyz"):
            if not bbox[i] < bbox[i + 3]:
                problems.append(f"fixture.json: expected_bbox {axis}min must be below {axis}max")
    if data.get("time_dependence") not in TIME_DEPENDENCES:
        problems.append('fixture.json: time_dependence must be "steady" or "transient"')
    if not isinstance(data.get("periodic_outputs"), bool):
        problems.append("fixture.json: periodic_outputs must be true or false")
    if "dimensionality" in data and data["dimensionality"] not in DIMENSIONALITIES:
        problems.append('fixture.json: dimensionality must be "2D", "axisymmetric" or "3D"')
    return problems


def check_case(case: Path, n_procs: int | None) -> list[str]:
    problems = []
    for sub in ("0", "constant", "system"):
        if not (case / sub).is_dir():
            problems.append(f"case/{sub}/ is missing")
    control = case / "system" / "controlDict"
    if not control.is_file():
        problems.append("case/system/controlDict is missing")
    else:
        text = strip_comments(control.read_text(encoding="utf-8", errors="replace"))
        solvers = re.findall(r"(?m)^\s*application\s+(\S+?)\s*;", text)
        if not solvers:
            problems.append("case/system/controlDict: no 'application <solver>;' entry")
        for solver in solvers:
            if solver not in SOLVERS:
                problems.append(
                    f"case/system/controlDict: application {solver} is not allowed "
                    f"(only {', '.join(SOLVERS)})"
                )
    for path in sorted(case.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(case.parent).as_posix()
        text = path.read_bytes().decode("utf-8", errors="replace")
        found = [token for token in DICTIONARY_CODE if token in text]
        found += sorted(set(CODED.findall(text)))
        for token in found:
            problems.append(f"{rel}: {token} is not allowed (no code in dictionaries)")
    decompose = case / "system" / "decomposeParDict"
    if n_procs is not None and decompose.is_file():
        text = strip_comments(decompose.read_text(encoding="utf-8", errors="replace"))
        match = re.search(r"(?m)^\s*numberOfSubdomains\s+(\d+)\s*;", text)
        if not match:
            problems.append("case/system/decomposeParDict: no numberOfSubdomains entry")
        elif int(match[1]) != n_procs:
            problems.append(
                f"case/system/decomposeParDict: numberOfSubdomains {match[1]} "
                f"does not match --n-procs {n_procs}"
            )
    return problems


def validate_fixture(fixture: Path, n_procs: int | None = None) -> list[str]:
    """Every problem of the fixture directory; an empty list means it may be used.

    ``n_procs`` (``submit`` only) is checked against ``numberOfSubdomains``.
    """
    if fixture.is_symlink() or not fixture.is_dir():
        return [f"{fixture} is not a directory"]
    problems = []
    for dirpath, dirnames, filenames in os.walk(fixture):
        for name in sorted(dirnames + filenames):
            path = Path(dirpath) / name
            if path.is_symlink() or path.is_junction():
                rel = path.relative_to(fixture).as_posix()
                problems.append(f"{rel}: symlinks are not allowed in the fixture")
    for name in FIXTURE_FILES:
        if not (fixture / name).is_file():
            problems.append(f"{name} is missing")
    case = fixture / "case"
    if not case.is_dir():
        problems.append("case/ is missing")
    else:
        problems += check_case(case, n_procs)
    if (fixture / "fixture.json").is_file():
        problems += check_fixture_json(fixture / "fixture.json")
    return problems


def check_or_refuse(fixture: Path, n_procs: int | None = None) -> None:
    problems = validate_fixture(fixture, n_procs)
    if problems:
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        raise Refusal(f"the fixture check found {len(problems)} problem(s); nothing was sent")


def _neutral(member: tarfile.TarInfo) -> tarfile.TarInfo | None:
    parts = member.name.split("/")
    if "__pycache__" in parts or member.name.endswith(".pyc"):
        return None
    member.uid = member.gid = 0
    member.uname = member.gname = ""
    return member


def pack_fixture(fixture: Path, target: Path) -> None:
    with tarfile.open(target, "w:gz") as tar:
        tar.add(fixture, arcname="fixture", filter=_neutral)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --- docker ---------------------------------------------------------------------------------


def docker_base(ctx: Context, attempt: Path, *env: str) -> list[str]:
    """``docker run`` without network or capabilities, mounting only the attempt and the runner."""
    return [
        "docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "-e", "PYTHONDONTWRITEBYTECODE=1", *env,
        "-v", f"{attempt}:/attempt", "-v", f"{ctx.runner_dir}:/runner:ro",
    ]  # fmt: skip


# --- commands -------------------------------------------------------------------------------


def cmd_local(ctx: Context, args: argparse.Namespace) -> int:
    attempt = ctx.attempt_dir(args.task, args.attempt)
    check_or_refuse(attempt / "fixture")
    local = attempt / "local"
    if local.exists():
        shutil.rmtree(local)
    command = [
        *docker_base(ctx, attempt), "-w", "/attempt", ctx.image,
        "python", "/runner/scripts/calibration_steps.py", "/attempt/fixture",
        "--keep", "/attempt/local", "--gate", "--until", args.until,
    ]  # fmt: skip
    code = ctx.run(command, capture=False).returncode
    print(f"local check (--until {args.until}) exit code {code}; work directory {local}")
    return 0 if code == 0 else 1


def budget(ctx: Context, records: dict, task: str) -> tuple[int, int]:
    """VM seconds used by every record, and the reserve a new computation of ``task`` needs."""
    used = 0
    for record in records.values():
        status = record["status"]
        if status is None:
            continue
        if status.get("state") in ("finished", "too_large"):
            wall = status.get("wall_seconds")
            valid = isinstance(wall, int | float) and not isinstance(wall, bool)
            seconds = wall if valid and math.isfinite(wall) and wall >= 0 else SOLVER_LIMIT_S
            seconds += OVERHEAD_S
            if (record["fetch"] or {}).get("deallocated") is not True:
                seconds += IDLE_TAIL_S
            used += math.ceil(seconds)
        else:
            used += STALE_CHARGE_S
    started_tasks = {t for (t, _), r in records.items() if r["status"] is not None}
    unstarted = [t for t in task_ids(ctx.config) if t != task and t not in started_tasks]
    return used, NEW_RESERVE_S + UNSTARTED_TASK_RESERVE_S * len(unstarted)


def report_attempt_use(ctx: Context, task: str, n: int) -> None:
    try:
        names = blob_names(ctx, f"{task}/attempt-{n}/")
    except AzError as exc:
        print(f"{exc}", file=sys.stderr)
        print(f"could not check the attempt; run: python tools/m4.py status {task} {n}")
        return
    if f"{task}/attempt-{n}/status.json" in names:
        print("status.json exists: this attempt counts")
    else:
        print("not started: this attempt is not used")


def cmd_submit(ctx: Context, args: argparse.Namespace) -> int:
    task, n, n_procs = args.task, args.attempt, args.n_procs
    attempt = ctx.attempt_dir(task, n)
    check_or_refuse(attempt / "fixture", n_procs)

    records = read_records(ctx)
    started = sorted(key for key, record in records.items() if record["status"] is not None)
    if len([key for key in started if key[0] == task]) >= MAX_ATTEMPTS:
        raise Refusal(f"{task}: three computations used")
    if (task, n) in started:
        raise Refusal(f"{task}: attempt {n} already started")
    for other_task, other_n in started:
        if is_running(ctx, records[(other_task, other_n)]["status"]):
            raise Refusal(f"another computation is running: {other_task} attempt {other_n}")
    used, reserve = budget(ctx, records, task)
    if used + reserve > BUDGET_LIMIT_S:
        raise Refusal(
            f"VM-time budget: used {used / 3600:.2f} h + reserve {reserve / 3600:.2f} h "
            f"exceeds the limit of {BUDGET_LIMIT_S / 3600:.0f} h; ask the owner"
        )

    prefix = f"{task}/attempt-{n}/"
    with tempfile.TemporaryDirectory() as tmp:
        tarball = Path(tmp) / "fixture.tar.gz"
        pack_fixture(attempt / "fixture", tarball)
        size = tarball.stat().st_size
        if size > MAX_FIXTURE_BYTES:
            raise Refusal(f"the packed fixture is {size} bytes, above the 50 MB limit")
        sha = sha256_file(tarball)
        print(f"fixture packed: {size} bytes, SHA-256 {sha}")
        upload(ctx, prefix + "fixture.tar.gz", tarball)

    ensure_vm_running(ctx)
    script = f"{VM_SCRIPT} {task} {n} {n_procs}"
    command = [
        ctx.az, *vm_args(ctx, "run-command", "invoke"), "--command-id", "RunShellScript",
        "--scripts", script, "-o", "json",
    ]  # fmt: skip
    result = ctx.run(command, capture=True)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip() or "no error text"
        print(f"az vm run-command failed: {detail}", file=sys.stderr)
        report_attempt_use(ctx, task, n)
        # The VM script may still be starting the computation: no deallocation here; the
        # VM's idle shutdown stops it if nothing runs.
        return 1
    lines = [line.strip() for line in run_command_message(result.stdout).splitlines()]
    started_line = next((line for line in lines if line.startswith("M4_STARTED")), None)
    if started_line is not None:
        match = re.search(r"fixture_sha256=([0-9a-f]{64})", started_line)
        print(f"started: {task} attempt {n} on {n_procs} rank(s), fixture SHA-256 {sha}")
        if match is None or match[1] != sha:
            reported = match[1] if match else "nothing"
            print(f"warning: the VM reports fixture SHA-256 {reported}; tell the owner")
        print(f"check it with: python tools/m4.py status {task} {n}")
        return 0
    reason = next(
        (line for line in lines if line.startswith(("M4_REFUSED", "M4_FAILED"))),
        " | ".join(line for line in lines if line) or "no message",
    )
    print(f"the VM did not start the computation: {reason}")
    report_attempt_use(ctx, task, n)
    release_vm(ctx)
    return 1


def show(value: object) -> str:
    return "-" if value is None else str(value)


def print_status(ctx: Context, task: str, n: int, status: dict) -> None:
    state = status.get("state")
    print(f"{task} attempt {n}: {show(state)}")
    for label, key in (
        ("started", "started_utc"),
        ("finished", "finished_utc"),
        ("exit code", "exit_code"),
        ("wall seconds", "wall_seconds"),
        ("packed bytes", "packed_bytes"),
        ("fixture SHA-256", "fixture_sha256"),
        ("quantities SHA-256", "quantities_sha256"),
    ):
        print(f"  {label + ':':20s}{show(status.get(key))}")
    if state == "started" and not is_running(ctx, status):
        age = start_age(ctx, status)
        hours = "?" if age is None else f"{age / 3600:.1f}"
        print(f"started, no result after {hours} h: this attempt counts as used; tell the owner")
    elif state == "started":
        print("running; fetch it once the state is finished")


def cmd_status(ctx: Context, args: argparse.Namespace) -> int:
    task, n = args.task, args.attempt
    names, status = read_status(ctx, task, n)
    if status is None:
        print(f"{task} attempt {n}: not started")
        if "fixture.tar.gz" in names:
            print("fixture uploaded, not started: this attempt is not used")
        return 1
    print_status(ctx, task, n, status)
    return 0


def download_result(
    ctx: Context, task: str, n: int, names: set[str], status: dict, result: Path
) -> bool:
    """Download (and for a finished run unpack) the result; False on a hash mismatch."""
    prefix = f"{task}/attempt-{n}/"
    if status.get("state") == "too_large":
        for name in ("report.txt", "status.json"):
            if name in names:
                download(ctx, prefix + name, result / name)
        print(
            "the packed result exceeded 2 GB: it was not uploaded and stays on the VM until "
            "the next computation; report.txt holds the log"
        )
        return True
    for name in ("report.txt", "status.json"):
        if name in names:
            download(ctx, prefix + name, result / name)
    if "result.tar.gz" not in names:
        print(
            "no result.tar.gz: the VM could not pack the work directory; report.txt holds the log"
        )
        return True
    tarball = result / "result.tar.gz"
    download(ctx, prefix + "result.tar.gz", tarball)
    try:
        with tarfile.open(tarball, "r:gz") as tar:
            tar.extractall(result, filter="data")
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise Refusal(f"result.tar.gz cannot be unpacked ({type(exc).__name__}: {exc})") from None
    tarball.unlink()
    expected = status.get("quantities_sha256")
    if not expected:
        print("status.json holds no quantities SHA-256: the run wrote no quantities.json")
        return True
    quantities = result / "work" / "quantities.json"
    actual = sha256_file(quantities) if quantities.is_file() else "no file"
    if actual != expected:
        print(f"quantities.json SHA-256 mismatch: status.json {expected}, result {actual}")
        return False
    print(f"quantities.json SHA-256 {actual} matches status.json")
    return True


def cmd_fetch(ctx: Context, args: argparse.Namespace) -> int:
    task, n = args.task, args.attempt
    names, status = read_status(ctx, task, n)
    if status is None:
        print(f"{task} attempt {n}: not started")
        return 1
    state = status.get("state")
    if state == "started":
        print(f"{task} attempt {n}: still running")
        if not is_running(ctx, status):
            print_status(ctx, task, n, status)
        return 1
    if state not in ("finished", "too_large"):
        raise Refusal(f"{task} attempt {n}: unknown state {state!r} in status.json")
    result = ctx.attempt_dir(task, n) / "result"
    if result.exists():
        shutil.rmtree(result)
    result.mkdir(parents=True)
    try:
        ok = download_result(ctx, task, n, names, status, result)
    finally:
        deallocated = release_vm(ctx)
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp) / "fetch.json"
            record.write_text(
                json.dumps({"fetched_utc": stamp(ctx.now()), "deallocated": deallocated}),
                encoding="utf-8",
            )
            upload(ctx, f"{task}/attempt-{n}/fetch.json", record)
    print(f"{task} attempt {n}: {state}; report: {result / 'report.txt'}")
    return 0 if ok else 1


def cmd_post(ctx: Context, args: argparse.Namespace) -> int:
    attempt = ctx.attempt_dir(args.task, args.attempt)
    if not (attempt / "result" / "work" / "case").is_dir():
        raise Refusal("result/work/case/ is missing: fetch the result first")
    post_py = attempt / "fixture" / "post.py"
    if not post_py.is_file():
        raise Refusal("fixture/post.py is missing")
    post = attempt / "post"
    out = post / "quantities.json"
    if out.is_file():
        out.unlink()
    post.mkdir(parents=True, exist_ok=True)
    command = [
        *docker_base(ctx, attempt, "-e", "PYTHONPATH=/runner/src"),
        "-w", "/attempt/result/work", ctx.image,
        "python", "/attempt/fixture/post.py", "/attempt/result/work/case",
        "/attempt/post/quantities.json",
    ]  # fmt: skip
    code = ctx.run(command, capture=False).returncode
    if not out.is_file():
        print(f"post.py wrote no post/quantities.json (exit code {code}); nothing logged")
        return 1
    sha = sha256_file(out)
    original = read_json_object(attempt / "result" / "status.json").get("quantities_sha256")
    entry = {
        "utc": stamp(ctx.now()),
        "post_py_sha256": sha256_file(post_py),
        "quantities_sha256": sha,
        "original_quantities_sha256": original,
    }
    with (post / "post_fixes.jsonl").open("a", encoding="utf-8", newline="\n") as log:
        log.write(json.dumps(entry) + "\n")
    print(f"new post/quantities.json SHA-256 {sha} (logged in post/post_fixes.jsonl)")
    print("log this fix in ATTEMPTS.md: the error, the check that found it and this SHA-256")
    return 0 if code == 0 else 1


def stage_tree(source: Path, target: Path, skip_top: set[str]) -> None:
    for dirpath, dirnames, filenames in os.walk(source):
        here = Path(dirpath)
        top = here == source
        dirnames[:] = [
            d
            for d in sorted(dirnames)
            if d != "__pycache__"
            and not (top and d in skip_top)
            and not (here / d).is_symlink()
            and not (here / d).is_junction()
        ]
        for name in sorted(filenames):
            path = here / name
            if path.is_symlink() or name.endswith(".pyc"):
                continue
            destination = target / path.relative_to(source)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)


def cmd_archive(ctx: Context, args: argparse.Namespace) -> int:
    task, n = args.task, args.attempt
    attempt = ctx.attempt_dir(task, n)
    if not attempt.is_dir():
        raise Refusal(f"{attempt} does not exist")
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp) / "analysis"
        staging.mkdir()
        stage_tree(attempt, staging, {"result", "local"})
        for path in sorted(attempt.parent.iterdir()):
            if path.is_file() and not path.is_symlink():
                (staging / "_task").mkdir(exist_ok=True)
                shutil.copyfile(path, staging / "_task" / path.name)
        attempts_md = ctx.root / "ATTEMPTS.md"
        if attempts_md.is_file():
            shutil.copyfile(attempts_md, staging / "ATTEMPTS.md")
        files = sorted(p for p in staging.rglob("*") if p.is_file())
        total = sum(p.stat().st_size for p in files)
        if not files:
            raise Refusal("nothing to archive")
        if total > MAX_ARCHIVE_BYTES:
            raise Refusal(f"the archive is {total} bytes, above the 200 MB limit")
        storage(
            ctx, "upload-batch", "--destination", CONTAINER,
            "--destination-path", f"{task}/attempt-{n}/analysis", "--source", str(staging),
            "--overwrite", "-o", "none",
        )  # fmt: skip
        for path in files:
            print(f"  {path.relative_to(staging).as_posix()} ({path.stat().st_size} bytes)")
    print(f"archived {len(files)} file(s), {total} bytes, as {task}/attempt-{n}/analysis/")
    return 0


def tutorial_path(value: str) -> str:
    """A path relative to the tutorials directory: plain components, no ``..``, no option."""
    if not TUTORIAL_PATH.fullmatch(value) or value.startswith("-") or ".." in value.split("/"):
        raise argparse.ArgumentTypeError(f"not a path inside the tutorials directory: {value!r}")
    return value


def cmd_tutorials(ctx: Context, args: argparse.Namespace) -> int:
    """List or print a tutorial in the image; the path is the script's ``$1``, never its text."""
    command = [
        "docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", ctx.image,
        "sh", "-c", TUTORIAL_SCRIPT, "sh", args.path,
    ]  # fmt: skip
    return 0 if ctx.run(command, capture=False).returncode == 0 else 1


COMMANDS = {
    "local": cmd_local,
    "submit": cmd_submit,
    "status": cmd_status,
    "fetch": cmd_fetch,
    "post": cmd_post,
    "archive": cmd_archive,
    "tutorials": cmd_tutorials,
}


def build_parser(tasks: tuple[str, ...]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python tools/m4.py", description="local checks, computations, results, archive"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    tutorials = commands.add_parser("tutorials")
    tutorials.add_argument(
        "path", nargs="?", default=".", type=tutorial_path,
        help="path relative to the tutorials directory (default: the directory itself)",
    )  # fmt: skip
    for name in COMMANDS:
        if name == "tutorials":
            continue
        sub = commands.add_parser(name)
        sub.add_argument("task", choices=tasks, help="task id")
        sub.add_argument(
            "attempt", type=int, choices=range(1, MAX_ATTEMPTS + 1), help="attempt 1 to 3"
        )
        if name == "submit":
            sub.add_argument(
                "--n-procs", type=int, default=1, choices=range(1, MAX_N_PROCS + 1),
                help="MPI ranks, 1 to 4 (default 1)",
            )  # fmt: skip
        if name == "local":
            sub.add_argument(
                "--until", choices=UNTIL_CHOICES, default="mesh",
                help="stop after the mesh gate (default) or after the set-up trial",
            )  # fmt: skip
    return parser


def main(
    argv: list[str] | None = None,
    *,
    root: Path | None = None,
    env_file: Path | None = None,
    run: Runner | None = None,
    now: Callable[[], datetime] | None = None,
) -> int:
    here = Path(__file__).resolve()
    root = Path(root).absolute() if root is not None else here.parents[1]
    env_file = Path(env_file) if env_file is not None else here.parent / "m4.env"
    try:
        config = load_config(env_file)
        parser = build_parser(task_ids(config))
        try:
            args = parser.parse_args(argv)
        except SystemExit as exc:
            return exc.code if isinstance(exc.code, int) else 2
        ctx = Context(root=root, config=config, run=run or run_command, now=now or utc_now)
        return COMMANDS[args.command](ctx, args)
    except UsageError as exc:
        print(f"usage error: {exc}", file=sys.stderr)
        return 2
    except Refusal as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    except AzError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
