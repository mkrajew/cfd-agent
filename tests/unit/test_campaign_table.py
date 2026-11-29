"""scripts/campaign_table.py: the results table of the M3 campaign, built from run records."""

import importlib.util
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cfdagent.record import (
    AttemptRecord,
    CriticVerdict,
    FixLoopRecord,
    RunRecord,
    StageRecord,
)

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "campaign_table.py"


def load():
    spec = importlib.util.spec_from_file_location("campaign_table", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["campaign_table"] = module
    spec.loader.exec_module(module)
    return module


ct = load()

NOW = datetime(2026, 12, 1, 8, 0, 0, tzinfo=UTC)
COMMIT = "0123456789abcdef" * 2 + "01234567"
RUN_1 = "20261201-080000-first-task"
RUN_2 = "20261201-100000-second-task"
RUN_3 = "20261201-120000-third-task"
RUN_4 = "20261201-140000-fourth-task"
COLUMNS = [
    "run id",
    "benchmark",
    "task set",
    "commit",
    "cap USD",
    "wall-clock limit",
    "status",
    "failed stage",
    "Scorer",
    "errors",
    "post.py check",
    "Critic verdict",
    "Critic rounds",
    "earlier pass reached the Analyst",
    "agrees",
    "attempts per stage",
    "fix loops",
    "tokens in (cached) / out",
    "tracked USD",
    "wall min",
    "served model",
    "image",
    "validity",
    "repeat of",
]
FOOTER = (
    "One row per run. One run per task is an observation, not a success rate. 'Scorer' is "
    "compared with reference data; the Critic judges physical checks only."
)


def criterion(quantity="profile_q", passed=True, error=0.01234, threshold=0.05):
    return {
        "quantity": quantity,
        "passed": passed,
        "error": error,
        "threshold": threshold,
        "reason": "r",
    }


def comparison(*criteria):
    return {"passed": all(c["passed"] for c in criteria), "criteria": list(criteria)}


def stage(name, pass_no=0, attempts=1, ok=True):
    made = [
        AttemptRecord(n=n, ok=ok and n == attempts, seconds=1.0) for n in range(1, attempts + 1)
    ]
    return StageRecord(name=name, attempts=made, ok=ok, pass_no=pass_no)


def loop(n):
    return FixLoopRecord(n=n, source="critic", target="case_setup", origin="critic", reason="x")


def record(run_id=RUN_1, benchmark="bench-alpha", **changes) -> dict:
    fields = {
        "run_id": run_id,
        "task_set": "development",
        "benchmark_id": benchmark,
        "task_sha256": "a" * 64,
        "started_at": NOW,
        "finished_at": NOW,
        "status": "completed",
        "cfdagent_version": "0.3.0",
        "source_commit": COMMIT,
        "max_cost_usd": 10.0,
        "wall_clock_s": 14400.0,
        "image_id": "registry.example/cfd:sha-0123456",
        "served_models": ["model-a-2026-01-01"],
        "stages": [stage("planner"), stage("analyst")],
        "tokens_in": 5000,
        "tokens_in_cached": 4000,
        "tokens_out": 700,
        "cost_usd": 3.25,
        "wall_seconds": 2790.0,
        "comparison": comparison(criterion()),
        "critic_verdict": CriticVerdict(
            verdict="success", checks=[], reasons=[], send_back_to=None, instruction=None
        ),
        "critic_agreement": True,
    }
    fields.update(changes)
    return RunRecord(**fields).model_dump(mode="json")


def start(run_id=RUN_1, benchmark="bench-alpha"):
    return {"event": "start", "benchmark": benchmark, "run_id": run_id, "cap_usd": 10.0}


def end(run_id=RUN_1, benchmark="bench-alpha", cost=3.25, exit_code=0, **changes):
    line = {
        "event": "end",
        "benchmark": benchmark,
        "run_id": run_id,
        "exit_code": exit_code,
        "status": "completed",
        "failed_stage": None,
        "failure_reason": None,
        "cost_usd": cost,
        "tokens_in": 5000,
        "tokens_in_cached": 4000,
        "tokens_out": 700,
        "spend_usd": cost,
    }
    line.update(changes)
    return line


def note(invalid_reason=None, repeat_of=None, post_check=None):
    return ct.RunNote(invalid_reason, repeat_of, post_check)


def cells(line: str) -> list[str]:
    assert line.startswith("| ") and line.endswith(" |"), line
    return [cell.strip() for cell in line[2:-2].split(" | ")]


def rows(text: str) -> dict[str, dict[str, str]]:
    """The table rows by run id, each a ``{column: cell}``."""
    lines = [line for line in text.splitlines() if line.startswith("|")]
    header = cells(lines[0])
    found = {}
    for line in lines[2:]:
        row = dict(zip(header, cells(line), strict=True))
        found[row["run id"]] = row
    assert len(found) == len(lines) - 2
    return found


# ------------------------------------------------------------------ rows


def test_table_has_a_row_for_every_run_in_the_log():
    log = [
        start(RUN_2, "bench-beta"),
        end(RUN_2, "bench-beta", cost=0.0, exit_code=2, status=None),  # ran nothing
        start(RUN_3, "bench-beta"),
        end(RUN_3, "bench-beta", cost=10.0, exit_code=1, status=None),  # unreadable record
        {"event": "budget_stop", "next": "bench-gamma", "spend_usd": 41.0},
        start(RUN_4, "bench-gamma"),  # never ended
    ]
    notes = {
        RUN_2: note(invalid_reason="usage error, nothing ran"),
        RUN_3: note(invalid_reason="the VM stopped"),
    }
    text = ct.table([record(RUN_1)], log, notes)  # RUN_1 is not in the log
    found = rows(text)
    assert list(found) == [RUN_1, RUN_2, RUN_3, RUN_4]
    for run_id, cost in ((RUN_2, "0.0000"), (RUN_3, "10.0000"), (RUN_4, "-")):
        row = found[run_id]
        assert row["status"] == "no readable record"
        assert row["cap USD"] == "10"
        assert row["Scorer"] == "-"
        expected = "-" if cost == "-" else f"{cost} (from the log)"
        assert row["tracked USD"] == expected
    assert found[RUN_2]["benchmark"] == "bench-beta"
    assert found[RUN_2]["validity"] == "invalid: usage error, nothing ran"
    assert found[RUN_4]["validity"] == "valid"
    assert found[RUN_4]["benchmark"] == "bench-gamma"


def test_table_columns_and_footer():
    full = record(
        status="failed",
        failed_stage="mesh",
        comparison=comparison(
            criterion(), criterion("drag", passed=False, error=0.31, threshold=0.1)
        ),
        stages=[
            stage("planner"),
            stage("mesh", attempts=2),
            stage("analyst"),
            stage("mesh", pass_no=1, attempts=3, ok=False),
        ],
        fix_loops=[loop(1)],
        critic_rounds=1,
        critic_agreement=False,
        served_models=["model-a", "model-b"],
    )
    text = ct.table([full], [start(), end()], {RUN_1: note(post_check="ok")})
    lines = text.splitlines()
    assert cells(lines[0]) == COLUMNS
    assert set(cells(lines[1])) == {"---"}
    assert lines[-1] == FOOTER
    assert lines[-2] == ""
    assert rows(text)[RUN_1] == {
        "run id": RUN_1,
        "benchmark": "bench-alpha",
        "task set": "development",
        "commit": COMMIT[:12],
        "cap USD": "10",
        "wall-clock limit": "240 min",
        "status": "failed",
        "failed stage": "mesh",
        "Scorer": "FAIL",
        "errors": "profile_q 0.01234/0.05 pass; drag 0.31/0.1 FAIL",
        "post.py check": "ok",
        "Critic verdict": "success",
        "Critic rounds": "1",
        "earlier pass reached the Analyst": "yes",
        "agrees": "no",
        "attempts per stage": "planner 1, mesh 5, analyst 1",
        "fix loops": "1",
        "tokens in (cached) / out": "5000 (4000) / 700",
        "tracked USD": "3.2500",
        "wall min": "46.5",
        "served model": "model-a, model-b",
        "image": "registry.example/cfd:sha-0123456",
        "validity": "valid",
        "repeat of": "-",
    }


def test_cells_of_a_bare_record():
    """An old or early record: every missing value is a dash, never a guess."""
    bare = record(
        source_commit=None,
        max_cost_usd=None,
        wall_clock_s=None,
        image_id=None,
        served_models=[],
        stages=[],
        comparison=None,
        critic_verdict=None,
        critic_agreement=None,
    )
    row = rows(ct.table([bare], [], {}))[RUN_1]
    for column in (
        "commit",
        "cap USD",
        "wall-clock limit",
        "failed stage",
        "Scorer",
        "errors",
        "post.py check",
        "Critic verdict",
        "agrees",
        "attempts per stage",
        "served model",
        "image",
        "repeat of",
    ):
        assert row[column] == "-", column
    assert row["earlier pass reached the Analyst"] == "no"


def test_a_running_record_takes_benchmark_and_cap_from_the_log():
    running = record(
        status="running",
        task_set=None,
        benchmark_id=None,
        finished_at=None,
        max_cost_usd=None,
        comparison=None,
    )
    row = rows(ct.table([running], [start()], {}))[RUN_1]
    assert (row["benchmark"], row["task set"], row["cap USD"]) == ("bench-alpha", "-", "10")
    assert row["status"] == "running"


@pytest.mark.parametrize(
    ("stages", "loops", "expected"),
    [
        ([stage("analyst")], [], "no"),  # the only pass is the last one
        ([stage("analyst"), stage("analyst", pass_no=1)], [loop(1)], "yes"),
        ([stage("analyst", ok=False), stage("analyst", pass_no=1)], [loop(1)], "no"),
        ([stage("mesh"), stage("analyst", pass_no=1)], [loop(1)], "no"),
        # the new pass ended before it recorded a stage: the fix loop still started it
        ([stage("analyst")], [loop(1)], "yes"),
    ],
    ids=["one-pass", "earlier-passed", "earlier-failed", "only-last", "empty-last-pass"],
)
def test_whether_an_earlier_pass_reached_the_analyst(stages, loops, expected):
    made = record(stages=stages, fix_loops=loops)
    row = rows(ct.table([made], [], {}))[RUN_1]
    assert row["earlier pass reached the Analyst"] == expected


# ------------------------------------------------------------------ the Scorer's cells


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        (criterion("st", passed=True, error=0.0, threshold=None), "st within range pass"),
        (
            criterion("st", passed=False, error=0.012, threshold=None),
            "st outside range by 0.012 FAIL",
        ),
        (criterion("cd", passed=False, error=None, threshold=0.05), "cd not scored"),
        (criterion("cd", passed=False, error=None, threshold=None), "cd not scored"),
        (criterion("cd", passed=True, error=0.05, threshold=0.05), "cd 0.05/0.05 pass"),
    ],
    ids=["in-range", "outside-range", "unscored", "unscored-range", "at-threshold"],
)
def test_table_cells_for_range_unscored_and_problem_results(item, expected):
    made = record(comparison=comparison(item))
    assert rows(ct.table([made], [], {}))[RUN_1]["errors"] == expected


def test_a_comparison_that_holds_only_a_problem_is_a_fail():
    problem = "results/quantities.json cannot be read: " + "y" * 400
    made = record(comparison={"passed": False, "problem": problem})
    row = rows(ct.table([made], [], {}))[RUN_1]
    assert row["Scorer"] == "FAIL"
    assert row["errors"] == "problem: " + problem[:200]


def test_cells_cannot_break_the_table():
    made = record(
        comparison={"passed": False, "problem": "bad | value\nsecond [line](x) <b>"},
    )
    notes = {RUN_1: note(invalid_reason="disk | full\nreally")}
    text = ct.table([made], [], notes)
    table_lines = [line for line in text.splitlines() if line.startswith("|")]
    assert len(table_lines) == 3
    unescaped = table_lines[2].replace("\\|", "")
    assert unescaped.count("|") == len(COLUMNS) + 1
    assert "<b>" not in table_lines[2].replace("\\<", "").replace("\\>", "")


@pytest.mark.parametrize(
    ("passed", "post_check", "scorer"),
    [
        (True, "ok", "pass"),
        (True, "failed: a value is hard-coded", "pass (provenance check failed)"),
        (True, None, "pass (not checked)"),
        (False, "ok", "FAIL"),
        (False, None, "FAIL"),
    ],
)
def test_a_pass_without_an_ok_check_is_not_a_plain_pass(passed, post_check, scorer):
    made = record(comparison=comparison(criterion(passed=passed)))
    notes = {RUN_1: note(post_check=post_check)}
    row = rows(ct.table([made], [], notes))[RUN_1]
    assert row["Scorer"] == scorer
    assert row["post.py check"] == (post_check or "-")


def test_a_passing_run_without_any_note_is_not_a_plain_pass():
    assert rows(ct.table([record()], [], {}))[RUN_1]["Scorer"] == "pass (not checked)"


# ------------------------------------------------------------------ the run rules


def test_two_valid_rows_of_one_benchmark_are_refused():
    records = [record(RUN_1), record(RUN_2)]
    with pytest.raises(ValueError, match="bench-alpha"):
        ct.table(records, [], {})
    with pytest.raises(ValueError, match="bench-alpha"):  # one of them only in the log
        ct.table([record(RUN_1)], [start(RUN_2)], {})
    text = ct.table(records, [], {RUN_1: note(invalid_reason="Azure outage")})
    assert list(rows(text)) == [RUN_1, RUN_2]  # a repeat never removes the first row


@pytest.mark.parametrize(
    "named",
    [RUN_2, "20261130-090000-no-such-run", RUN_3, RUN_4],
    ids=["itself", "unknown", "valid-row", "other-benchmark"],
)
def test_repeat_of_must_name_an_invalid_row(named):
    records = [
        record(RUN_1),
        record(RUN_2),
        record(RUN_3, "bench-gamma"),
        record(RUN_4, "bench-beta"),
    ]
    invalid = {
        RUN_1: note(invalid_reason="Azure outage"),
        RUN_4: note(invalid_reason="Azure outage"),
    }
    good = {**invalid, RUN_2: note(repeat_of=RUN_1)}
    assert rows(ct.table(records, [], good))[RUN_2]["repeat of"] == RUN_1
    bad = {**invalid, RUN_2: note(repeat_of=named)}
    if named == RUN_2:  # itself, even when the row is invalid
        bad = {**invalid, RUN_2: note(invalid_reason="x", repeat_of=RUN_2)}
    with pytest.raises(ValueError, match="repeat_of"):
        ct.table(records, [], bad)


def test_a_note_for_a_run_the_table_does_not_have_is_refused():
    """A mistyped run id must not leave the run it meant valid or unchecked."""
    with pytest.raises(ValueError, match="no-such-run"):
        ct.table([record()], [], {"20261130-090000-no-such-run": note(invalid_reason="x")})


@pytest.mark.parametrize(
    "bad", [note(invalid_reason=""), note(post_check="fine"), note(post_check="failed: ")]
)
def test_a_note_with_an_unusable_value_is_refused(bad):
    with pytest.raises(ValueError, match=RUN_1):
        ct.table([record()], [], {RUN_1: bad})


def test_two_records_of_one_run_are_refused():
    with pytest.raises(ValueError, match=RUN_1):
        ct.table([record(), record()], [], {})


def test_a_record_that_disagrees_with_the_log_on_the_benchmark_is_refused():
    with pytest.raises(ValueError, match=RUN_1):
        ct.table([record(benchmark="bench-beta")], [start()], {})


# ------------------------------------------------------------------ the command line


def write_inputs(tmp_path, notes):
    log = tmp_path / "log.jsonl"
    log.write_text(json.dumps(start()) + "\n" + json.dumps(end()) + "\n", encoding="utf-8")
    notes_file = tmp_path / "notes.json"
    notes_file.write_text(json.dumps(notes), encoding="utf-8")
    record_file = tmp_path / "run_record.json"
    record_file.write_text(json.dumps(record()), encoding="utf-8")
    return log, notes_file, record_file


def test_main_reads_the_files_and_prints_the_table(tmp_path, capsys):
    log, notes, run = write_inputs(tmp_path, {RUN_1: {"post_check": "ok"}})
    assert ct.main(["--log", str(log), "--notes", str(notes), str(run)]) == 0
    out = capsys.readouterr().out
    assert rows(out)[RUN_1]["Scorer"] == "pass"
    assert out.rstrip("\n").endswith(FOOTER)


def test_main_without_records_still_lists_the_runs_of_the_log(tmp_path, capsys):
    log, notes, _ = write_inputs(tmp_path, {})
    assert ct.main(["--log", str(log), "--notes", str(notes)]) == 0
    assert rows(capsys.readouterr().out)[RUN_1]["status"] == "no readable record"


@pytest.mark.parametrize(
    ("broken", "content"),
    [
        ("log", "{not json\n"),
        ("log", '{"event": "start"}\n'),
        ("notes", "[]"),
        ("notes", json.dumps({RUN_1: {"invalid-reason": "typo"}})),
        ("notes", json.dumps({RUN_1: "ok"})),
        ("notes", json.dumps({RUN_1: {"post_check": 1}})),
        ("record", "{not json"),
        ("record", '{"run_id": "x"}'),
    ],
)
def test_main_refuses_unusable_input(tmp_path, capsys, broken, content):
    log, notes, run = write_inputs(tmp_path, {})
    {"log": log, "notes": notes, "record": run}[broken].write_text(content, encoding="utf-8")
    assert ct.main(["--log", str(log), "--notes", str(notes), str(run)]) == 2
    captured = capsys.readouterr()
    assert captured.err.startswith("error: ") and captured.out == ""


@pytest.mark.parametrize("missing", ["log", "notes", "record"])
def test_main_refuses_a_missing_file(tmp_path, capsys, missing):
    log, notes, run = write_inputs(tmp_path, {})
    {"log": log, "notes": notes, "record": run}[missing].unlink()
    assert ct.main(["--log", str(log), "--notes", str(notes), str(run)]) == 2
    assert capsys.readouterr().out == ""


def test_the_script_runs_on_its_own():
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, cwd=REPO
    )
    assert done.returncode == 0, done.stderr
    assert "--notes" in done.stdout
