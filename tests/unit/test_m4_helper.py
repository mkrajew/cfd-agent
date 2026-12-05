"""scripts/m4/m4.py: the laptop helper of the M4 blind sessions.

No Azure and no Docker: every ``az`` and ``docker`` call goes to a fake that keeps the blobs of
the ``m4-blind`` container in a dict, records every call and lets a test script the VM.
"""

import fnmatch
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "m4" / "m4.py"
FORBIDDEN = REPO / "scripts" / "m4" / "forbidden_strings.py"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


m4 = load("m4_helper", SCRIPT)

NOW = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)
CONTAINER = "m4-blind"
BOOL_FLAGS = {"--overwrite", "--no-wait", "--only-show-errors"}


def utc(delta):
    return (NOW - delta).strftime("%Y-%m-%dT%H:%M:%SZ")


def status(state, *, age=timedelta(hours=1), wall=600, quantities=None, fixture="f" * 64):
    finished = state != "started"
    return {
        "state": state,
        "started_utc": utc(age),
        "finished_utc": utc(age - timedelta(seconds=wall)) if finished else None,
        "exit_code": 0 if finished else None,
        "wall_seconds": wall if finished else None,
        "packed_bytes": 1234 if finished else None,
        "fixture_sha256": fixture,
        "quantities_sha256": quantities,
    }


class Fake:
    """A fake ``az`` and ``docker``: blobs in a dict, every call recorded."""

    def __init__(self, az):
        self.az = az
        self.blobs: dict[str, bytes] = {}
        self.calls: list[list[str]] = []
        self.captures: list[bool] = []
        self.power = "PowerState/deallocated"
        self.message = "Enable succeeded: \n[stdout]\nM4_STARTED fixture_sha256={sha}\n\n[stderr]\n"
        self.run_command_hook = None
        self.run_command_rc = 0
        self.docker_hook = None
        self.docker_rc = 0
        self.fail: dict[str, str] = {}  # verb -> stderr of a failing az call

    def put(self, name, value):
        data = json.dumps(value).encode() if isinstance(value, dict) else value
        self.blobs[name] = data

    def az_calls(self, *words):
        return [c for c in self.calls if c[0] == self.az and c[1 : 1 + len(words)] == list(words)]

    def docker_calls(self):
        return [c for c in self.calls if c[0] == "docker"]

    def __call__(self, args, *, capture):
        assert isinstance(args, list) and all(isinstance(a, str) for a in args)
        self.calls.append(list(args))
        self.captures.append(capture)
        if args[0] == "docker":
            if self.docker_hook:
                self.docker_hook(args)
            return subprocess.CompletedProcess(args, self.docker_rc, "", "")
        assert args[0] == self.az, args
        return self._az(args)

    def _done(self, args, out="", rc=0, err=""):
        return subprocess.CompletedProcess(args, rc, out, err)

    def _options(self, rest):
        opts, i = {}, 0
        while i < len(rest):
            if rest[i] in BOOL_FLAGS:
                opts[rest[i]] = True
                i += 1
            else:
                opts[rest[i]] = rest[i + 1]
                i += 2
        return opts

    def _az(self, args):
        if args[1] == "storage":
            assert args[2] == "blob"
            verb = args[3]
            if verb in self.fail:
                return self._done(args, rc=1, err=self.fail[verb])
            o = self._options(args[4:])
            assert o["--auth-mode"] == "login" and o["--account-name"] == "acct01"
            assert o.get("--only-show-errors") is True
            if verb == "list":
                assert o["--container-name"] == CONTAINER and o["-o"] == "json"
                names = [n for n in sorted(self.blobs) if n.startswith(o["--prefix"])]
                return self._done(args, json.dumps([{"name": n} for n in names]))
            if verb == "download":
                assert o["--container-name"] == CONTAINER
                if o["--name"] not in self.blobs:
                    return self._done(args, rc=1, err="ErrorCode:BlobNotFound")
                Path(o["--file"]).write_bytes(self.blobs[o["--name"]])
                return self._done(args)
            if verb == "upload":
                assert o["--container-name"] == CONTAINER and o.get("--overwrite") is True
                self.blobs[o["--name"]] = Path(o["--file"]).read_bytes()
                return self._done(args)
            if verb == "download-batch":
                assert o["--source"] == CONTAINER
                dest = Path(o["--destination"])
                for name, data in self.blobs.items():
                    if fnmatch.fnmatchcase(name, o["--pattern"]):
                        target = dest / name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(data)
                return self._done(args)
            if verb == "upload-batch":
                assert o["--destination"] == CONTAINER and o.get("--overwrite") is True
                source = Path(o["--source"])
                for path in source.rglob("*"):
                    if path.is_file():
                        rel = path.relative_to(source).as_posix()
                        self.blobs[f"{o['--destination-path']}/{rel}"] = path.read_bytes()
                return self._done(args)
            raise AssertionError(f"unknown storage verb {verb}")
        if args[1] == "vm":
            verb = args[2]
            if verb in self.fail:
                return self._done(args, rc=1, err=self.fail[verb])
            if verb == "get-instance-view":
                view = {
                    "instanceView": {
                        "statuses": [{"code": "ProvisioningState/succeeded"}, {"code": self.power}]
                    }
                }
                return self._done(args, json.dumps(view))
            if verb == "start":
                self.power = "PowerState/running"
                return self._done(args)
            if verb == "deallocate":
                self.power = "PowerState/deallocated"
                return self._done(args)
            if verb == "run-command":
                if self.run_command_hook:
                    self.run_command_hook(self)
                if self.run_command_rc:
                    return self._done(args, rc=self.run_command_rc, err="run-command broke")
                sha = hashlib.sha256(self.blobs.get(self._fixture_name(args), b"")).hexdigest()
                value = {"value": [{"message": self.message.format(sha=sha)}]}
                return self._done(args, json.dumps(value))
        raise AssertionError(f"unknown az call {args}")

    @staticmethod
    def _fixture_name(args):
        script = args[args.index("--scripts") + 1].split()
        return f"{script[1]}/attempt-{script[2]}/fixture.tar.gz"


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "blind"
    (root / "tools").mkdir(parents=True)
    (root / "work").mkdir()
    (root / "ATTEMPTS.md").write_text("| task | attempt |\n", encoding="utf-8")
    runner = tmp_path / "runner"
    (runner / "scripts").mkdir(parents=True)
    az = tmp_path / "az.cmd"
    az.write_text("", encoding="utf-8")
    env_file = root / "tools" / "m4.env"
    env_file.write_text(
        "# configuration\n"
        "M4_STORAGE_ACCOUNT=acct01\n"
        "M4_RESOURCE_GROUP=rg-test\n"
        "\n"
        "M4_VM=vm-test\n"
        "M4_LOCAL_IMAGE=m4-image:frozen\n"
        f"M4_RUNNER_DIR={runner}\n"
        f"M4_AZ={az}\n",
        encoding="utf-8",
    )
    fake = Fake(str(az))

    class Env:
        pass

    e = Env()
    e.root, e.runner, e.az, e.env_file, e.fake = root, runner, str(az), env_file, fake

    def call(*argv):
        return m4.main(list(argv), root=root, env_file=env_file, run=fake, now=lambda: NOW)

    e.call = call
    e.attempt = lambda task, n: root / "work" / task / f"attempt-{n}"
    return e


CONTROL_DICT = """FoamFile { version 2.0; class dictionary; object controlDict; }
// application pisoFoam;
application     {solver};
startFrom startTime;
endTime 1;
"""


def write_fixture(e, task="cavity-re100", n=1, *, solver="icoFoam", fixture_json=None):
    fixture = e.attempt(task, n) / "fixture"
    for d in ("case/0", "case/constant", "case/system"):
        (fixture / d).mkdir(parents=True, exist_ok=True)
    for name in ("geometry.py", "mesh.py", "post.py"):
        (fixture / name).write_text(f"# {name}\n", encoding="utf-8")
    (fixture / "case" / "system" / "controlDict").write_text(
        CONTROL_DICT.replace("{solver}", solver), encoding="utf-8"
    )
    (fixture / "case" / "0" / "U").write_text("internalField uniform (0 0 0);\n", "utf-8")
    data = fixture_json or {
        "expected_bbox": [0, 0, 0, 1, 1, 0.1],
        "time_dependence": "steady",
        "periodic_outputs": False,
    }
    (fixture / "fixture.json").write_text(json.dumps(data), encoding="utf-8")
    pycache = fixture / "__pycache__"
    pycache.mkdir(exist_ok=True)
    (pycache / "geometry.cpython-312.pyc").write_bytes(b"\0")
    return fixture


def output(capsys):
    captured = capsys.readouterr()
    return captured.out + captured.err


# --- arguments and configuration -----------------------------------------------------------


@pytest.mark.parametrize(
    "argv",
    [
        ["submit", "unknown-task", "1"],
        ["submit", "cavity-re100", "4"],
        ["submit", "cavity-re100", "0"],
        ["submit", "cavity-re100", "x"],
        ["submit", "cavity-re100", "1", "--n-procs", "5"],
        ["submit", "cavity-re100", "1", "--n-procs", "0"],
        ["local", "cavity-re100", "1", "--n-procs", "2"],
        ["local", "cavity-re100", "1", "--until", "solve"],
        ["submit", "cavity-re100", "1", "--until", "mesh"],
        ["solve", "cavity-re100", "1"],
        ["status", "../cavity-re100", "1"],
        [],
    ],
)
def test_arguments_are_checked(env, argv, capsys):
    assert env.call(*argv) == 2
    assert env.fake.calls == []


@pytest.mark.parametrize(
    ("line", "replacement"),
    [
        ("M4_STORAGE_ACCOUNT=acct01", "M4_STORAGE_ACCOUNT=Acct-01"),
        ("M4_STORAGE_ACCOUNT=acct01", ""),
        ("M4_RESOURCE_GROUP=rg-test", "M4_RESOURCE_GROUP=rg test;x"),
        ("M4_VM=vm-test", "M4_VM=-vm"),
        ("M4_LOCAL_IMAGE=m4-image:frozen", "M4_LOCAL_IMAGE=Image --privileged"),
        ("M4_VM=vm-test", "M4_VM=vm-test\nM4_TASKS=good-id,Bad_Id"),
        ("M4_VM=vm-test", "M4_VM=vm-test\nthis line has no equals sign"),
    ],
)
def test_configuration_is_checked(env, line, replacement, capsys):
    text = env.env_file.read_text(encoding="utf-8")
    env.env_file.write_text(text.replace(line, replacement), encoding="utf-8")
    assert env.call("status", "cavity-re100", "1") == 2
    assert env.fake.calls == []


def test_configuration_needs_an_existing_runner_dir(env, tmp_path, capsys):
    text = env.env_file.read_text(encoding="utf-8")
    env.env_file.write_text(
        text.replace(str(env.runner), str(tmp_path / "missing")), encoding="utf-8"
    )
    assert env.call("status", "cavity-re100", "1") == 2


def test_missing_configuration_file_is_a_usage_error(env, capsys):
    env.env_file.unlink()
    assert env.call("status", "cavity-re100", "1") == 2
    assert "m4.env" in output(capsys)


def test_configured_task_list_replaces_the_default(env, capsys):
    text = env.env_file.read_text(encoding="utf-8")
    env.env_file.write_text(text + "M4_TASKS=smoke-one\n", encoding="utf-8")
    assert env.call("status", "cavity-re100", "1") == 2
    assert env.call("status", "smoke-one", "1") == 1  # valid, not started
    assert "not started" in output(capsys)


def test_az_is_found_on_path_or_at_the_default_install(env, monkeypatch, tmp_path):
    monkeypatch.setattr(m4.shutil, "which", lambda name: "/usr/bin/az" if name == "az" else None)
    assert m4.find_az({}) == "/usr/bin/az"
    assert m4.find_az({"M4_AZ": env.az}) == env.az
    monkeypatch.setattr(m4.shutil, "which", lambda name: None)
    default = tmp_path / "default-az.cmd"
    default.write_text("", encoding="utf-8")
    monkeypatch.setattr(m4, "AZ_DEFAULT", str(default))
    assert m4.find_az({}) == str(default)
    monkeypatch.setattr(m4, "AZ_DEFAULT", str(tmp_path / "absent.cmd"))
    with pytest.raises(m4.UsageError):
        m4.find_az({})


# --- the text of the helper -----------------------------------------------------------------


def test_m4_holds_no_forbidden_string():
    forbidden = load("m4_forbidden_strings", FORBIDDEN).FORBIDDEN_STRINGS
    text = SCRIPT.read_text(encoding="utf-8")
    for needle in forbidden:
        assert needle not in text, needle
    assert "forbidden_strings" not in text
    assert '"runs"' not in text and "'runs'" not in text


def test_m4_uses_only_the_standard_library():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "cfdagent" not in text.split('"""', 2)[2]  # no import of the package
    for line in text.splitlines():
        if line.startswith(("import ", "from ")):
            module = line.split()[1].split(".")[0]
            assert module in sys.stdlib_module_names or module == "__future__", line
    assert "shell=True" not in text


# --- fixture validation and local checks ----------------------------------------------------


def test_local_mounts_only_the_attempt_and_the_runner(env, capsys):
    write_fixture(env)
    assert env.call("local", "cavity-re100", "1") == 0
    [docker] = env.fake.docker_calls()
    assert env.fake.calls == [docker]  # no az call
    assert env.fake.captures == [False]
    assert docker[:3] == ["docker", "run", "--rm"]
    assert docker[docker.index("--network") + 1] == "none"
    mounts = [docker[i + 1] for i, a in enumerate(docker) if a in ("-v", "--volume")]
    attempt = env.attempt("cavity-re100", 1)
    assert mounts == [f"{attempt}:/attempt", f"{env.runner}:/runner:ro"]
    assert not any(a.startswith(("--mount", "--volume", "--privileged")) for a in docker)
    for flag in ("--cap-drop", "--security-opt"):
        assert flag in docker


def test_local_passes_gate_and_until(env, capsys):
    write_fixture(env)
    (env.attempt("cavity-re100", 1) / "local" / "old").mkdir(parents=True)
    assert env.call("local", "cavity-re100", "1") == 0
    assert not (env.attempt("cavity-re100", 1) / "local").exists()
    assert env.call("local", "cavity-re100", "1", "--until", "trial") == 0
    mesh, trial = env.fake.docker_calls()
    attempt = env.attempt("cavity-re100", 1)
    assert mesh == [
        "docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-v", f"{attempt}:/attempt", "-v", f"{env.runner}:/runner:ro", "-w", "/attempt",
        "m4-image:frozen", "python", "/runner/scripts/calibration_steps.py", "/attempt/fixture",
        "--keep", "/attempt/local", "--gate", "--until", "mesh",
    ]  # fmt: skip
    assert trial[-2:] == ["--until", "trial"]
    assert "--gate" in trial


def test_local_returns_one_when_docker_fails(env, capsys):
    write_fixture(env)
    env.fake.docker_rc = 3
    assert env.call("local", "cavity-re100", "1") == 1


def test_local_refuses_an_invalid_fixture_before_docker(env, capsys):
    fixture = write_fixture(env)
    (fixture / "mesh.py").unlink()
    assert env.call("local", "cavity-re100", "1") == 1
    assert env.fake.calls == []
    assert "mesh.py" in output(capsys)


def _break_bbox(fixture):
    data = json.loads((fixture / "fixture.json").read_text())
    data["expected_bbox"] = [0, 0, 0, 1, -1, 0.1]
    (fixture / "fixture.json").write_text(json.dumps(data))


def _set(key, value):
    def change(fixture):
        data = json.loads((fixture / "fixture.json").read_text())
        if value is None:
            data.pop(key)
        else:
            data[key] = value
        (fixture / "fixture.json").write_text(json.dumps(data))

    return change


def _write(rel, text):
    def change(fixture):
        (fixture / rel).parent.mkdir(parents=True, exist_ok=True)
        (fixture / rel).write_text(text, encoding="utf-8")

    return change


def _remove(rel):
    def change(fixture):
        target = fixture / rel
        if target.is_dir():
            import shutil

            shutil.rmtree(target)
        else:
            target.unlink()

    return change


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (_break_bbox, "expected_bbox"),
        (_set("expected_bbox", [0, 0, 0, 1, 1]), "expected_bbox"),
        (_set("expected_bbox", [0, 0, 0, 1, 1, "x"]), "expected_bbox"),
        (_set("expected_bbox", None), "expected_bbox"),
        (_set("time_dependence", "unsteady"), "time_dependence"),
        (_set("time_dependence", None), "time_dependence"),
        (_set("periodic_outputs", "no"), "periodic_outputs"),
        (_set("dimensionality", "1D"), "dimensionality"),
        (_write("fixture.json", "[1, 2]"), "fixture.json"),
        (_write("fixture.json", "{not json"), "fixture.json"),
        (_remove("post.py"), "post.py"),
        (_remove("case/constant"), "constant"),
        (_remove("case/system/controlDict"), "controlDict"),
        (_write("case/system/controlDict", "application interFoam;\n"), "interFoam"),
        (_write("case/system/controlDict", "endTime 1;\n"), "application"),
        (_write("case/system/fvSchemes", "#codeStream { code #{ #}; }\n"), "#codeStream"),
        (_write("case/system/setup", 'x #calc "1+2";\n'), "#calc"),
        (_write("case/system/fvOptions", "a { libs (); systemCall x; }\n"), "systemCall"),
        (_write("case/0/p", "inlet { type codedFixedValue; }\n"), "coded"),
        (
            _write("case/system/decomposeParDict", "numberOfSubdomains 2;\nmethod scotch;\n"),
            "numberOfSubdomains",
        ),
    ],
)
def test_submit_refuses_a_fixture_that_fails_validation(env, change, words, capsys):
    change(write_fixture(env))
    assert env.call("submit", "cavity-re100", "1") == 1
    assert env.fake.calls == []  # nothing reached Azure: no attempt used
    assert words in output(capsys)


def test_validation_lists_every_failure(env, capsys):
    fixture = write_fixture(env)
    (fixture / "geometry.py").unlink()
    _set("time_dependence", "sometimes")(fixture)
    assert env.call("submit", "cavity-re100", "1") == 1
    text = output(capsys)
    assert "geometry.py" in text and "time_dependence" in text


def test_validation_accepts_a_matching_decompose_dict(env, capsys):
    fixture = write_fixture(env)
    _write("case/system/decomposeParDict", "numberOfSubdomains 4;\nmethod scotch;\n")(fixture)
    assert m4.validate_fixture(fixture, n_procs=4) == []
    assert m4.validate_fixture(fixture) == []  # local does not check the rank count
    assert m4.validate_fixture(fixture, n_procs=2) != []


def test_validation_refuses_a_symlink(env, tmp_path):
    fixture = write_fixture(env)
    outside = tmp_path / "outside.txt"
    outside.write_text("x", encoding="utf-8")
    try:
        os.symlink(outside, fixture / "case" / "0" / "link")
    except OSError:
        pytest.skip("this system does not allow symlinks")
    assert any("symlink" in p for p in m4.validate_fixture(fixture))


# --- submit ---------------------------------------------------------------------------------


def test_submit_starts_the_vm_and_uploads_the_fixture(env, capsys):
    write_fixture(env, "cavity-re100", 2)
    assert env.call("submit", "cavity-re100", "2", "--n-procs", "4") == 0
    blob = env.fake.blobs["cavity-re100/attempt-2/fixture.tar.gz"]
    sha = hashlib.sha256(blob).hexdigest()
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        names = tar.getnames()
    assert "fixture/fixture.json" in names and "fixture/case/system/controlDict" in names
    assert all(n == "fixture" or n.startswith("fixture/") for n in names)
    assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)
    assert len(env.fake.az_calls("vm", "start")) == 1
    [invoke] = env.fake.az_calls("vm", "run-command")
    assert invoke == [
        env.az, "vm", "run-command", "invoke", "-g", "rg-test", "-n", "vm-test",
        "--command-id", "RunShellScript",
        "--scripts", "/opt/m4-runner/bin/m4_compute.sh cavity-re100 2 4", "-o", "json",
    ]  # fmt: skip
    text = output(capsys)
    assert "started" in text and sha in text and "status" in text


def test_submit_does_not_start_a_running_vm(env, capsys):
    write_fixture(env)
    env.fake.power = "PowerState/running"
    assert env.call("submit", "cavity-re100", "1") == 0
    assert env.fake.az_calls("vm", "start") == []


def test_attempt_counts_only_started_computations(env, capsys):
    write_fixture(env, "cavity-re100", 1)
    write_fixture(env, "cavity-re100", 2)
    env.fake.put("cavity-re100/attempt-1/fixture.tar.gz", b"upload that never started")
    env.fake.put("cavity-re100/attempt-3/fixture.tar.gz", b"upload that never started")
    env.fake.put("cavity-re100/attempt-2/fixture.tar.gz", b"x")
    env.fake.put("cavity-re100/attempt-2/status.json", status("finished"))
    assert env.call("submit", "cavity-re100", "2") == 1
    assert "attempt 2 already started" in output(capsys)
    assert env.fake.az_calls("storage", "blob", "upload") == []
    assert env.call("submit", "cavity-re100", "1") == 0  # the lone upload did not use it


def test_submit_refuses_a_fourth_computation(env, capsys):
    write_fixture(env, "cavity-re100", 3)
    for n in (1, 2, 3):
        env.fake.put(f"cavity-re100/attempt-{n}/status.json", status("finished"))
    assert env.call("submit", "cavity-re100", "3") == 1
    assert "three computations used" in output(capsys)
    assert env.call("submit", "cavity-re100", "4") == 2
    assert env.fake.az_calls("storage", "blob", "upload") == []
    assert env.fake.az_calls("vm", "run-command") == []


def test_submit_refuses_while_another_computation_runs(env, capsys):
    write_fixture(env, "cavity-re100", 1)
    env.fake.put("pipe-re500/attempt-2/status.json", status("started", age=timedelta(minutes=30)))
    assert env.call("submit", "cavity-re100", "1") == 1
    assert "another computation is running: pipe-re500 attempt 2" in output(capsys)
    assert env.fake.az_calls("storage", "blob", "upload") == []
    # a start older than two hours is stale: it no longer blocks
    env.fake.put("pipe-re500/attempt-2/status.json", status("started", age=timedelta(hours=3)))
    assert env.call("submit", "cavity-re100", "1") == 0


@pytest.mark.parametrize(("wall", "allowed"), [(36720, True), (36721, False)])
def test_budget_guard_counts_stale_and_idle_time_and_reserves_for_unstarted_tasks(
    env, wall, allowed, capsys
):
    # used: (wall + 600) deallocated + (3000 + 600 + 1800 idle) + 4200 stale = wall + 10200
    # reserve: 4200 + 4 unstarted other tasks x 4320 = 21480; limit 19 h = 68400
    env.fake.put("cavity-re100/attempt-1/status.json", status("finished", wall=wall))
    env.fake.put(
        "cavity-re100/attempt-1/fetch.json", {"fetched_utc": utc(timedelta(0)), "deallocated": True}
    )
    env.fake.put("cavity-re100/attempt-2/status.json", status("too_large", wall=3000))
    env.fake.put(
        "cavity-re100/attempt-2/fetch.json",
        {"fetched_utc": utc(timedelta(0)), "deallocated": False},
    )
    env.fake.put("pipe-re500/attempt-1/status.json", status("started", age=timedelta(hours=3)))
    write_fixture(env, "cavity-re1000", 1)
    result = env.call("submit", "cavity-re1000", "1")
    text = output(capsys)
    if allowed:
        assert result == 0
    else:
        assert result == 1
        assert "ask the owner" in text
        assert "19" in text
        assert env.fake.az_calls("storage", "blob", "upload") == []


def test_budget_guard_reads_the_records_strictly(env):
    env.fake.put("cavity-re100/attempt-1/status.json", status("finished", wall=100))
    env.fake.put("cavity-re100/attempt-1/extra/attempt-2/status.json", status("started"))
    env.fake.put("Bad_Task/attempt-1/status.json", status("started"))
    ctx = m4.Context(
        root=env.root,
        config=m4.load_config(env.env_file),
        run=env.fake,
        now=lambda: NOW,
    )
    records = m4.read_records(ctx)
    assert set(records) == {("cavity-re100", 1)}
    assert records[("cavity-re100", 1)]["status"]["wall_seconds"] == 100


def test_submit_reports_an_unstarted_attempt_as_not_used(env, capsys):
    write_fixture(env)
    env.fake.message = "Enable succeeded: \n[stdout]\nM4_REFUSED fixture is not valid\n[stderr]\n"
    assert env.call("submit", "cavity-re100", "1") == 1
    text = output(capsys)
    assert "fixture is not valid" in text
    assert "not started: this attempt is not used" in text


def test_submit_reports_a_started_failure_as_used(env, capsys):
    write_fixture(env)
    env.fake.message = "Enable succeeded: \n[stdout]\nM4_FAILED container did not start\n"

    def vm_writes_status(fake):
        fake.put("cavity-re100/attempt-1/status.json", status("started", age=timedelta(0)))

    env.fake.run_command_hook = vm_writes_status
    assert env.call("submit", "cavity-re100", "1") == 1
    text = output(capsys)
    assert "container did not start" in text
    assert "status.json exists: this attempt counts" in text


def test_submit_reports_an_az_failure(env, capsys):
    write_fixture(env)
    env.fake.fail["upload"] = "AuthorizationPermissionMismatch"
    assert env.call("submit", "cavity-re100", "1") == 1
    assert "AuthorizationPermissionMismatch" in output(capsys)
    assert env.fake.az_calls("vm", "run-command") == []


def test_submit_checks_the_attempt_after_a_run_command_failure(env, capsys):
    write_fixture(env)
    env.fake.run_command_rc = 1
    assert env.call("submit", "cavity-re100", "1") == 1
    text = output(capsys)
    assert "run-command broke" in text
    assert "not started: this attempt is not used" in text
    # The VM side may still be starting the computation: leave the VM to its idle shutdown.
    assert env.fake.az_calls("vm", "deallocate") == []


# --- status ---------------------------------------------------------------------------------


def test_status_of_an_unstarted_attempt(env, capsys):
    assert env.call("status", "cavity-re100", "1") == 1
    assert "not started" in output(capsys)
    env.fake.put("cavity-re100/attempt-1/fixture.tar.gz", b"x")
    assert env.call("status", "cavity-re100", "1") == 1
    assert "uploaded, not started" in output(capsys)


def test_status_prints_a_finished_record(env, capsys):
    env.fake.put(
        "cavity-re100/attempt-1/status.json", status("finished", wall=321, quantities="ab" * 32)
    )
    assert env.call("status", "cavity-re100", "1") == 0
    text = output(capsys)
    assert "finished" in text and "321" in text and "ab" * 32 in text and "1234" in text


def test_status_reports_a_stale_start(env, capsys):
    env.fake.put("cavity-re100/attempt-1/status.json", status("started", age=timedelta(hours=3.5)))
    assert env.call("status", "cavity-re100", "1") == 0
    text = output(capsys)
    assert "started, no result after 3.5 h" in text
    assert "counts as used" in text and "tell the owner" in text


def test_status_of_a_fresh_start_is_not_stale(env, capsys):
    env.fake.put("cavity-re100/attempt-1/status.json", status("started", age=timedelta(hours=1)))
    assert env.call("status", "cavity-re100", "1") == 0
    assert "no result after" not in output(capsys)


# --- fetch ----------------------------------------------------------------------------------


def result_tarball(quantities=b'{"q": 1.0}'):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in (
            ("work/quantities.json", quantities),
            ("work/case/system/controlDict", b"application icoFoam;\n"),
        ):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def put_finished(fake, task="cavity-re100", n=1, quantities=None, data=b'{"q": 1.0}'):
    sha = hashlib.sha256(data).hexdigest() if quantities is None else quantities
    fake.put(f"{task}/attempt-{n}/status.json", status("finished", quantities=sha))
    fake.put(f"{task}/attempt-{n}/result.tar.gz", result_tarball(data))
    fake.put(f"{task}/attempt-{n}/report.txt", b"result: not scored\n")


def test_fetch_unpacks_a_finished_result_and_deallocates(env, capsys):
    put_finished(env.fake)
    result = env.attempt("cavity-re100", 1) / "result"
    (result / "stale").mkdir(parents=True)
    assert env.call("fetch", "cavity-re100", "1") == 0
    assert (result / "work" / "quantities.json").read_bytes() == b'{"q": 1.0}'
    assert (result / "work" / "case" / "system" / "controlDict").exists()
    assert (result / "report.txt").exists() and (result / "status.json").exists()
    assert not (result / "result.tar.gz").exists() and not (result / "stale").exists()
    assert len(env.fake.az_calls("vm", "deallocate")) == 1
    [dealloc] = env.fake.az_calls("vm", "deallocate")
    assert dealloc == [env.az, "vm", "deallocate", "-g", "rg-test", "-n", "vm-test",
                       "--no-wait", "-o", "none"]  # fmt: skip
    record = json.loads(env.fake.blobs["cavity-re100/attempt-1/fetch.json"])
    assert record == {"fetched_utc": "2026-12-03T12:00:00Z", "deallocated": True}
    assert "report.txt" in output(capsys)


def test_fetch_rejects_a_quantities_hash_mismatch(env, capsys):
    put_finished(env.fake, quantities="0" * 64)
    assert env.call("fetch", "cavity-re100", "1") == 1
    assert "mismatch" in output(capsys)


def test_fetch_reports_too_large(env, capsys):
    env.fake.put("cavity-re100/attempt-1/status.json", status("too_large"))
    env.fake.put("cavity-re100/attempt-1/report.txt", b"packed result too large\n")
    assert env.call("fetch", "cavity-re100", "1") == 0
    result = env.attempt("cavity-re100", 1) / "result"
    assert (result / "report.txt").exists() and (result / "status.json").exists()
    text = output(capsys)
    assert "2 GB" in text and "stays on the VM" in text
    assert (result / "report.txt").read_bytes() == b"packed result too large\n"
    assert not any("result.tar.gz" in " ".join(c) for c in env.fake.calls)
    assert json.loads(env.fake.blobs["cavity-re100/attempt-1/fetch.json"])["deallocated"] is True


def test_fetch_deallocates_only_when_nothing_runs(env, capsys):
    put_finished(env.fake)
    env.fake.put("pipe-re500/attempt-1/status.json", status("started", age=timedelta(minutes=20)))
    assert env.call("fetch", "cavity-re100", "1") == 0
    assert env.fake.az_calls("vm", "deallocate") == []
    record = json.loads(env.fake.blobs["cavity-re100/attempt-1/fetch.json"])
    assert record["deallocated"] is False
    # a stale start does not keep the VM on
    env.fake.put("pipe-re500/attempt-1/status.json", status("started", age=timedelta(hours=5)))
    assert env.call("fetch", "cavity-re100", "1") == 0
    assert len(env.fake.az_calls("vm", "deallocate")) == 1
    assert json.loads(env.fake.blobs["cavity-re100/attempt-1/fetch.json"])["deallocated"] is True


def test_fetch_of_a_running_computation_waits(env, capsys):
    env.fake.put("cavity-re100/attempt-1/status.json", status("started", age=timedelta(minutes=5)))
    assert env.call("fetch", "cavity-re100", "1") == 1
    assert "still running" in output(capsys)
    assert env.fake.az_calls("vm", "deallocate") == []
    assert "cavity-re100/attempt-1/fetch.json" not in env.fake.blobs


def test_fetch_of_an_unstarted_attempt(env, capsys):
    assert env.call("fetch", "cavity-re100", "1") == 1
    assert "not started" in output(capsys)
    assert env.fake.az_calls("vm", "deallocate") == []


# --- post -----------------------------------------------------------------------------------


def test_post_reruns_post_py_and_logs_the_hash(env, capsys):
    attempt = env.attempt("cavity-re100", 1)
    write_fixture(env)
    (attempt / "result" / "work" / "case").mkdir(parents=True)
    (attempt / "result" / "status.json").write_text(
        json.dumps(status("finished", quantities="c" * 64))
    )
    (attempt / "post").mkdir()
    (attempt / "post" / "quantities.json").write_text("old")
    new = b'{"q": 2.0}'

    def docker_writes(args):
        assert not (attempt / "post" / "quantities.json").exists()
        (attempt / "post" / "quantities.json").write_bytes(new)

    env.fake.docker_hook = docker_writes
    assert env.call("post", "cavity-re100", "1") == 0
    [docker] = env.fake.docker_calls()
    assert env.fake.calls == [docker] and env.fake.captures == [False]
    assert docker == [
        "docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-e", "PYTHONPATH=/runner/src",
        "-v", f"{attempt}:/attempt", "-v", f"{env.runner}:/runner:ro",
        "-w", "/attempt/result/work", "m4-image:frozen",
        "python", "/attempt/fixture/post.py", "/attempt/result/work/case",
        "/attempt/post/quantities.json",
    ]  # fmt: skip
    [line] = (attempt / "post" / "post_fixes.jsonl").read_text().splitlines()
    entry = json.loads(line)
    sha = hashlib.sha256(new).hexdigest()
    post_sha = hashlib.sha256((attempt / "fixture" / "post.py").read_bytes()).hexdigest()
    assert entry == {
        "utc": "2026-12-03T12:00:00Z",
        "post_py_sha256": post_sha,
        "quantities_sha256": sha,
        "original_quantities_sha256": "c" * 64,
    }
    text = output(capsys)
    assert sha in text and "ATTEMPTS.md" in text


def test_post_needs_a_fetched_case(env, capsys):
    write_fixture(env)
    assert env.call("post", "cavity-re100", "1") == 1
    assert env.fake.calls == []


def test_post_without_output_logs_nothing(env, capsys):
    attempt = env.attempt("cavity-re100", 1)
    write_fixture(env)
    (attempt / "result" / "work" / "case").mkdir(parents=True)
    env.fake.docker_rc = 1
    assert env.call("post", "cavity-re100", "1") == 1
    assert not (attempt / "post" / "post_fixes.jsonl").exists()


# --- archive --------------------------------------------------------------------------------


def test_archive_uploads_the_analysis_without_result_and_local(env, capsys):
    attempt = env.attempt("cavity-re100", 1)
    write_fixture(env)
    (attempt / "analysis").mkdir()
    (attempt / "analysis" / "analysis.md").write_text("checks", encoding="utf-8")
    (attempt / "result" / "work").mkdir(parents=True)
    (attempt / "result" / "work" / "big.dat").write_text("x", encoding="utf-8")
    (attempt / "local").mkdir()
    (attempt / "local" / "mesh.msh").write_text("x", encoding="utf-8")
    (attempt.parent / "comparison.md").write_text("after declaration", encoding="utf-8")
    assert env.call("archive", "cavity-re100", "1") == 0
    [batch] = env.fake.az_calls("storage", "blob", "upload-batch")
    assert batch[batch.index("--destination-path") + 1] == "cavity-re100/attempt-1/analysis"
    names = {n for n in env.fake.blobs if n.startswith("cavity-re100/attempt-1/analysis/")}
    prefix = "cavity-re100/attempt-1/analysis/"
    assert prefix + "analysis/analysis.md" in names
    assert prefix + "fixture/fixture.json" in names
    assert prefix + "_task/comparison.md" in names
    assert prefix + "ATTEMPTS.md" in names
    assert not any("/result/" in n or "/local/" in n or "__pycache__" in n for n in names)
    assert "analysis/analysis.md" in output(capsys)


# --- the container rule ---------------------------------------------------------------------

CONTAINER_FLAG = {
    "list": "--container-name",
    "download": "--container-name",
    "upload": "--container-name",
    "download-batch": "--source",
    "upload-batch": "--destination",
}


def test_no_command_names_the_runs_container(env, capsys):
    attempt = env.attempt("cavity-re100", 1)
    write_fixture(env)
    env.fake.put("pipe-re500/attempt-1/status.json", status("finished"))
    assert env.call("local", "cavity-re100", "1") == 0
    env.fake.message = "Enable succeeded: \n[stdout]\nM4_REFUSED busy\n"
    assert env.call("submit", "cavity-re100", "1") == 1
    env.fake.message = "Enable succeeded: \n[stdout]\nM4_STARTED fixture_sha256={sha}\n"
    assert env.call("submit", "cavity-re100", "1") == 0
    assert env.call("status", "cavity-re100", "1") == 1  # the fake VM wrote nothing
    put_finished(env.fake)
    assert env.call("status", "cavity-re100", "1") == 0
    assert env.call("fetch", "cavity-re100", "1") == 0
    env.fake.docker_hook = lambda args: (attempt / "post" / "quantities.json").write_text("{}")
    assert env.call("post", "cavity-re100", "1") == 0
    assert env.call("archive", "cavity-re100", "1") == 0
    seen = set()
    for call in env.fake.calls:
        assert "runs" not in call, call
        assert not any(a.startswith("runs/") or a.endswith(" runs") for a in call), call
        if call[1:3] == ["storage", "blob"]:
            flag = CONTAINER_FLAG[call[3]]
            assert call[call.index(flag) + 1] == CONTAINER, call
            seen.add(call[3])
    assert seen == set(CONTAINER_FLAG)


# --- tutorials ------------------------------------------------------------------------------

TUTORIAL_SCRIPT = (
    'cd "$FOAM_TUTORIALS" && if [ -d "$1" ]; then find "$1" -maxdepth 2 | sort; '
    'else cat -- "$1"; fi'
)


@pytest.mark.parametrize(
    "path",
    ["../x", "/etc/passwd", "-x", "a/../../b", "..", "a/..", "a//b", "a/", "a b", "a;b", "$HOME"],
)
def test_tutorials_reads_only_inside_the_tutorials_directory(env, path, capsys):
    assert env.call("tutorials", path) == 2
    assert env.fake.calls == []


def test_tutorials_passes_the_path_as_an_argument(env, capsys):
    assert env.call("tutorials", "incompressible/simpleFoam/x.y_z+1/system") == 0
    assert env.call("tutorials") == 0
    with_path, listing = env.fake.docker_calls()
    assert env.fake.captures == [False, False]
    base = [
        "docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "m4-image:frozen", "sh", "-c", TUTORIAL_SCRIPT,
        "sh",
    ]  # fmt: skip
    assert with_path == [*base, "incompressible/simpleFoam/x.y_z+1/system"]
    assert listing == [*base, "."]
    for call in (with_path, listing):
        assert "-v" not in call and "--volume" not in call and "--mount" not in call
        assert not any(a.startswith(("-v", "--mount")) for a in call)


def test_tutorials_returns_one_when_docker_fails(env, capsys):
    env.fake.docker_rc = 1
    assert env.call("tutorials", "missing") == 1


def test_submit_releases_the_vm_when_nothing_started(env, capsys):
    write_fixture(env)
    env.fake.message = "Enable succeeded: \n[stdout]\nM4_REFUSED another computation is running\n"
    assert env.call("submit", "cavity-re100", "1") == 1
    assert "not started: this attempt is not used" in output(capsys)
    assert len(env.fake.az_calls("vm", "deallocate")) == 1


def test_fetch_of_a_finished_run_without_a_result_keeps_the_report(env, capsys):
    record = status("finished")
    record["packed_bytes"] = None
    env.fake.put("cavity-re100/attempt-1/status.json", record)
    env.fake.put("cavity-re100/attempt-1/report.txt", b"the steps failed\n")
    assert env.call("fetch", "cavity-re100", "1") == 0
    result = env.attempt("cavity-re100", 1) / "result"
    assert (result / "report.txt").read_bytes() == b"the steps failed\n"
    assert "no result.tar.gz" in output(capsys)


def test_fetch_of_a_broken_result_archive_is_a_one_line_refusal(env, capsys):
    put_finished(env.fake)
    env.fake.put("cavity-re100/attempt-1/result.tar.gz", b"not a tarball")
    assert env.call("fetch", "cavity-re100", "1") == 1
    err = capsys.readouterr().err
    assert "result.tar.gz" in err and "Traceback" not in err
    assert json.loads(env.fake.blobs["cavity-re100/attempt-1/fetch.json"])["deallocated"] is True
