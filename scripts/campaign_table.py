"""The results table of a campaign, built from run records, the campaign log and the notes.

Usage, from the repository root:

    python scripts/campaign_table.py --log <file.jsonl> --notes <notes.json> <run_record.json>...

It prints a Markdown table with one row for every run id in the records or in the log, so that a
run without a readable record (a start that ran nothing, an interrupted run) stays visible, and a
fixed footer. A criterion reads ``<quantity> <error>/<threshold> pass|FAIL``; a range criterion
``<quantity> within range pass`` or ``<quantity> outside range by <error> FAIL``; a criterion
without an error ``<quantity> not scored``.

The notes file is a JSON object that holds what only a person can say about a run; ``{}`` is
valid. Each entry may hold these three keys (a missing one means null):

    {
      "<run id>": {
        "invalid_reason": null,
        "repeat_of": null,
        "post_check": "ok"
      }
    }

``invalid_reason``: why the owner decided that the run does not count (a fault outside the agents'
work; ADR-0010). ``repeat_of``: the run id this run repeats. ``post_check``: the review of
``post.py`` and the case set-up of a run that passed the Scorer, ``"ok"``,
``"failed: <reason>"`` or null; only with ``"ok"`` does the Scorer cell read plain ``pass``.

The table is refused when one benchmark has two or more rows without ``invalid_reason``, when
``repeat_of`` does not name an invalid row of the same benchmark, and when a note is for a run
the table does not have. Exit status: 0, or 2 for a refusal or unusable input.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from cfdagent.record import RunRecord

sys.path.append(str(Path(__file__).resolve().parent))
from run_campaign import read_log  # noqa: E402  (a sibling script: one reader of the log)

COLUMNS = (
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
)
FOOTER = (
    "One row per run. One run per task is an observation, not a success rate. 'Scorer' is "
    "compared with reference data; the Critic judges physical checks only."
)
NO_RECORD = "no readable record"
MAX_PROBLEM_CHARS = 200
SHORT_COMMIT_CHARS = 12

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_MARKDOWN = re.compile(r"([\\`*\[\]<>|])")


@dataclass(frozen=True)
class RunNote:
    """What the notes file says about one run; see the module docstring."""

    invalid_reason: str | None
    repeat_of: str | None
    post_check: str | None


def _check_note(run_id: str, note: RunNote) -> None:
    for field in fields(RunNote):
        value = getattr(note, field.name)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f"note of {run_id}: {field.name} must be a text or null")
    check = note.post_check
    if check is None or check == "ok":
        return
    if not (check.startswith("failed: ") and check.removeprefix("failed: ").strip()):
        raise ValueError(f'note of {run_id}: post_check must be "ok", "failed: <reason>" or null')


@dataclass
class _Row:
    run_id: str
    record: RunRecord | None = None
    start: dict[str, Any] | None = None
    end: dict[str, Any] | None = None
    note: RunNote = RunNote(None, None, None)

    @property
    def benchmark(self) -> str | None:
        """From the log; a running record does not name its benchmark (blind evaluation)."""
        named = {line["benchmark"] for line in (self.start, self.end) if line is not None}
        if self.record is not None and self.record.benchmark_id is not None:
            named.add(self.record.benchmark_id)
        if len(named) > 1:
            raise ValueError(
                f"run {self.run_id}: the log and the record name different benchmarks "
                f"({', '.join(sorted(named))})"
            )
        return next(iter(named), None)


def _rows(records: list[dict], log_lines: list[dict], notes: dict[str, RunNote]) -> list[_Row]:
    rows: dict[str, _Row] = {}
    for data in records:
        record = RunRecord.model_validate(data)
        row = rows.setdefault(record.run_id, _Row(record.run_id))
        if row.record is not None:
            raise ValueError(f"two records of run {record.run_id}")
        row.record = record
    for line in log_lines:
        if line["event"] in ("start", "end"):
            row = rows.setdefault(line["run_id"], _Row(line["run_id"]))
            setattr(row, line["event"], line)
    for run_id, note in notes.items():
        if run_id not in rows:
            raise ValueError(f"a note names run {run_id}, which neither a record nor the log has")
        _check_note(run_id, note)
        rows[run_id].note = note
    # A run id starts with the date and time of the run, so this is the order of the runs.
    return [rows[run_id] for run_id in sorted(rows)]


def _check_run_rules(rows: list[_Row]) -> None:
    """ADR-0010: no benchmark counts twice, and a repeat replaces only an invalid run."""
    by_id = {row.run_id: row for row in rows}
    valid: dict[str, list[str]] = {}
    for row in rows:
        benchmark = row.benchmark
        if benchmark is not None and row.note.invalid_reason is None:
            valid.setdefault(benchmark, []).append(row.run_id)
        named = row.note.repeat_of
        if named is None:
            continue
        first = by_id.get(named)
        if (
            first is None
            or first is row
            or first.note.invalid_reason is None
            or benchmark is None
            or first.benchmark != benchmark
        ):
            raise ValueError(
                f"run {row.run_id}: repeat_of {named} does not name an invalid row of the same "
                "benchmark"
            )
    for benchmark, run_ids in valid.items():
        if len(run_ids) > 1:
            raise ValueError(
                f"{benchmark} has {len(run_ids)} rows without invalid_reason "
                f"({', '.join(run_ids)}): only one run of a benchmark can count"
            )


# ---------------------------------------------------------------------------------- the cells


def _criterion_text(item: dict[str, Any]) -> str:
    name, error, threshold = item.get("quantity"), item.get("error"), item.get("threshold")
    if error is None:
        return f"{name} not scored"
    passed = item.get("passed") is True
    if threshold is None:  # a range criterion
        return (
            f"{name} within range pass" if passed else f"{name} outside range by {error:.4g} FAIL"
        )
    return f"{name} {error:.4g}/{threshold:.4g} {'pass' if passed else 'FAIL'}"


def _errors_cell(comparison: dict[str, Any] | None) -> str | None:
    if comparison is None:
        return None
    criteria = comparison.get("criteria")
    if isinstance(criteria, list):
        return "; ".join(_criterion_text(item) for item in criteria)
    if "problem" in comparison:
        return f"problem: {str(comparison['problem'])[:MAX_PROBLEM_CHARS]}"
    return None


def _scorer_cell(comparison: dict[str, Any] | None, post_check: str | None) -> str | None:
    if comparison is None:
        return None
    if comparison.get("passed") is not True:
        return "FAIL"
    if post_check == "ok":
        return "pass"
    return "pass (not checked)" if post_check is None else "pass (provenance check failed)"


def _earlier_pass_reached_the_analyst(record: RunRecord) -> bool:
    # Fix loop n starts pass n, which may end before it records any stage.
    last = max([0, *(s.pass_no for s in record.stages), *(f.n for f in record.fix_loops)])
    return any(s.name == "analyst" and s.ok and s.pass_no < last for s in record.stages)


def _attempts_cell(record: RunRecord) -> str:
    attempts: dict[str, int] = {}
    for stage in record.stages:
        attempts[stage.name] = attempts.get(stage.name, 0) + len(stage.attempts)
    return ", ".join(f"{name} {count}" for name, count in attempts.items())


def _record_cells(record: RunRecord, note: RunNote) -> dict[str, str | None]:
    verdict = record.critic_verdict
    agreement = record.critic_agreement
    limit = record.wall_clock_s
    return {
        "task set": record.task_set,
        "commit": (record.source_commit or "")[:SHORT_COMMIT_CHARS],
        "wall-clock limit": None if limit is None else f"{limit / 60:g} min",
        "status": record.status,
        "failed stage": record.failed_stage,
        "Scorer": _scorer_cell(record.comparison, note.post_check),
        "errors": _errors_cell(record.comparison),
        "Critic verdict": None if verdict is None else verdict.verdict,
        "Critic rounds": str(record.critic_rounds),
        "earlier pass reached the Analyst": (
            "yes" if _earlier_pass_reached_the_analyst(record) else "no"
        ),
        "agrees": None if agreement is None else ("yes" if agreement else "no"),
        "attempts per stage": _attempts_cell(record),
        "fix loops": str(len(record.fix_loops)),
        "tokens in (cached) / out": (
            f"{record.tokens_in} ({record.tokens_in_cached}) / {record.tokens_out}"
        ),
        "tracked USD": f"{record.cost_usd:.4f}",
        "wall min": f"{record.wall_seconds / 60:.1f}",
        "served model": ", ".join(record.served_models),
        "image": record.image_id,
    }


def _log_cells(end: dict[str, Any] | None) -> dict[str, str | None]:
    """A run without a readable record: only what the campaign log knows."""
    if end is None:
        return {"status": NO_RECORD}
    return {
        "status": NO_RECORD,
        "failed stage": end.get("failed_stage"),
        # The campaign's count: the cap when the cost is not known.
        "tracked USD": f"{end['cost_usd']:.4f} (from the log)",
    }


def _cells(row: _Row) -> dict[str, str | None]:
    note = row.note
    found = _log_cells(row.end) if row.record is None else _record_cells(row.record, note)
    cap = row.record.max_cost_usd if row.record is not None else None
    if cap is None and row.start is not None:
        cap = row.start["cap_usd"]
    invalid = note.invalid_reason
    return {
        **found,
        "run id": row.run_id,
        "benchmark": row.benchmark,
        "cap USD": None if cap is None else f"{cap:g}",
        "post.py check": note.post_check,
        "validity": "valid" if invalid is None else f"invalid: {invalid}",
        "repeat of": note.repeat_of,
    }


def _markdown(value: str | None) -> str:
    """One table cell: ``-`` for nothing; nothing in a value can break the table."""
    if not value:
        return "-"
    return _MARKDOWN.sub(r"\\\1", _CONTROL.sub(" ", value))


def _line(values: Sequence[str]) -> str:
    return "| " + " | ".join(values) + " |"


def table(records: list[dict], log_lines: list[dict], notes: dict[str, RunNote]) -> str:
    """The Markdown table and its footer. ``records`` are run records as read from JSON.

    ``ValueError`` for an invalid record, two records of one run, and the refusals of the module
    docstring.
    """
    rows = _rows(records, log_lines, notes)
    _check_run_rules(rows)
    lines = [_line(COLUMNS), _line(["---"] * len(COLUMNS))]
    for row in rows:
        cells = _cells(row)
        lines.append(_line([_markdown(cells.get(column)) for column in COLUMNS]))
    return "\n".join([*lines, "", FOOTER])


# ---------------------------------------------------------------------------------- command line


def _read_object(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a JSON object")
    return data


def read_notes(path: Path) -> dict[str, RunNote]:
    keys = {field.name for field in fields(RunNote)}
    notes = {}
    for run_id, entry in _read_object(path).items():
        if not isinstance(entry, dict) or not set(entry) <= keys:
            raise ValueError(
                f"{path}: the note of {run_id} must be an object with keys of "
                f"{', '.join(sorted(keys))}"
            )
        notes[run_id] = RunNote(**{key: entry.get(key) for key in keys})
    return notes


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("records", type=Path, nargs="*", metavar="run_record.json")
    parser.add_argument("--log", type=Path, required=True, help="the log of the campaign")
    parser.add_argument("--notes", type=Path, required=True, help="notes per run (JSON)")
    args = parser.parse_args(argv)
    try:
        if not args.log.is_file():  # the campaign reads a missing log as empty; the table must not
            raise ValueError(f"there is no log file {args.log}")
        text = table(
            [_read_object(path) for path in args.records],
            read_log(args.log),
            read_notes(args.notes),
        )
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if hasattr(sys.stdout, "reconfigure"):  # a redirected Windows console is not UTF-8
        sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
