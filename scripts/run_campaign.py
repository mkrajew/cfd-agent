"""Run the benchmarks of a campaign plan one after another (it replaces ``cfdagent bench``).

Usage, from the repository root, with the environment of the host loaded (``/etc/cfdagent/env``):

    python scripts/run_campaign.py <plan.json> --log <file.jsonl>

The plan is a JSON object. Five of its keys are required and unknown keys are errors. For
example, a first plan with a single benchmark:

    {
      "llm_budget_usd": 50,
      "max_cost_usd": 10,
      "wall_clock_min": 240,
      "run_args": ["--model", "gpt-5.4", "--reasoning-effort", "medium",
                   "--repair-mode", "in_place"],
      "benchmarks": ["cavity-re100"]
    }

A plan for the generality set also holds ``--allow-generality`` in ``run_args``; without it the
generality registry is not even opened. Two keys are optional:

    "repeat_of": {"<benchmark id>": "<run id>"}   allow one repeat of exactly that run
    "spent_outside_log_usd": 2.5                  model cost to count that the log does not hold

``run_args`` goes to ``cfdagent run`` as it is. It may not hold ``--max-cost-usd``,
``--wall-clock-min``, ``--run-id``, ``--benchmark``, ``--detach`` or ``--no-upload``: the script
sets them or depends on their absence, and a repeated flag overrides the first one.

One log serves the whole campaign: one JSON object per line with an ``event``, ``start``, ``end``
or ``budget_stop``. It is the memory of the campaign, so keep using the same file. It is read
again before every run:

* A benchmark with a ``start`` line is not started again. The one exception: it has exactly one
  and ``repeat_of`` names that run id. A start that ran nothing (exit code 2 and no run
  directory) does not count. A damaged log is refused as a whole.
* Spend is ``spent_outside_log_usd``, plus the cost of every ``end`` line, plus the cap of every
  run with a ``start`` line and no ``end`` line. No run starts if spend plus the cap would pass
  ``llm_budget_usd``. A run can pass its cap by about one model call.
* The cost of a run is read from its record. It counts as the full cap if the record cannot be
  read or still says ``running``, and as zero after a usage error that left no run directory.

The run id is made from the first line of the task text, never from the benchmark id: code in a
sandbox can see the name of the run directory (blind evaluation).

Exit status: 0 after the last benchmark (runs may have failed: that is a result); 2 refused,
nothing further was started (environment, plan, log, benchmark, or the repeat guard); 3 budget
stop; 4 broken run (an exit code other than 0 and 1, a record that is unreadable or still
``running``, an ``internal_error`` or a failure of the model service). The broken run is in the
log; later benchmarks are not started.

Run only one campaign process at a time: nothing locks the log.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cfdagent import cli, orchestrator
from cfdagent.bench.registry import RegistryError, load_registry
from cfdagent.record import RunRecord, read_record
from cfdagent.rundir import RunDir, RunDirError

# Without the storage address a run skips its upload and still exits 0.
REQUIRED_ENV = (
    "CFDAGENT_LLM_ENDPOINT",
    "CFDAGENT_STORAGE_ACCOUNT_URL",
    "CFDAGENT_IMAGE",
    "CFDAGENT_COMMIT",
)
PROTECTED_FLAGS = (
    "--max-cost-usd",
    "--wall-clock-min",
    "--run-id",
    "--benchmark",
    "--detach",
    "--no-upload",
)
GENERALITY_FLAG = "--allow-generality"
EVENTS = ("start", "end", "budget_stop")

DONE, REFUSED, BUDGET_STOP, BROKEN_RUN = 0, 2, 3, 4


class CampaignPlan(BaseModel):
    """The plan file; see the module docstring."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, frozen=True)

    llm_budget_usd: float = Field(gt=0)
    max_cost_usd: float = Field(gt=0, le=cli.MAX_COST_CAP_USD)
    wall_clock_min: int = Field(ge=1, le=cli.MAX_WALL_CLOCK_MIN)
    run_args: list[str]
    benchmarks: list[str] = Field(min_length=1)
    repeat_of: dict[str, str] = Field(default_factory=dict)
    spent_outside_log_usd: float = Field(default=0.0, ge=0)

    @field_validator("run_args")
    @classmethod
    def _no_protected_flag(cls, value: list[str]) -> list[str]:
        for argument in value:
            flag = argument.split("=", 1)[0]
            if flag in PROTECTED_FLAGS:
                raise ValueError(f"run_args may not hold {flag}: the campaign script controls it")
        return value

    @field_validator("benchmarks")
    @classmethod
    def _no_benchmark_twice(cls, value: list[str]) -> list[str]:
        twice = sorted({name for name in value if value.count(name) > 1})
        if twice:
            raise ValueError(f"listed twice: {', '.join(twice)}")
        return value

    @model_validator(mode="after")
    def _repeats_are_listed(self) -> CampaignPlan:
        unlisted = sorted(set(self.repeat_of) - set(self.benchmarks))
        if unlisted:
            raise ValueError(
                f"repeat_of names benchmarks that are not listed: {', '.join(unlisted)}"
            )
        return self


def load_plan(path: Path) -> CampaignPlan:
    """Read and check a plan file; ``OSError`` or ``ValueError`` for an unusable one."""
    return CampaignPlan.model_validate(json.loads(path.read_text(encoding="utf-8")))


# ---------------------------------------------------------------------------------- the log


def _is_amount(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return math.isfinite(value) and value >= 0


def _line_problem(line: object) -> str | None:
    """Why ``line`` cannot be used for the repeat guard and the spend, or None."""
    if not isinstance(line, dict) or line.get("event") not in EVENTS:
        return f"not an object with an event of {', '.join(EVENTS)}"
    if line["event"] == "budget_stop":
        return None
    if not all(isinstance(line.get(key), str) and line[key] for key in ("benchmark", "run_id")):
        return "it needs a benchmark and a run_id"
    amount = "cap_usd" if line["event"] == "start" else "cost_usd"
    if not _is_amount(line.get(amount)):
        return f"{amount} is not a number of at least zero"
    if line["event"] == "end" and type(line.get("exit_code")) is not int:
        return "exit_code is not a whole number"
    return None


def read_log(path: Path) -> list[dict[str, Any]]:
    """The lines of the campaign log; empty if there is no file yet.

    ``ValueError`` for a log with any unusable line: skipping one could start a benchmark a
    second time or count too little spend.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    lines = []
    for number, raw in enumerate(text.split("\n"), start=1):
        if not raw.strip():
            continue
        try:
            line = json.loads(raw)
        except ValueError:
            raise ValueError(f"{path}: line {number} is not valid JSON") from None
        problem = _line_problem(line)
        if problem:
            raise ValueError(f"{path}: line {number}: {problem}")
        lines.append(line)
    return lines


def _append(path: Path, line: dict[str, Any]) -> None:
    """Add one line and force it to the disk: the repeat guard depends on it."""
    text = json.dumps(line, allow_nan=False) + "\n"
    with open(path, "a+b") as handle:
        if handle.seek(0, os.SEEK_END):
            handle.seek(-1, os.SEEK_END)
            if handle.read(1) != b"\n":
                text = "\n" + text
        handle.write(text.encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())
    print(text.strip(), flush=True)


def spend_of(lines: list[dict[str, Any]], outside: float) -> float:
    """The model cost the campaign counts: see the module docstring."""
    ended = {line["run_id"] for line in lines if line["event"] == "end"}
    total = outside
    for line in lines:
        if line["event"] == "end":
            total += line["cost_usd"]
        elif line["event"] == "start" and line["run_id"] not in ended:
            total += line["cap_usd"]
    return total


def _ran_nothing(run_id: str, lines: list[dict[str, Any]], runs_root: Path) -> bool:
    usage_error = any(
        line["event"] == "end" and line["run_id"] == run_id and line["exit_code"] == 2
        for line in lines
    )
    return usage_error and not os.path.lexists(runs_root / run_id)


def repeat_problem(
    plan: CampaignPlan, benchmark: str, lines: list[dict[str, Any]], runs_root: Path
) -> str | None:
    """Why ``benchmark`` may not start, or None. This is the guard against a second run."""
    started = [
        line["run_id"]
        for line in lines
        if line["event"] == "start"
        and line["benchmark"] == benchmark
        and not _ran_nothing(line["run_id"], lines, runs_root)
    ]
    named = plan.repeat_of.get(benchmark)
    if named is None:
        if not started:
            return None
        return (
            f"{benchmark} was started already (run {', '.join(started)}); only a repeat that "
            "repeat_of names may start"
        )
    if started == [named]:
        return None
    if named not in started:
        return (
            f"repeat_of names run {named} for {benchmark}, but the log holds no such run of it: "
            "check the run id and the log file"
        )
    return f"{benchmark} has {len(started)} runs in the log: it was repeated already"


# ---------------------------------------------------------------------------------- the campaign


def _say(message: str) -> None:
    print(f"campaign: {message}", file=sys.stderr, flush=True)


def _task_texts(plan: CampaignPlan) -> dict[str, str]:
    """The task text of every listed benchmark; ``ValueError`` if one cannot be had.

    The generality set is opened only with ``--allow-generality`` (design 9.1), and nothing of
    it is repeated in a message.
    """
    generality = GENERALITY_FLAG in plan.run_args
    try:
        registry = load_registry(Path("benchmarks"), include_generality=generality)
    except RegistryError as exc:
        detail = "" if generality else f": {exc}"
        raise ValueError(f"the benchmark registry cannot be loaded{detail}") from None
    unknown = [name for name in plan.benchmarks if name not in registry]
    if unknown:
        raise ValueError(f"unknown benchmark(s): {', '.join(unknown)}")
    texts = {}
    for name in plan.benchmarks:
        entry = registry[name]
        try:
            texts[name] = (entry.root / entry.task_file).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ValueError(
                f"{name}: the task file cannot be read ({type(exc).__name__})"
            ) from None
    return texts


def _record_of(run_directory: Path) -> RunRecord | None:
    try:
        return read_record(RunDir(run_directory))
    except (RunDirError, OSError, ValueError):
        return None


def _is_broken(exit_code: int, record: RunRecord | None) -> bool:
    if exit_code not in (0, 1) or record is None or record.status == "running":
        return True
    reason = record.failure_reason or ""
    return reason.startswith("internal_error") or "the model service failed" in reason


def run_campaign(
    plan: CampaignPlan,
    run: Callable[[list[str]], int],
    runs_root: Path,
    log: Path,
    now: Callable[[], datetime],
) -> int:
    """Run the benchmarks of ``plan`` in order; the exit status of the module docstring.

    ``run`` starts one command and returns its exit code; ``runs_root`` is the directory the
    command line puts its run directories in; ``now`` names the runs.
    """
    missing = [name for name in REQUIRED_ENV if not os.environ.get(name, "").strip()]
    if missing:
        _say(f"refused, not set in the environment: {', '.join(missing)}")
        return REFUSED
    try:
        lines = read_log(log)
        tasks = _task_texts(plan)
    except (OSError, ValueError) as exc:
        _say(f"refused: {exc}")
        return REFUSED
    # Every benchmark is checked before the first one starts, so that a plan that is wrong
    # further down spends nothing.
    problems = [repeat_problem(plan, name, lines, runs_root) for name in plan.benchmarks]
    if any(problems):
        for problem in filter(None, problems):
            _say(f"refused: {problem}")
        return REFUSED

    for benchmark in plan.benchmarks:
        try:
            lines = read_log(log)
        except (OSError, ValueError) as exc:
            _say(f"stopped: {exc}")
            return REFUSED
        problem = repeat_problem(plan, benchmark, lines, runs_root)
        if problem:
            _say(f"stopped: {problem}")
            return REFUSED
        spend = spend_of(lines, plan.spent_outside_log_usd)
        if spend + plan.max_cost_usd > plan.llm_budget_usd:
            _append(log, {"event": "budget_stop", "next": benchmark, "spend_usd": spend})
            _say(
                f"budget stop before {benchmark}: spend {spend:.4f} + cap {plan.max_cost_usd:g} "
                f"is above the budget of {plan.llm_budget_usd:g} USD"
            )
            return BUDGET_STOP

        run_id = orchestrator.new_run_id(tasks[benchmark], now())
        _append(
            log,
            {
                "event": "start",
                "benchmark": benchmark,
                "run_id": run_id,
                "cap_usd": plan.max_cost_usd,
            },
        )
        exit_code = run(
            [
                sys.executable,
                "-m",
                "cfdagent",
                "run",
                "--benchmark",
                benchmark,
                "--run-id",
                run_id,
                "--max-cost-usd",
                repr(plan.max_cost_usd),
                "--wall-clock-min",
                str(plan.wall_clock_min),
                *plan.run_args,
            ]
        )

        record = _record_of(runs_root / run_id)
        if exit_code == 2 and not os.path.lexists(runs_root / run_id):
            cost = 0.0  # a usage error spends nothing
        elif record is None or record.status == "running":
            cost = plan.max_cost_usd  # not known: counted as the most it may have been
        else:
            cost = record.cost_usd
        _append(
            log,
            {
                "event": "end",
                "benchmark": benchmark,
                "run_id": run_id,
                "exit_code": exit_code,
                "status": record.status if record else None,
                "failed_stage": record.failed_stage if record else None,
                "failure_reason": record.failure_reason if record else None,
                "cost_usd": cost,
                "tokens_in": record.tokens_in if record else None,
                "tokens_in_cached": record.tokens_in_cached if record else None,
                "tokens_out": record.tokens_out if record else None,
                "spend_usd": spend + cost,
            },
        )
        if _is_broken(exit_code, record):
            _say(f"broken run {run_id} of {benchmark} (exit code {exit_code}): campaign stopped")
            return BROKEN_RUN
    return DONE


# ---------------------------------------------------------------------------------- command line


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("plan", type=Path, help="campaign plan (JSON; see the module docstring)")
    parser.add_argument("--log", type=Path, required=True, help="the one log of the campaign")
    args = parser.parse_args(argv)
    try:
        plan = load_plan(args.plan)
    except (OSError, ValueError) as exc:
        _say(f"refused, the plan {args.plan} cannot be used: {exc}")
        return REFUSED
    return run_campaign(
        plan,
        lambda command: subprocess.run(command).returncode,
        cli.runs_root(),
        args.log,
        lambda: datetime.now(UTC),
    )


if __name__ == "__main__":
    sys.exit(main())
