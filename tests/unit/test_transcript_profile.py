"""Tests of ``scripts/transcript_profile.py``, on transcripts written by the real writer."""

import importlib.util
import json
import sys
from pathlib import Path

from cfdagent.agents.transcript import TRANSCRIPT_FILE, TranscriptWriter
from cfdagent.llm.client import ChatResult, ToolCall, Usage
from cfdagent.rundir import RunDir

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "transcript_profile.py"


def load():
    spec = importlib.util.spec_from_file_location("transcript_profile", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["transcript_profile"] = module
    spec.loader.exec_module(module)
    return module


tp = load()


def result(content=None, *calls, usage=None, finish_reason="tool_calls") -> ChatResult:
    return ChatResult(
        content=content,
        tool_calls=list(calls),
        usage=usage,
        parsed=None,
        raw={},
        finish_reason=finish_reason,
    )


def assistant_echo(name: str, call_id: str, arguments: str) -> dict:
    function = {"name": name, "arguments": arguments}
    return {"role": "assistant", "tool_calls": [{"id": call_id, "function": function}]}


def tool(call_id: str, content: str) -> dict:
    return {"role": "tool", "tool_call_id": call_id, "content": content}


class Recorder:
    def __init__(self, tmp_path):
        self.path = tmp_path / TRANSCRIPT_FILE
        self.writer = TranscriptWriter(RunDir(tmp_path))

    def add(self, new_messages, reply, *, stage="analyst", pass_no=0, attempt=1, error=None):
        self.writer.append(
            stage, stage, attempt, "m", new_messages, reply, error=error, pass_no=pass_no
        )

    def lines(self) -> list[str]:
        return self.path.read_text(encoding="utf-8").splitlines()


def test_profile_attributes_tool_results_by_name(tmp_path):
    rec = Recorder(tmp_path)
    rec.add(
        [{"role": "system", "content": "S" * 10}, {"role": "user", "content": "U" * 20}],
        result(
            "think",
            ToolCall("a", "read_file", {"path": "case/log"}),
            ToolCall("b", "calculator", {"expression": "1"}),
            usage=Usage(2000, 30, 7, 1536),
        ),
    )
    rec.add(
        [
            tool("a", "r" * 100),
            tool("b", "c" * 5),
            tool("zz", "?" * 3),
            assistant_echo("list_dir", "n", "{}"),
            tool("n", "l" * 4),
        ],
        result("done", finish_reason="stop", usage=Usage(2500, 4, None)),
    )
    first, second = tp.profile(rec.lines())

    arguments = len(json.dumps({"path": "case/log"})) + len(json.dumps({"expression": "1"}))
    assert first.new_chars == {"system": 10, "user": 20, "assistant": 5 + arguments}
    assert first.reply_tools == [("read_file", "case/log"), ("calculator", "")]
    assert (first.stage, first.pass_no, first.attempt) == ("analyst", 0, 1)
    assert (first.prompt_tokens, first.cached_tokens) == (2000, 1536)
    assert (first.completion_tokens, first.reasoning_tokens) == (30, 7)
    assert second.new_chars == {
        "tool:read_file": 100,
        "tool:calculator": 5,
        "tool:?": 3,
        "tool:list_dir": 4,
        "assistant": 2 + 4,
    }
    assert second.reply_tools == []
    assert (second.prompt_tokens, second.cached_tokens, second.reasoning_tokens) == (
        2500,
        None,
        None,
    )


def test_profile_history_is_cumulative_per_stage_and_pass(tmp_path):
    rec = Recorder(tmp_path)
    call = ToolCall("a", "read_file", {"path": "x"})
    arguments = len(json.dumps({"path": "x"}))
    rec.add([{"role": "user", "content": "u" * 50}], result("abc", call), stage="mesh")
    rec.add([tool("a", "t" * 200)], None, stage="mesh", error="busy")
    # A reply cut off at the output limit is discarded: it never becomes part of the history.
    rec.add([], result("z" * 900, finish_reason="length"), stage="mesh")
    rec.add(
        [{"role": "user", "content": "n" * 7}], result("ok", finish_reason="stop"), stage="mesh"
    )
    rec.add([{"role": "user", "content": "v" * 11}], None, stage="analyst")
    rec.add([{"role": "user", "content": "w" * 13}], None, stage="mesh", pass_no=1)

    rows = tp.profile(rec.lines())

    sent_second = 50 + 3 + arguments + 200
    assert [r.history_chars for r in rows] == [
        50,
        sent_second,
        sent_second,
        sent_second + 7,
        11,
        13,
    ]
    assert rows[1].prompt_tokens is None and rows[1].completion_tokens is None


def test_profile_counts_clipped_text_as_a_lower_bound_and_reads_old_transcripts():
    line = {
        "stage": "mesh",
        "pass_no": 0,
        "attempt": 2,
        "new_messages": [
            {"role": "user", "content": "q" * 40 + "...[12345 more characters not stored]"}
        ],
        "reply": None,
        "usage": {"prompt_tokens": 9, "completion_tokens": 1, "reasoning_tokens": 0},
    }
    [row] = tp.profile([json.dumps(line), "", "\n"])
    assert row.new_chars == {"user": 40}
    assert row.history_chars == 40
    assert row.prompt_tokens == 9 and row.cached_tokens is None


def test_cli_prints_rows_totals_and_the_lower_bound_note(tmp_path, capsys):
    rec = Recorder(tmp_path)
    rec.add(
        [{"role": "user", "content": "u" * 5}],
        result(None, ToolCall("a", "read_file", {"path": "case/U"}), usage=Usage(1000, 20, 3, 64)),
    )
    rec.add(
        [tool("a", "t" * 9)],
        result("fin", finish_reason="stop", usage=Usage(1100, 5, None, 960)),
    )
    assert tp.main([str(rec.path)]) == 0
    out = capsys.readouterr().out
    assert "read_file case/U" in out
    assert "lower bound" in out and "20,000" in out
    total = next(row for row in out.splitlines() if row.startswith("total analyst"))
    assert "calls=2" in total and "input=2100" in total and "cached=1024" in total
    assert "output=25" in total
    history = 5 + len(json.dumps({"path": "case/U"})) + 9
    assert f"largest_history={history}" in total
    assert "passed 200,000 characters: no" in out


def test_cli_says_when_cached_tokens_were_not_recorded(tmp_path, capsys):
    line = {
        "stage": "mesh",
        "pass_no": 0,
        "attempt": 1,
        "new_messages": [{"role": "user", "content": "q" * 200_001}],
        "reply": None,
        "usage": {"prompt_tokens": 9, "completion_tokens": 1, "reasoning_tokens": 0},
    }
    path = tmp_path / "old.jsonl"
    path.write_text(json.dumps(line) + "\n", encoding="utf-8")
    assert tp.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "cached=not recorded" in out
    assert "passed 200,000 characters: yes" in out
