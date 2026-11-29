"""Show where the tokens of a run's LLM transcript went.

Usage:

    uv run python scripts/transcript_profile.py <llm_transcript.jsonl>

It prints one row per transcript line (one model call) and the totals of each stage. A
conversation is the lines of one ``(stage, pass_no)``. ``history`` is the size of the
conversation as it stood when the call was sent, counted as the stage loop counts it (message
text and tool-call arguments) and **before any trimming**: the transcript holds each message as
it was first sent. A reply the loop discarded (cut off, or withheld) is not part of it.

The transcript clips each text at 20,000 characters (and clips harder, or drops the new
messages, when a line is too long), so every character count here is a lower bound.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from cfdagent.agents.loop import CONTEXT_CHAR_LIMIT

# What the transcript writer appends to a text it clipped; it is not part of the message.
_CLIP_MARK = re.compile(r"\.\.\.\[\d+ more characters not stored\]\Z")
_MAX_SHOWN_PATH = 120
LOWER_BOUND_NOTE = (
    "Character counts are lower bounds: the transcript clips each text at 20,000 characters."
)


@dataclass(frozen=True)
class CallRow:
    """One model call. A token count is ``None`` when the transcript does not hold it;
    ``cached_tokens`` is ``None`` in transcripts written before it was recorded. ``new_chars``
    is the text the line added to the conversation, by source; its ``assistant`` entry counts
    the reply of this call too. ``history_chars`` is what was sent with this call."""

    stage: str
    pass_no: int
    attempt: int
    prompt_tokens: int | None
    cached_tokens: int | None
    completion_tokens: int | None
    reasoning_tokens: int | None
    reply_tools: list[tuple[str, str]]
    new_chars: dict[str, int]
    history_chars: int


def _chars(text: str | None) -> int:
    return len(_CLIP_MARK.sub("", text)) if text else 0


def _path_argument(arguments: str) -> str:
    try:
        parsed = json.loads(arguments)
    except (json.JSONDecodeError, RecursionError):
        return ""
    path = parsed.get("path") if isinstance(parsed, dict) else None
    return path if isinstance(path, str) else ""


def profile(lines: Iterable[str]) -> list[CallRow]:
    """One row for each non-empty transcript line, in order."""
    rows: list[CallRow] = []
    history: dict[tuple[str, int], int] = {}
    tool_names: dict[tuple[str, int], dict[str, str]] = {}  # tool_call_id -> tool name
    for line in lines:
        if not line.strip():
            continue
        entry = json.loads(line)
        key = (entry["stage"], entry.get("pass_no", 0))
        names = tool_names.setdefault(key, {})
        new_chars: dict[str, int] = {}

        def count(source: str, chars: int, added: dict[str, int] = new_chars) -> None:
            if chars:
                added[source] = added.get(source, 0) + chars

        for message in entry.get("new_messages") or []:
            calls = message.get("tool_calls") or []
            for call in calls:
                names[call.get("id")] = call.get("name") or call.get("function", {}).get("name")
            role = message.get("role")
            source = role
            if role == "tool":
                source = f"tool:{names.get(message.get('tool_call_id'), '?')}"
            arguments = sum(
                _chars(call.get("arguments") or call.get("function", {}).get("arguments"))
                for call in calls
            )
            count(source, _chars(message.get("content")) + arguments)
        sent = history.get(key, 0) + sum(new_chars.values())

        reply = entry.get("reply") or {}
        calls = reply.get("tool_calls") or []
        reply_chars = _chars(reply.get("content")) + sum(_chars(c.get("arguments")) for c in calls)
        count("assistant", reply_chars)
        # As in the loop: these replies are billed but never added to the conversation.
        finish = reply.get("finish_reason")
        discarded = finish == "length" or (finish == "content_filter" and not calls)
        history[key] = sent if discarded else sent + reply_chars
        reply_tools = []
        for call in calls:
            names[call.get("id")] = call.get("name")
            reply_tools.append((call.get("name"), _path_argument(call.get("arguments") or "")))

        usage = entry.get("usage") or {}
        rows.append(
            CallRow(
                stage=entry["stage"],
                pass_no=key[1],
                attempt=entry.get("attempt", 0),
                prompt_tokens=usage.get("prompt_tokens"),
                cached_tokens=usage.get("cached_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                reasoning_tokens=usage.get("reasoning_tokens"),
                reply_tools=reply_tools,
                new_chars=new_chars,
                history_chars=sent,
            )
        )
    return rows


def _shown(value: int | None) -> str:
    return "-" if value is None else str(value)


def _printable(text: str) -> str:
    """Text a model wrote, safe to print on any console."""
    text = text[:_MAX_SHOWN_PATH]
    return "".join(ch if ch.isascii() and ch.isprintable() else "?" for ch in text)


def _row_text(number: int, row: CallRow) -> str:
    added = " ".join(f"{source}={chars}" for source, chars in row.new_chars.items())
    tools = ", ".join(_printable(f"{name} {path}".strip()) for name, path in row.reply_tools)
    return (
        f"{number:>3} {row.stage} pass={row.pass_no} attempt={row.attempt} "
        f"input={_shown(row.prompt_tokens)} cached={_shown(row.cached_tokens)} "
        f"output={_shown(row.completion_tokens)} reasoning={_shown(row.reasoning_tokens)} "
        f"history={row.history_chars}\n      new: {added or '-'}\n      tools: {tools or '-'}"
    )


def _total_text(label: str, rows: Sequence[CallRow]) -> str:
    def total(values: Iterable[int | None]) -> int:
        return sum(v for v in values if v is not None)

    recorded = [r.cached_tokens for r in rows if r.cached_tokens is not None]
    return (
        f"total {label}: calls={len(rows)} "
        f"input={total(r.prompt_tokens for r in rows)} "
        f"cached={sum(recorded) if recorded else 'not recorded'} "
        f"output={total(r.completion_tokens for r in rows)} "
        f"reasoning={total(r.reasoning_tokens for r in rows)} "
        f"calls_without_usage={sum(r.prompt_tokens is None for r in rows)} "
        f"largest_history={max(r.history_chars for r in rows)}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("transcript", type=Path, help="an llm_transcript.jsonl file")
    args = parser.parse_args(argv)
    with open(args.transcript, encoding="utf-8") as handle:
        rows = profile(handle)
    if not rows:
        print("the transcript has no calls")
        return 0
    print(LOWER_BOUND_NOTE)
    for number, row in enumerate(rows, start=1):
        print(_row_text(number, row))
    for stage in dict.fromkeys(row.stage for row in rows):
        print(_total_text(stage, [row for row in rows if row.stage == stage]))
    print(_total_text("all", rows))
    passed = "yes" if max(r.history_chars for r in rows) > CONTEXT_CHAR_LIMIT else "no"
    print(f"A conversation passed {CONTEXT_CHAR_LIMIT:,} characters: {passed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
