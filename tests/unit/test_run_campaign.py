"""scripts/run_campaign.py: the repeat guard, the budget stop, the run record and the exit codes.

No model, no Docker and no real benchmark: the command line is replaced by a fake ``run`` that
writes the run record a real run would leave, and the registry is a temporary ``benchmarks/``.
"""

import importlib.util
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from cfdagent import cli, orchestrator
from cfdagent.record import RunRecord, write_record
from cfdagent.rundir import RunDir

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "run_campaign.py"


def load():
    spec = importlib.util.spec_from_file_location("run_campaign", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_campaign"] = module
    spec.loader.exec_module(module)
    return module


rc = load()

NOW = datetime(2026, 12, 1, 8, 0, 0, tzinfo=UTC)
ALPHA, BETA, GAMMA = "bench-alpha", "bench-beta", "bench-gamma"
TITLES = {ALPHA: "# Heated plate flow", BETA: "# Channel with a step", GAMMA: "# Jet on a wall"}
HIDDEN = "gen-hidden"  # a stand-in for a generality task
ENV = (
    "CFDAGENT_LLM_ENDPOINT",
    "CFDAGENT_STORAGE_ACCOUNT_URL",
    "CFDAGENT_IMAGE",
    "CFDAGENT_COMMIT",
)
END_KEYS = {
    "event",
    "benchmark",
    "run_id",
    "exit_code",
    "status",
    "failed_stage",
    "failure_reason",
    "cost_usd",
    "tokens_in",
    "tokens_in_cached",
    "tokens_out",
    "spend_usd",
}


def write_benchmark(base: Path, name: str, title: str) -> None:
    directory = base / name
    (directory / "reference").mkdir(parents=True)
    (directory / "reference" / "ref.csv").write_text("x,value\n0.0,0.0\n1.0,1.0\n", "utf-8")
    (directory / "task.md").write_text(f"{title}\n\nCompute the profile.\n", encoding="utf-8")
    (directory / "benchmark.toml").write_text(
        f'id = "{name}"\nfamily = "demo"\ntask_file = "task.md"\ncitation = "Demo (1999)"\n\n'
        '[[criteria]]\nquantity = "profile_q"\nkind = "profile"\nmetric = "max_abs_error"\n'
        'threshold = 0.05\nreference_file = "reference/ref.csv"\n',
        encoding="utf-8",
    )


@pytest.fixture(autouse=True)
def campaign_dir(tmp_path, monkeypatch) -> Path:
    """The working directory of the campaign: its own ``benchmarks/`` and a full environment."""
    for name, title in TITLES.items():
        write_benchmark(tmp_path / "benchmarks", name, title)
    write_benchmark(tmp_path / "benchmarks" / "generality", HIDDEN, "# A hidden task")
    monkeypatch.chdir(tmp_path)
    for name in ENV:
        monkeypatch.setenv(name, "set")
    return tmp_path


@pytest.fixture
def runs_root(campaign_dir) -> Path:
    path = campaign_dir / "runs"
    path.mkdir()
    return path


@pytest.fixture
def log(campaign_dir) -> Path:
    return campaign_dir / "campaign.jsonl"


class Ticker:
    def __init__(self):
        self.moment = NOW

    def __call__(self):
        self.moment += timedelta(seconds=1)
        return self.moment


def make_plan(benchmarks=(ALPHA,), **changes):
    data = {
        "llm_budget_usd": 50,
        "max_cost_usd": 10,
        "wall_clock_min": 240,
        "run_args": [],
        "benchmarks": list(benchmarks),
    }
    data.update(changes)
    return rc.CampaignPlan.model_validate(data)


def outcome(exit_code=0, record="completed", cost=3.0, reason=None):
    """What one fake run does: ``record`` is a run status, "unreadable" or None (no directory)."""
    return {"exit_code": exit_code, "record": record, "cost": cost, "reason": reason}


def value_after(argv, flag):
    return argv[argv.index(flag) + 1]


class FakeRun:
    """Stands in for ``python -m cfdagent run``: leaves a run directory and returns a code."""

    def __init__(self, runs_root: Path, *outcomes, before=None):
        self.runs_root = runs_root
        self.outcomes = list(outcomes) or [outcome()]
        self.before = before
        self.calls: list[list[str]] = []

    @property
    def benchmarks(self):
        return [value_after(argv, "--benchmark") for argv in self.calls]

    def __call__(self, argv):
        self.calls.append(list(argv))
        if self.before is not None:
            self.before(argv)
        planned = self.outcomes[min(len(self.calls), len(self.outcomes)) - 1]
        run_id = value_after(argv, "--run-id")
        kind = planned["record"]
        if kind is not None:
            directory = self.runs_root / run_id
            directory.mkdir()
            if kind == "unreadable":
                (directory / "run_record.json").write_text("{not json", encoding="utf-8")
            else:
                write_record(RunDir(directory), make_record(run_id, kind, planned))
        return planned["exit_code"]


def make_record(run_id, status, planned):
    fields = {
        "run_id": run_id,
        "task_set": "development",
        "benchmark_id": "whatever",
        "task_sha256": "a" * 64,
        "started_at": NOW,
        "status": status,
        "cfdagent_version": "0.3.0",
        "cost_usd": planned["cost"],
        "tokens_in": 1000,
        "tokens_in_cached": 900,
        "tokens_out": 100,
        "failure_reason": planned["reason"],
        "failed_stage": "mesh" if planned["reason"] else None,
    }
    if status != "running":
        fields["finished_at"] = NOW
    return RunRecord(**fields)


def campaign(plan, fake, runs_root, log, now=None):
    return rc.run_campaign(plan, fake, runs_root, log, now or Ticker())


def lines_of(log: Path) -> list[dict]:
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line]


def of_event(log: Path, event: str) -> list[dict]:
    return [line for line in lines_of(log) if line["event"] == event]


def write_log(log: Path, *lines: dict) -> None:
    log.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")


def start_line(benchmark, run_id, cap=10.0):
    return {"event": "start", "benchmark": benchmark, "run_id": run_id, "cap_usd": cap}


def end_line(benchmark, run_id, cost=3.0, exit_code=0):
    return {
        "event": "end",
        "benchmark": benchmark,
        "run_id": run_id,
        "exit_code": exit_code,
        "status": "completed",
        "failed_stage": None,
        "failure_reason": None,
        "cost_usd": cost,
        "tokens_in": 1,
        "tokens_in_cached": 0,
        "tokens_out": 1,
        "spend_usd": cost,
    }


OLD = "20261130-090000-old-run"


# ------------------------------------------------------------------ before anything runs


@pytest.mark.parametrize("missing", ENV)
@pytest.mark.parametrize("value", [None, "", "  "], ids=["unset", "empty", "blank"])
def test_missing_environment_variable_refuses_to_start(
    runs_root, log, monkeypatch, capsys, missing, value
):
    if value is None:
        monkeypatch.delenv(missing)
    else:
        monkeypatch.setenv(missing, value)
    fake = FakeRun(runs_root)
    assert campaign(make_plan(), fake, runs_root, log) == 2
    assert fake.calls == [] and not log.exists()
    assert missing in capsys.readouterr().err


@pytest.mark.parametrize("ended", [True, False], ids=["ended", "unfinished"])
def test_refuses_a_benchmark_already_in_the_log(runs_root, log, capsys, ended):
    before = [start_line(ALPHA, OLD)] + ([end_line(ALPHA, OLD)] if ended else [])
    write_log(log, *before)
    fake = FakeRun(runs_root)
    # the benchmark that already started is second: nothing at all may run
    assert campaign(make_plan([BETA, ALPHA]), fake, runs_root, log) == 2
    assert fake.calls == []
    assert lines_of(log) == before
    assert ALPHA in capsys.readouterr().err


def test_repeat_of_allows_exactly_the_named_repeat(runs_root, log):
    write_log(log, start_line(ALPHA, OLD), end_line(ALPHA, OLD))
    wrong = make_plan([ALPHA], repeat_of={ALPHA: "20261130-100000-another"})
    fake = FakeRun(runs_root)
    assert campaign(wrong, fake, runs_root, log) == 2
    assert fake.calls == []

    right = make_plan([ALPHA, BETA], repeat_of={ALPHA: OLD})
    assert campaign(right, fake, runs_root, log) == 0
    assert fake.benchmarks == [ALPHA, BETA]
    assert len(of_event(log, "start")) == 3  # the first run of the benchmark stays in the log


def test_a_second_repeat_is_refused(runs_root, log):
    write_log(log, start_line(ALPHA, OLD), end_line(ALPHA, OLD))
    plan = make_plan([ALPHA], repeat_of={ALPHA: OLD})
    fake = FakeRun(runs_root)
    assert campaign(plan, fake, runs_root, log) == 0
    repeat_id = of_event(log, "start")[-1]["run_id"]
    for named in (OLD, repeat_id):
        again = make_plan([ALPHA], repeat_of={ALPHA: named})
        assert campaign(again, fake, runs_root, log) == 2
    assert len(fake.calls) == 1


def test_repeat_of_without_that_run_in_the_log_is_refused(runs_root, log, capsys):
    """A repeat that names a run the log does not hold points at the wrong log file."""
    fake = FakeRun(runs_root)
    plan = make_plan([ALPHA], repeat_of={ALPHA: OLD})
    assert campaign(plan, fake, runs_root, log) == 2
    assert fake.calls == [] and not log.exists()
    assert OLD in capsys.readouterr().err


def test_an_unknown_benchmark_refuses_before_any_run(runs_root, log, capsys):
    fake = FakeRun(runs_root)
    assert campaign(make_plan([ALPHA, "bench-nope"]), fake, runs_root, log) == 2
    assert fake.calls == [] and not log.exists()
    assert "bench-nope" in capsys.readouterr().err


def test_the_generality_set_is_opened_only_with_allow_generality(
    runs_root, log, monkeypatch, capsys
):
    asked = []
    real = rc.load_registry

    def spy(root=Path("benchmarks"), include_generality=False):
        asked.append(include_generality)
        return real(root, include_generality=include_generality)

    monkeypatch.setattr(rc, "load_registry", spy)
    fake = FakeRun(runs_root)
    assert campaign(make_plan([HIDDEN]), fake, runs_root, log) == 2
    assert fake.calls == [] and asked == [False]
    refusal = capsys.readouterr().err
    assert TITLES[ALPHA] not in refusal and "hidden task" not in refusal

    asked.clear()
    allowed = make_plan([HIDDEN], run_args=["--allow-generality"])
    assert campaign(allowed, fake, runs_root, log) == 0
    assert asked == [True]
    assert fake.benchmarks == [HIDDEN]
    assert "--allow-generality" in fake.calls[0]


def test_a_broken_generality_set_is_reported_without_detail(campaign_dir, runs_root, log, capsys):
    broken = campaign_dir / "benchmarks" / "generality" / HIDDEN / "benchmark.toml"
    broken.write_text("id = ", encoding="utf-8")
    fake = FakeRun(runs_root)
    allowed = make_plan([ALPHA], run_args=["--allow-generality"])
    assert campaign(allowed, fake, runs_root, log) == 2
    assert fake.calls == []
    assert HIDDEN not in capsys.readouterr().err


@pytest.mark.parametrize(
    "content",
    [
        "{not json\n",
        '["a list"]\n',
        '{"event": "launch"}\n',
        json.dumps({"event": "start", "benchmark": ALPHA, "run_id": OLD}) + "\n",
        json.dumps(start_line(ALPHA, OLD, cap="10")) + "\n",
        json.dumps({**end_line(ALPHA, OLD), "cost_usd": None}) + "\n",
        json.dumps(end_line(ALPHA, OLD, cost=-1.0)) + "\n",
        json.dumps(end_line(ALPHA, OLD, cost=float("nan"))) + "\n",
        '{"event": "start", "benchmark": "bench-alpha", "run_id": "2026',  # cut off mid-write
    ],
)
def test_a_damaged_log_refuses_to_start(runs_root, log, content):
    log.write_text(content, encoding="utf-8")
    fake = FakeRun(runs_root)
    assert campaign(make_plan([BETA]), fake, runs_root, log) == 2
    assert fake.calls == []
    assert log.read_text(encoding="utf-8") == content


def test_a_log_without_a_final_newline_is_not_glued_to_the_next_line(runs_root, log):
    log.write_text(json.dumps(start_line(BETA, OLD)), encoding="utf-8")
    assert campaign(make_plan([ALPHA]), FakeRun(runs_root), runs_root, log) == 0
    assert [line["event"] for line in lines_of(log)] == ["start", "start", "end"]


def test_the_log_is_read_again_before_each_run(runs_root, log):
    """A benchmark that someone else started in the meantime is not started a second time."""

    def someone_else(argv):
        if value_after(argv, "--benchmark") == ALPHA:
            with open(log, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(start_line(BETA, OLD)) + "\n")

    fake = FakeRun(runs_root, before=someone_else)
    assert campaign(make_plan([ALPHA, BETA]), fake, runs_root, log) == 2
    assert fake.benchmarks == [ALPHA]


# ------------------------------------------------------------------ the budget


@pytest.mark.parametrize(
    ("budget", "code", "ran"),
    [(25.9, 3, [ALPHA, BETA]), (26, 0, [ALPHA, BETA, GAMMA])],
    ids=["might-not-fit", "fits-exactly"],
)
def test_budget_stop_before_a_run_that_might_not_fit(runs_root, log, budget, code, ran):
    fake = FakeRun(runs_root, outcome(cost=8.0))
    plan = make_plan([ALPHA, BETA, GAMMA], llm_budget_usd=budget)
    assert campaign(plan, fake, runs_root, log) == code
    assert fake.benchmarks == ran
    stops = of_event(log, "budget_stop")
    if code == 3:
        assert stops == [{"event": "budget_stop", "next": GAMMA, "spend_usd": 16.0}]
        assert len(of_event(log, "start")) == 2
    else:
        assert stops == []


def test_spend_outside_the_log_counts_against_the_budget(runs_root, log):
    fake = FakeRun(runs_root)
    plan = make_plan(llm_budget_usd=15, spent_outside_log_usd=5.5)
    assert campaign(plan, fake, runs_root, log) == 3
    assert fake.calls == []
    assert of_event(log, "budget_stop") == [
        {"event": "budget_stop", "next": ALPHA, "spend_usd": 5.5}
    ]


def test_a_started_unfinished_run_counts_as_its_cap(runs_root, log):
    write_log(
        log,
        start_line(BETA, OLD, cap=7.0),
        start_line(GAMMA, "20261130-110000-done", cap=10.0),
        end_line(GAMMA, "20261130-110000-done", cost=2.0),
    )
    fake = FakeRun(runs_root)
    assert campaign(make_plan(llm_budget_usd=18.9), fake, runs_root, log) == 3
    assert fake.calls == []
    assert of_event(log, "budget_stop")[0]["spend_usd"] == 9.0
    assert campaign(make_plan(llm_budget_usd=19), fake, runs_root, log) == 0
    assert of_event(log, "end")[-1]["spend_usd"] == 12.0


# ------------------------------------------------------------------ one run


def test_campaign_run_id_never_names_the_benchmark(runs_root, log):
    fake = FakeRun(runs_root)
    assert campaign(make_plan([ALPHA, BETA]), fake, runs_root, log) == 0
    clock = Ticker()
    for benchmark, argv in zip((ALPHA, BETA), fake.calls, strict=True):
        run_id = value_after(argv, "--run-id")
        task = f"{TITLES[benchmark]}\n\nCompute the profile.\n"
        assert run_id == orchestrator.new_run_id(task, clock())
        assert benchmark not in run_id
        assert "bench" not in run_id
    assert fake.calls[0][fake.calls[0].index("--run-id") + 1].endswith("-heated-plate-flow")
    assert [line["run_id"] for line in of_event(log, "start")] == [
        value_after(argv, "--run-id") for argv in fake.calls
    ]


def test_argv_carries_cap_wall_clock_and_run_args(runs_root, log):
    run_args = ["--model", "gpt-5.4", "--reasoning-effort", "medium", "--repair-mode=in_place"]
    fake = FakeRun(runs_root)
    plan = make_plan([ALPHA], max_cost_usd=8.5, wall_clock_min=200, run_args=run_args)
    assert campaign(plan, fake, runs_root, log) == 0
    (argv,) = fake.calls
    run_id = of_event(log, "start")[0]["run_id"]
    assert argv == [
        sys.executable,
        "-m",
        "cfdagent",
        "run",
        "--benchmark",
        ALPHA,
        "--run-id",
        run_id,
        "--max-cost-usd",
        "8.5",
        "--wall-clock-min",
        "200",
        *run_args,
    ]
    assert of_event(log, "start") == [start_line(ALPHA, run_id, cap=8.5)]


def test_the_command_line_accepts_the_campaign_argv(runs_root, log, monkeypatch):
    run_args = ["--model", "gpt-5.4", "--reasoning-effort", "medium", "--repair-mode", "in_place"]
    fake = FakeRun(runs_root)
    assert campaign(make_plan(run_args=run_args), fake, runs_root, log) == 0
    seen = {}

    def run_task(task, config, **kwargs):
        seen.update(config=config, **kwargs)
        raise ValueError("stop here")

    monkeypatch.setattr(orchestrator, "run_task", run_task)
    monkeypatch.setenv("CFDAGENT_RUNS_DIR", str(runs_root))
    CliRunner().invoke(cli.app, fake.calls[0][3:])
    config = seen["config"]
    assert (config.limits.max_cost_usd, config.limits.wall_clock_s) == (10.0, 14400)
    assert (config.benchmark_id, config.repair_mode) == (ALPHA, "in_place")
    assert seen["run_id"] == value_after(fake.calls[0], "--run-id")


def test_exit_code_is_recorded_per_run(runs_root, log):
    fake = FakeRun(
        runs_root,
        outcome(1, "failed", cost=4.0, reason="stage 'mesh' failed after 3 attempts"),
        outcome(0, "completed", cost=2.0),
    )
    assert campaign(make_plan([ALPHA, BETA]), fake, runs_root, log) == 0
    first, second = of_event(log, "end")
    assert set(first) == set(second) == END_KEYS
    assert (first["exit_code"], second["exit_code"]) == (1, 0)
    assert first == {
        "event": "end",
        "benchmark": ALPHA,
        "run_id": value_after(fake.calls[0], "--run-id"),
        "exit_code": 1,
        "status": "failed",
        "failed_stage": "mesh",
        "failure_reason": "stage 'mesh' failed after 3 attempts",
        "cost_usd": 4.0,
        "tokens_in": 1000,
        "tokens_in_cached": 900,
        "tokens_out": 100,
        "spend_usd": 4.0,
    }
    assert (second["cost_usd"], second["spend_usd"]) == (2.0, 6.0)
    assert [line["event"] for line in lines_of(log)] == ["start", "end", "start", "end"]


def test_the_start_line_is_written_before_the_run(runs_root, log):
    seen = []
    fake = FakeRun(runs_root, before=lambda argv: seen.extend(lines_of(log)))
    assert campaign(make_plan(), fake, runs_root, log) == 0
    assert [line["event"] for line in seen] == ["start"]


@pytest.mark.parametrize(
    "broken",
    [
        outcome(2, None),
        outcome(130, "interrupted", reason="interrupted by SIGTERM"),
        outcome(-9, "failed"),
        outcome(1, "unreadable"),
        outcome(1, None),
        outcome(1, "running"),
        outcome(1, "failed", reason="internal_error: KeyError: 'x'"),
        outcome(1, "failed", reason="stage 'mesh' failed: the model service failed (429): busy"),
    ],
    ids=[
        "usage-error",
        "interrupted",
        "killed",
        "unreadable-record",
        "no-record",
        "running-record",
        "internal-error",
        "model-service",
    ],
)
def test_stops_after_a_broken_run(runs_root, log, broken):
    fake = FakeRun(runs_root, broken, outcome())
    assert campaign(make_plan([ALPHA, BETA]), fake, runs_root, log) == 4
    assert fake.benchmarks == [ALPHA]
    (end,) = of_event(log, "end")  # the broken run is recorded before the campaign stops
    assert end["exit_code"] == broken["exit_code"]


def test_unreadable_record_counts_the_full_cap(runs_root, log):
    fake = FakeRun(runs_root, outcome(1, "unreadable"))
    assert campaign(make_plan(), fake, runs_root, log) == 4
    (end,) = of_event(log, "end")
    assert (end["cost_usd"], end["spend_usd"]) == (10.0, 10.0)
    assert end["status"] is None and end["tokens_in"] is None


def test_running_record_counts_the_full_cap(runs_root, log):
    fake = FakeRun(runs_root, outcome(1, "running", cost=1.25))
    assert campaign(make_plan(), fake, runs_root, log) == 4
    (end,) = of_event(log, "end")
    assert (end["cost_usd"], end["status"]) == (10.0, "running")


@pytest.mark.parametrize(
    ("planned", "cost"),
    [(outcome(2, None), 0.0), (outcome(1, None), 10.0), (outcome(2, "unreadable"), 10.0)],
    ids=["usage-error", "no-directory-exit-1", "usage-code-with-directory"],
)
def test_usage_error_without_a_run_directory_costs_nothing(runs_root, log, planned, cost):
    assert campaign(make_plan(), FakeRun(runs_root, planned), runs_root, log) == 4
    assert of_event(log, "end")[0]["cost_usd"] == cost


def test_a_usage_error_start_does_not_block_a_new_start(runs_root, log):
    clock = Ticker()
    assert campaign(make_plan(), FakeRun(runs_root, outcome(2, None)), runs_root, log, clock) == 4
    fake = FakeRun(runs_root)
    assert campaign(make_plan(), fake, runs_root, log, clock) == 0
    assert fake.benchmarks == [ALPHA]
    assert len(of_event(log, "start")) == 2


@pytest.mark.parametrize(
    "planned",
    [outcome(2, "failed"), outcome(1, None)],
    ids=["usage-code-with-directory", "exit-1-without-directory"],
)
def test_any_other_start_blocks_a_new_start(runs_root, log, planned):
    clock = Ticker()
    assert campaign(make_plan(), FakeRun(runs_root, planned), runs_root, log, clock) == 4
    fake = FakeRun(runs_root)
    assert campaign(make_plan(), fake, runs_root, log, clock) == 2
    assert fake.calls == []


# ------------------------------------------------------------------ the plan file


def test_unknown_plan_key_is_rejected():
    with pytest.raises(ValueError, match="max_critic_rounds"):
        make_plan(max_critic_rounds=0)


@pytest.mark.parametrize(
    "changes",
    [
        {"benchmarks": [ALPHA, BETA, ALPHA]},
        {"benchmarks": []},
        {"spent_outside_log_usd": -0.01},
        {"spent_outside_log_usd": float("nan")},
        {"llm_budget_usd": 0},
        {"llm_budget_usd": float("inf")},
        {"llm_budget_usd": "50"},
        {"max_cost_usd": 0},
        {"max_cost_usd": 10.5},
        {"wall_clock_min": 0},
        {"wall_clock_min": 361},
        {"wall_clock_min": 1.5},
        {"run_args": "--model gpt-5.4"},
        {"repeat_of": {BETA: OLD}},  # a repeat of a benchmark the plan does not list
    ],
)
def test_duplicate_benchmark_and_negative_outside_spend_are_rejected(changes):
    with pytest.raises(ValueError):
        make_plan(**{"benchmarks": [ALPHA], **changes})


@pytest.mark.parametrize(
    "missing",
    ["llm_budget_usd", "max_cost_usd", "wall_clock_min", "run_args", "benchmarks"],
)
def test_every_required_plan_key_must_be_there(missing):
    data = make_plan().model_dump()
    del data[missing]
    with pytest.raises(ValueError, match=missing):
        rc.CampaignPlan.model_validate(data)


def test_the_optional_plan_keys_have_defaults():
    plan = make_plan()
    assert (plan.repeat_of, plan.spent_outside_log_usd) == ({}, 0.0)


@pytest.mark.parametrize(
    "flag",
    [
        "--max-cost-usd",
        "--wall-clock-min",
        "--run-id",
        "--benchmark",
        "--detach",
        "--no-upload",
    ],
)
@pytest.mark.parametrize("spelling", ["{} 5", "{}=5"], ids=["space", "equals"])
def test_run_args_cannot_override_protected_flags(flag, spelling):
    given = spelling.format(flag).split(" ")
    with pytest.raises(ValueError, match=flag):
        make_plan(run_args=["--model", "gpt-5.4", *given])


# ------------------------------------------------------------------ the command line


def plan_file(directory: Path, **changes) -> Path:
    path = directory / "plan.json"
    data = {**make_plan().model_dump(), **changes}
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class Completed:
    def __init__(self, returncode):
        self.returncode = returncode


def test_main_runs_the_plan_in_the_runs_directory_of_the_command_line(
    campaign_dir, runs_root, log, monkeypatch
):
    monkeypatch.setenv("CFDAGENT_RUNS_DIR", str(runs_root))
    fake = FakeRun(runs_root)
    monkeypatch.setattr(rc.subprocess, "run", lambda argv: Completed(fake(argv)))
    assert rc.main([str(plan_file(campaign_dir)), "--log", str(log)]) == 0
    assert fake.benchmarks == [ALPHA]
    assert of_event(log, "end")[0]["cost_usd"] == 3.0  # read from $CFDAGENT_RUNS_DIR


@pytest.mark.parametrize("content", [None, "{not json", "[1]", '{"benchmarks": []}'])
def test_main_refuses_an_unusable_plan_file(campaign_dir, log, monkeypatch, capsys, content):
    path = campaign_dir / "plan.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    monkeypatch.setattr(rc.subprocess, "run", lambda argv: pytest.fail("nothing may run"))
    assert rc.main([str(path), "--log", str(log)]) == 2
    assert "plan.json" in capsys.readouterr().err
    assert not log.exists()


def test_the_script_runs_from_the_repository_root():
    """``python scripts/run_campaign.py --help`` imports without any path set up by pytest."""
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, cwd=REPO
    )
    assert done.returncode == 0, done.stderr
    assert "--log" in done.stdout
