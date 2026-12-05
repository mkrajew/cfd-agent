"""The VM side of the M4 blind route: `m4_blob.py`, `m4_compute.sh` and `install_vm.sh`.

``m4_blob.py`` is tested directly (no Azure: only the local commands). ``m4_compute.sh`` runs with
stub ``docker``, ``systemd-run`` and a stub blob store (Linux only, as the other VM-script tests).
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

M4_DIR = Path(__file__).resolve().parents[2] / "scripts" / "m4"
COMPUTE = M4_DIR / "m4_compute.sh"
INSTALL = M4_DIR / "install_vm.sh"
SH = shutil.which("sh")
PYTHON3 = shutil.which("python3")
posix_only = pytest.mark.skipif(
    sys.platform == "win32" or SH is None or PYTHON3 is None,
    reason="needs a POSIX sh and python3 (runs in CI and in the Linux image)",
)


def load_blob():
    spec = importlib.util.spec_from_file_location("m4_blob", M4_DIR / "m4_blob.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


m4_blob = load_blob()


# --- m4_blob.py ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "runs/x/attempt-1/status.json",
        "cavity/attempt-4/status.json",
        "cavity/attempt-1/other.json",
        "../cavity/attempt-1/status.json",
        "Cavity/attempt-1/status.json",
        "cavity/attempt-1/analysis/status.json",
    ],
)
def test_blob_names_outside_the_route_are_refused(name):
    with pytest.raises(m4_blob.UsageError):
        m4_blob.check_blob_name(name)


def test_blob_helper_only_knows_the_m4_container():
    assert m4_blob.CONTAINER == "m4-blind"
    text = (M4_DIR / "m4_blob.py").read_text(encoding="utf-8")
    assert '"runs"' not in text and "'runs'" not in text


def test_set_status_creates_every_key_and_updates_in_place(tmp_path):
    status = tmp_path / "status.json"
    sha = "a" * 64
    assert m4_blob.main(["set-status", str(status), "state=started", "started_utc=now"]) == 0
    assert m4_blob.main(["set-status", str(status), f"fixture_sha256={sha}"]) == 0
    record = json.loads(status.read_text(encoding="utf-8"))
    assert list(record) == list(m4_blob.STATUS_KEYS)
    assert record["state"] == "started" and record["fixture_sha256"] == sha
    assert record["exit_code"] is None
    assert m4_blob.main(["set-status", str(status), "state=finished", "exit_code=0"]) == 0
    record = json.loads(status.read_text(encoding="utf-8"))
    assert record["state"] == "finished" and record["exit_code"] == 0
    assert record["started_utc"].endswith("Z")


@pytest.mark.parametrize("item", ["state=done", "exit_code=x", "colour=red", "fixture_sha256=zz"])
def test_set_status_refuses_bad_values(tmp_path, item):
    assert m4_blob.main(["set-status", str(tmp_path / "s.json"), item]) == 2


def test_exists_reports_a_failure_apart_from_a_missing_blob(monkeypatch):
    def broken():
        raise RuntimeError("no network")

    monkeypatch.setattr(m4_blob, "container_client", broken)
    assert m4_blob.main(["exists", "task-a/attempt-1/status.json"]) == 3


def test_sha256_prints_null_for_a_missing_file(tmp_path, capsys):
    assert m4_blob.main(["sha256", str(tmp_path / "missing")]) == 0
    assert capsys.readouterr().out.strip() == "null"
    (tmp_path / "f").write_bytes(b"abc")
    assert m4_blob.main(["sha256", str(tmp_path / "f")]) == 0
    assert capsys.readouterr().out.strip() == hashlib.sha256(b"abc").hexdigest()


def make_work(out: Path) -> None:
    case = out / "work" / "case"
    for path in (
        case / "system" / "controlDict",
        case / "100" / "U",
        out / "work" / "quantities.json",
        case / "processor0" / "constant" / "polyMesh" / "points",
        case / "processor0" / "50" / "U",
        case / "processor0" / "100" / "U",
        case / "processor1" / "100" / "U",
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")


def names(tarball: Path) -> set[str]:
    with tarfile.open(tarball) as archive:
        return set(archive.getnames())


def test_pack_leaves_out_processor_directories(tmp_path):
    make_work(tmp_path / "out")
    assert m4_blob.main(["pack", str(tmp_path / "out"), str(tmp_path / "r.tar.gz")]) == 0
    packed = names(tmp_path / "r.tar.gz")
    assert "work/quantities.json" in packed and "work/case/100/U" in packed
    assert not [name for name in packed if "processor" in name]


def test_pack_of_a_failed_run_keeps_only_the_latest_processor_time(tmp_path):
    make_work(tmp_path / "out")
    m4_blob.pack(tmp_path / "out", tmp_path / "r.tar.gz", failed=True)
    packed = names(tmp_path / "r.tar.gz")
    assert "work/case/processor0/100/U" in packed and "work/case/processor1/100/U" in packed
    assert "work/case/processor0/50/U" not in packed
    assert not [name for name in packed if "polyMesh" in name and "processor" in name]


# --- m4_compute.sh ------------------------------------------------------------------------------

DOCKER_STUB = r"""#!/bin/sh
echo "docker $*" >> "$STUB_LOG"
case "$1" in
  inspect) if [ -n "${STUB_RUNNING:-}" ]; then echo "$STUB_RUNNING"; exit 0; fi; exit 1 ;;
  wait) echo "${STUB_EXIT:-0}" ;;
  logs) echo "result: not scored (compute only)" ;;
  create) if [ -n "${STUB_CREATE_FAILS:-}" ]; then exit 1; fi ;;
esac
exit 0
"""

LOG_STUB = r"""#!/bin/sh
echo "$(basename "$0") $*" >> "$STUB_LOG"
if [ "$(basename "$0")" = systemd-run ] && [ -n "${STUB_SYSTEMD_FAILS:-}" ]; then exit 1; fi
exit 0
"""

# The host Python: blob commands use a local directory as the store; the others run m4_blob.py.
PY_STUB = r"""#!/bin/sh
script=$1; shift
case "$1" in
  download) [ -f "$STUB_BLOBS/$2" ] || exit 1; cp "$STUB_BLOBS/$2" "$3" ;;
  upload)
    if [ -n "${STUB_UPLOAD_FAILS:-}" ] && echo "$3" | grep -q "$STUB_UPLOAD_FAILS"; then exit 1; fi
    if [ -e "$M4_STATE_DIR/active-run" ]; then m=yes; else m=no; fi
    echo "upload $3 marker=$m" >> "$STUB_LOG"
    mkdir -p "$(dirname "$STUB_BLOBS/$3")"; cp "$2" "$STUB_BLOBS/$3" ;;
  exists) [ -f "$STUB_BLOBS/$2" ] ;;
  *) exec __PYTHON3__ "$script" "$@" ;;
esac
"""


def fixture_tarball(extra: str | None = None) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name in ("fixture/fixture.json", "fixture/geometry.py", extra):
            if name is None:
                continue
            data = b"{}"
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


@pytest.fixture
def vm(tmp_path: Path) -> dict[str, str]:
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for name, body in (
        ("docker", DOCKER_STUB),
        ("systemd-run", LOG_STUB),
        ("timeout", '#!/bin/sh\nshift\nexec "$@"\n'),
        ("chown", LOG_STUB),
        ("hostpy", PY_STUB.replace("__PYTHON3__", PYTHON3 or "python3")),
    ):
        path = stubs / name
        path.write_text(body, encoding="utf-8")
        path.chmod(0o755)
    home = tmp_path / "m4-runner"
    (home / "bin").mkdir(parents=True)
    shutil.copy(M4_DIR / "m4_blob.py", home / "bin" / "m4_blob.py")
    shutil.copy(COMPUTE, home / "bin" / "m4_compute.sh")
    (home / "runner").mkdir()
    (home / "bin" / "m4.conf").write_text(
        f"RUNNER_DIR={home / 'runner'}\nIMAGE=example/image:tag\n", encoding="utf-8"
    )
    env_file = tmp_path / "env"
    env_file.write_text("CFDAGENT_STORAGE_ACCOUNT_URL=https://example.invalid\n", encoding="utf-8")
    blobs = tmp_path / "blobs" / "task-a" / "attempt-1"
    blobs.mkdir(parents=True)
    (blobs / "fixture.tar.gz").write_bytes(fixture_tarball())
    return {
        "PATH": f"{stubs}:/usr/local/bin:/usr/bin:/bin",
        "M4_HOME": str(home),
        "M4_DATA": str(tmp_path / "data"),
        "M4_STATE_DIR": str(tmp_path / "state"),
        "M4_ENV_FILE": str(env_file),
        "M4_PYTHON": str(stubs / "hostpy"),
        "M4_RETRY_SLEEP": "0",
        "STUB_LOG": str(tmp_path / "calls.log"),
        "STUB_BLOBS": str(tmp_path / "blobs"),
    }


def run_compute(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    assert SH is not None
    return subprocess.run(
        [SH, str(COMPUTE), *args], env=env, capture_output=True, text=True, check=False
    )


def calls(env: dict[str, str]) -> list[str]:
    log = Path(env["STUB_LOG"])
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def blob_status(env: dict[str, str], task: str = "task-a", attempt: int = 1) -> dict | None:
    path = Path(env["STUB_BLOBS"]) / task / f"attempt-{attempt}" / "status.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


@posix_only
@pytest.mark.parametrize(
    "args",
    [
        ("../x", "1", "1"),
        ("Task-A", "1", "1"),
        ("-x", "1", "1"),
        ("task-a\nother", "1", "1"),
        ("a" * 41, "1", "1"),
        ("task-a", "4", "1"),
        ("task-a", "0", "1"),
        ("task-a", "1", "5"),
        ("task-a", "1", "0"),
        ("task-a", "1"),
    ],
)
def test_compute_checks_its_arguments_before_anything_runs(vm, args):
    result = run_compute(vm, *args)
    assert result.returncode == 2
    assert "M4_STARTED" not in result.stdout
    assert calls(vm) == []


@posix_only
def test_compute_starts_a_locked_down_container_and_records_the_start(vm):
    result = run_compute(vm, "task-a", "1", "2")
    assert result.returncode == 0, result.stdout + result.stderr
    stored = Path(vm["STUB_BLOBS"]) / "task-a" / "attempt-1" / "fixture.tar.gz"
    sha = hashlib.sha256(stored.read_bytes()).hexdigest()
    assert f"M4_STARTED fixture_sha256={sha}" in result.stdout
    status = blob_status(vm)
    assert status["state"] == "started" and status["fixture_sha256"] == sha
    (create,) = [line for line in calls(vm) if line.startswith("docker create")]
    for part in (
        "--network none",
        "--cap-drop ALL",
        "--security-opt no-new-privileges",
        f"{vm['M4_HOME']}/runner:/work:ro",
        "/in/fixture:/fixture:ro",
        "/out:/out",
        "example/image:tag",
        "python /work/scripts/calibration_steps.py /fixture --keep /out/work --gate --n-procs 2",
    ):
        assert part in create
    assert create.count(" -v ") == 3
    order = [line.split()[0] + " " + line.split()[1] for line in calls(vm)]
    assert order.index("docker create") < order.index("docker start")
    assert any(line.startswith("systemd-run") and "--watch task-a 1" in line for line in calls(vm))
    assert (Path(vm["M4_STATE_DIR"]) / "active-run").exists()


@posix_only
def test_compute_refuses_while_another_computation_runs(vm):
    vm["STUB_RUNNING"] = "true"
    result = run_compute(vm, "task-a", "1", "1")
    assert result.returncode == 1 and "M4_REFUSED" in result.stdout
    assert blob_status(vm) is None
    assert not [line for line in calls(vm) if line.startswith("docker create")]


@posix_only
def test_compute_refuses_while_a_result_is_still_being_uploaded(vm):
    marker = Path(vm["M4_STATE_DIR"]) / "active-run"
    marker.parent.mkdir(parents=True)
    marker.touch()
    result = run_compute(vm, "task-a", "1", "1")
    assert result.returncode == 1 and "M4_REFUSED" in result.stdout
    assert blob_status(vm) is None


@posix_only
def test_compute_refuses_an_attempt_that_already_started(vm):
    started = Path(vm["STUB_BLOBS"]) / "task-a" / "attempt-1" / "status.json"
    started.write_text('{"state": "finished"}', encoding="utf-8")
    result = run_compute(vm, "task-a", "1", "1")
    assert result.returncode == 1 and "M4_REFUSED" in result.stdout
    assert json.loads(started.read_text(encoding="utf-8")) == {"state": "finished"}


@posix_only
@pytest.mark.parametrize("extra", ["other/file.py", "fixture/../escape.py", "/etc/x"])
def test_compute_refuses_a_fixture_with_paths_outside_fixture(vm, extra):
    tarball = Path(vm["STUB_BLOBS"]) / "task-a" / "attempt-1" / "fixture.tar.gz"
    tarball.write_bytes(fixture_tarball(extra))
    result = run_compute(vm, "task-a", "1", "1")
    assert result.returncode == 1 and "M4_FAILED" in result.stdout
    assert blob_status(vm) is None  # the attempt was not used


@posix_only
def test_compute_does_not_start_when_the_status_upload_fails(vm):
    vm["STUB_UPLOAD_FAILS"] = "status.json"
    result = run_compute(vm, "task-a", "1", "1")
    assert result.returncode == 1 and "M4_FAILED" in result.stdout
    assert blob_status(vm) is None
    assert not [line for line in calls(vm) if line.startswith("docker start")]
    assert any(line.startswith("docker rm -f m4-compute") for line in calls(vm))
    assert not (Path(vm["M4_STATE_DIR"]) / "active-run").exists()


def start_and_fake_a_run(vm: dict[str, str], *, processor: bool = False) -> Path:
    assert run_compute(vm, "task-a", "1", "4").returncode == 0
    out = Path(vm["M4_DATA"]) / "task-a" / "attempt-1" / "out"
    if processor:
        make_work(out)
    (out / "work").mkdir(parents=True, exist_ok=True)
    (out / "work" / "quantities.json").write_text('{"q": 1.0}', encoding="utf-8")
    return out


@posix_only
def test_watch_uploads_the_result_and_finishes_the_record(vm):
    start_and_fake_a_run(vm)
    result = run_compute(vm, "--watch", "task-a", "1")
    assert result.returncode == 0
    blobs = Path(vm["STUB_BLOBS"]) / "task-a" / "attempt-1"
    assert "result: not scored" in (blobs / "report.txt").read_text(encoding="utf-8")
    assert "work/quantities.json" in names(blobs / "result.tar.gz")
    status = blob_status(vm)
    assert status["state"] == "finished" and status["exit_code"] == 0
    assert status["quantities_sha256"] == hashlib.sha256(b'{"q": 1.0}').hexdigest()
    assert status["packed_bytes"] == (blobs / "result.tar.gz").stat().st_size
    assert status["wall_seconds"] >= 0 and status["finished_utc"].endswith("Z")
    assert not (Path(vm["M4_STATE_DIR"]) / "active-run").exists()
    # The daily-shutdown marker is held until the final record is uploaded.
    finals = [line for line in calls(vm) if line.startswith("upload task-a/attempt-1/status.json")]
    assert finals[-1].endswith("marker=yes")


@posix_only
def test_compute_stops_the_container_when_the_watcher_cannot_start(vm):
    vm["STUB_SYSTEMD_FAILS"] = "1"
    result = run_compute(vm, "task-a", "1", "1")
    assert result.returncode == 1 and "M4_FAILED" in result.stdout
    assert any(line.startswith("docker rm -f m4-compute") for line in calls(vm))
    status = blob_status(vm)
    assert status["state"] == "finished" and status["exit_code"] == 125
    assert not (Path(vm["M4_STATE_DIR"]) / "active-run").exists()


@posix_only
def test_watch_of_a_failed_run_keeps_the_latest_processor_time(vm):
    vm["STUB_EXIT"] = "1"
    start_and_fake_a_run(vm, processor=True)
    assert run_compute(vm, "--watch", "task-a", "1").returncode == 0
    blobs = Path(vm["STUB_BLOBS"]) / "task-a" / "attempt-1"
    packed = names(blobs / "result.tar.gz")
    assert "work/case/processor0/100/U" in packed and "work/case/processor0/50/U" not in packed
    assert blob_status(vm)["exit_code"] == 1


@posix_only
def test_watch_refuses_to_upload_a_result_above_the_limit(vm):
    vm["M4_MAX_PACKED"] = "10"
    out = start_and_fake_a_run(vm)
    assert run_compute(vm, "--watch", "task-a", "1").returncode == 0
    blobs = Path(vm["STUB_BLOBS"]) / "task-a" / "attempt-1"
    assert not (blobs / "result.tar.gz").exists()
    assert (blobs / "report.txt").exists()
    assert blob_status(vm)["state"] == "too_large"
    assert (out / "work" / "quantities.json").exists()  # kept until the next computation


@posix_only
def test_a_new_computation_clears_the_kept_output_of_earlier_ones(vm):
    out = start_and_fake_a_run(vm)
    assert run_compute(vm, "--watch", "task-a", "1").returncode == 0
    old = out.parent.parent / "attempt-2" / "out" / "work"
    old.mkdir(parents=True)
    second = Path(vm["STUB_BLOBS"]) / "task-a" / "attempt-3"
    second.mkdir()
    (second / "fixture.tar.gz").write_bytes(fixture_tarball())
    assert run_compute(vm, "task-a", "3", "1").returncode == 0
    assert not old.exists()


# --- texts of the shell scripts -----------------------------------------------------------------


@pytest.mark.parametrize("script", [COMPUTE, INSTALL])
def test_vm_scripts_are_posix_sh(script):
    text = script.read_text(encoding="utf-8")
    assert text.startswith("#!/bin/sh\n")
    assert "set -eu\n" in text
    for bashism in ("pipefail", "[[", "<<<", "local ", "function "):
        assert bashism not in text, f"{script.name} uses {bashism!r}"
    assert "--container-name runs" not in text


def test_install_fetches_before_archiving_and_checks_the_frozen_src():
    text = INSTALL.read_text(encoding="utf-8")
    assert text.index("fetch") < text.index("git archive")
    assert "0c6b2e8" in text and "-- src" in text
    assert "scripts/calibration_steps.py" in text
    assert "run_calibration.py" not in text
    assert "m4.conf" in text and "m4_compute.sh" in text and "m4_blob.py" in text


def test_compute_never_mounts_a_writable_runner_or_fixture():
    text = COMPUTE.read_text(encoding="utf-8")
    assert ':/work:ro"' in text and ':/fixture:ro"' in text
    assert os.path.basename(str(COMPUTE)) == "m4_compute.sh"
