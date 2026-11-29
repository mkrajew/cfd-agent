"""The gated stage loop: one agent, tools, a deterministic gate, bounded attempts.

How a stage runs (design 6.2, 6.5)
----------------------------------
The conversation starts with the stage's system prompt and opening message. The model works with
its tools and calls ``check_stage`` when it believes the work is complete; that runs the stage's
gate on the current attempt directory and counts as one *attempt*. A passing gate ends the stage
(the loop then promotes the attempt). A failing gate returns its errors to the model as the tool
result and a fresh attempt directory is prepared. If the model replies without any tool call and
no gate has passed, the loop runs the gate itself, which also counts as an attempt, and sends the
errors back as a user message.

A stage may ask its agent for a diagnosis of every failed attempt (``Stage.diagnosis_request``).
Right after the gate's errors have been shown to the model, the loop then spends one more model turn
without tools: the text of the reply becomes ``AttemptRecord.diagnosis`` of the attempt that failed,
also for the last attempt, after which the stage ends. The turn is billed, logged under the failed
attempt's number and not charged to the next attempt's turns or time. A stage that returns no
question gets no extra turn. A stage whose failures no other attempt can fix says so with
``Stage.retry_after_failure``; the loop then ends the stage after the diagnosis.

A stage ends, with a reason, when: the gate passes; ``max_attempts_per_stage`` gates have failed;
``max_turns_per_attempt`` model turns (or the stage's own limit in
``max_turns_per_attempt_by_stage``) pass without a check; the run's wall-clock budget is used;
the cost limit is exceeded; or the model service fails for good. A ``SchemaError`` is a
programming error and propagates, as does any exception from the gate itself.

Blank replies
-------------
A reply with no text and no tool call is answered with a nudge (``MAX_BLANK_NUDGES`` times in a
row, each firmer than the last). If the model is still blank, a reply is read as "done" and the gate
runs, unless the attempt has seen no work at all (only blank replies): then the conversation is
rolled back to where the blank streak began and asked again, without using one of the stage's
attempts, at most ``MAX_FREE_RESTARTS`` times per stage. Each such restart is counted in
``StageRecord.free_restarts``; the attempt numbers stay the numbers of gate runs. The wall-clock
limit, the cost limit and the caps above still bound the total.

Model errors
------------
A reply that arrives but is unusable (cut off, no choices, malformed, failing a schema) costs one
*turn* and is reported to the model; it is not an attempt. A transport error that is worth
retrying is retried twice with a growing pause (the injectable ``ctx.sleep``) and does not count
as a turn; after that, or at once for a permanent error, the stage fails. Every reply's usage is
billed to ``ctx.cost`` (an unknown usage is estimated from text length), also for unusable
replies.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

from pydantic import BaseModel

from cfdagent.agents.routing import RouteRequest, fix_request_text
from cfdagent.agents.stage import Stage, StageContext, seeded_files_text
from cfdagent.agents.tools import (
    NoArgs,
    Tool,
    ToolRegistry,
    builtin_tools,
    truncate_utf8,
)
from cfdagent.errors import AgentInputError, ToolFailure, as_gate
from cfdagent.gates import GateResult
from cfdagent.llm.client import (
    ChatResult,
    LLMError,
    LLMTransportError,
    StructuredOutputError,
    ToolCall,
    TruncatedOutputError,
    Usage,
    assistant_message,
    strict_schema,
)
from cfdagent.llm.cost import CostLimitExceeded
from cfdagent.record import MAX_SERVED_MODEL_CHARS, AttemptRecord, StageRecord, redact
from cfdagent.rundir import DEFAULT_WRITE_BYTES, MAX_DEPTH, UnsafePath

CONTEXT_CHAR_LIMIT = 200_000  # estimated size of the messages above which old tool output goes
# Trimming then goes down to this in one batch. Rewriting an old message ends the prefix the
# model service has cached (cached input is much cheaper), so history is rewritten rarely.
CONTEXT_LOW_WATER_CHARS = 120_000
KEEP_LAST_MESSAGES = 6  # never elided
ELIDED = "[output elided to save context]"
CHECK_ERROR_BYTES = 4096  # gate errors returned to the model
TRANSPORT_RETRIES = 2
BACKOFF_S = (2.0, 8.0)  # pause before the first and the second retry
CHECK_TOOL = "check_stage"
# A reply with no text and no tool call is not a "done": some models end a turn like that in the
# middle of their work. It is answered with a nudge, at most this many times in a row; the next
# blank reply is read as "done" and the checks are run, as for any reply without a tool call.
# A nudged blank reply does not count against ``max_turns_per_attempt`` (it is still billed).
# Live runs showed streaks of three blank replies, so two nudges were too few; each further blank
# reply costs few completion tokens, and a stuck model is still stopped after this many.
MAX_BLANK_NUDGES = 4
# An attempt in which the model sent nothing but blank replies (no tool call, no text) did no work
# the gate could judge. Instead of being run through the gate and spent, the conversation goes
# back to where the blank streak began, at most this many times per stage. The total number of
# blank replies a stage can cost is therefore bounded:
# (MAX_BLANK_NUDGES + 1) * (MAX_FREE_RESTARTS + max_attempts_per_stage).
MAX_FREE_RESTARTS = 2
CUT_OFF_ADVICE = (
    "Reason briefly, then call tools with SMALLER arguments: split the work into several "
    "smaller files; do not put everything into one huge file."
)
# Put before the errors of a gate that reports exactly what the previous attempt's gate reported.
SAME_PROBLEM = "This is the same problem as in the previous attempt; it was not fixed:"
# A model that goes in circles asks the same question again and again (live runs showed one
# directory listing requested ten times) and spends the attempt's turns without writing its files.
# A call that repeats an earlier call of the same attempt and returns the same output is still
# answered, but the note below is appended: the model learns that the answer is not new.
REPEATED_CALL_NOTE = (
    "Note: you already made this exact call in this attempt; its result has not changed. Do not "
    "repeat calls: use what you have, write the files of this stage and call check_stage."
)
# The model cannot see how many turns an attempt has left. When this many are left (and the limit
# is larger than the number), the last tool result of the turn carries a warning; one warning for
# each number per attempt. An attempt that runs out of turns fails the stage.
TURNS_LEFT_WARNINGS = (10, 3)
TURNS_LEFT_NOTE = (
    "Turns left in this attempt without a check: {left} of {limit}. Write the files of this "
    "stage now and call {check}; an attempt that runs out of turns fails the stage."
)
MAX_REASON_CHARS = 1500
MAX_ECHOED_ERROR_CHARS = 600
DIAGNOSIS_TOOL_ANSWER = "not run: this turn is for the diagnosis; reply with plain text"
DIAGNOSIS_INVALID = (
    "Your last reply could not be used: {problem}. This turn has no tools: reply again with only "
    "the JSON object that matches the required schema, with no markdown and no other text."
)
UNCHANGED_FIX_PASS = (
    "this pass was asked to change the files of this stage because {reason}, but no file was "
    "changed; the same work would fail the same way: change what the fix request names, then "
    "call check_stage"
)
DIAGNOSIS_RESUME = (
    "Your diagnosis is recorded. Continue with attempt {n} of {limit}, in {directory}."
)


FINGERPRINT_MAX_BYTES = DEFAULT_WRITE_BYTES  # a larger file is fingerprinted by size and mtime
FINGERPRINT_CHUNK = 65536


def _fingerprint(path: Path) -> str:
    """A hash of the content of the regular file ``path``, or a marker (``large:`` or
    ``unreadable:``, with size and modification time) when it is too big or cannot be read. Never
    follows a link, never blocks on a FIFO, never reads more than ``FINGERPRINT_MAX_BYTES``."""
    try:
        info = os.lstat(path)
        marker = f"{info.st_size}:{info.st_mtime_ns}"
        if not stat.S_ISREG(info.st_mode):
            return f"unreadable:{marker}"
        if info.st_size > FINGERPRINT_MAX_BYTES:
            return f"large:{marker}"
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        flags |= getattr(os, "O_BINARY", 0) | getattr(os, "O_CLOEXEC", 0)
        fd = os.open(path, flags)
        try:
            opened = os.fstat(fd)
            if not stat.S_ISREG(opened.st_mode):
                return f"unreadable:{marker}"
            digest = hashlib.sha256()
            total = 0
            with os.fdopen(fd, "rb", closefd=False) as handle:
                while chunk := handle.read(FINGERPRINT_CHUNK):
                    total += len(chunk)
                    if total > FINGERPRINT_MAX_BYTES:  # it grew after the lstat
                        return f"large:{marker}"
                    digest.update(chunk)
            return digest.hexdigest()
        finally:
            os.close(fd)
    except OSError:
        return f"unreadable:{path.name}"


@dataclass(frozen=True)
class StageOutcome:
    """Result of ``run_stage``: ``attempts`` is the number of gate runs, ``errors`` the errors of
    the last failed gate (empty on success) and ``reason`` why a failed stage ended. ``route`` is
    the stage's request for a fix in an earlier stage (``Stage.route_after_failure``); only a stage
    that failed its gate has one, never one that ran into a cost, time or turn limit."""

    ok: bool
    attempts: int
    errors: list[str] = field(default_factory=list)
    reason: str | None = None
    route: RouteRequest | None = None


@dataclass(frozen=True)
class SeededAttempt:
    """A first attempt directory that was seeded with the stage's earlier files before the loop
    started (``Stage.seed_from_canonical``): ``path`` is the directory, ``carried`` the files in it
    as run-relative paths. The loop uses the directory as it is and does not create it again."""

    path: Path
    carried: list[str]


def message_chars(message: dict) -> int:
    """Rough size of one chat message: its text plus the text of its tool-call arguments."""
    total = len(message.get("content") or "")
    for call in message.get("tool_calls") or []:
        total += len(call.get("function", {}).get("arguments") or "")
    return total


def _elide_old_outputs(messages: list[dict]) -> None:
    """When the estimated size of the conversation is above ``CONTEXT_CHAR_LIMIT``, replace the
    content of the oldest tool results, in place, until it is at most ``CONTEXT_LOW_WATER_CHARS``
    or nothing is left to replace. The newest ``KEEP_LAST_MESSAGES`` messages and everything that
    is not a tool result are kept."""
    total = sum(message_chars(m) for m in messages)
    if total <= CONTEXT_CHAR_LIMIT:
        return
    for message in messages[:-KEEP_LAST_MESSAGES]:
        content = message.get("content")
        if (
            message.get("role") == "tool"
            and isinstance(content, str)
            and len(content) > len(ELIDED)
        ):
            total -= len(content) - len(ELIDED)
            message["content"] = ELIDED
            if total <= CONTEXT_LOW_WATER_CHARS:
                return


@contextmanager
def internal(what: str) -> Iterator[None]:
    """Run bookkeeping that is not the model's business.

    ``RunDirError`` and friends are ``AgentInputError``s, which a tool call would show to the
    model as text. Here they mean the run's own files misbehave, so they become ``ToolFailure``
    and propagate to the orchestrator.
    """
    try:
        yield
    except AgentInputError as exc:
        raise ToolFailure(f"{what} failed: {exc}") from exc


def short(text: object, limit: int = MAX_ECHOED_ERROR_CHARS) -> str:
    text = str(text)
    return text if len(text) <= limit else text[:limit] + "..."


class ModelConversation:
    """One conversation with the model of one agent: the message history, the model calls, their
    billing and logging, and the reasons that stop a stage (wall clock, cost, a failed service).

    ``_StageRun`` builds the gated stage loop on it; the Planner builds its two phases on it.
    Subclasses count ``attempts`` (the number shown in the transcript is ``attempts + 1``).
    """

    def __init__(self, ctx: StageContext, stage_name: str, agent: str) -> None:
        self.ctx = ctx
        self.stage_name = stage_name
        self.agent = agent
        self.limits = ctx.config.limits
        self.model = ctx.config.models[agent]
        self.messages: list[dict] = []
        self.registry = ToolRegistry()
        self.attempts = 0  # gate runs so far
        self.turns = 0  # model turns since the last gate run
        self.abort: str | None = None  # why the stage must stop, if it must
        self.logged = 0  # messages already written to the transcript
        self.last_problem: str | None = None  # what the last unusable reply was reported as
        self.last_error: LLMError | None = None  # the error behind ``last_problem``
        self.last_errors: list[str] = []  # the errors of the last failed attempt
        self.log_attempt: int | None = None  # transcript label override (the diagnosis turn)
        self.record = StageRecord(name=stage_name, ok=False, pass_no=ctx.pass_no)
        ctx.record.stages.append(self.record)

    def _time_left(self) -> float:
        return self.ctx.remaining_s()

    def _wall_clock_reason(self) -> str:
        return (
            f"wall-clock limit of {self.limits.wall_clock_s:.0f} s reached during stage "
            f"{self.stage_name!r}"
        )

    def _progress(self) -> None:
        if self.ctx.on_progress is not None:
            with internal("saving the run record"):
                self.ctx.on_progress(self.stage_name)

    # ------------------------------------------------------------------ the model

    def _fail(self, reason: str, route: RouteRequest | None = None) -> StageOutcome:
        self.record.ok = False
        return StageOutcome(
            ok=False,
            attempts=self.attempts,
            errors=list(self.last_errors),
            reason=redact(reason, MAX_REASON_CHARS),
            route=route,
        )

    def _prompt_chars(
        self, response_schema: type[BaseModel] | None = None, with_tools: bool = True
    ) -> int:
        total = sum(message_chars(m) for m in self.messages)
        if with_tools:
            total += len(json.dumps(self.registry.schemas()))
        if response_schema is not None:
            total += len(json.dumps(strict_schema(response_schema.model_json_schema())))
        return total

    def _bill(self, usage: Usage | None, prompt_chars: int, completion_chars: int) -> None:
        try:
            self.ctx.cost.add(usage, prompt_chars, completion_chars)
        except CostLimitExceeded as exc:
            self.abort = f"cost limit: {exc}"

    def _note_served_model(self, name: str | None) -> None:
        """Add the model that answered to the run record, once."""
        if not name:
            return
        name = redact(name, MAX_SERVED_MODEL_CHARS)  # as the record will store it
        served = self.ctx.record.served_models
        if name not in served:
            self.ctx.record.served_models = [*served, name]  # assigned, so it is validated

    def _log(self, sent: int, result: ChatResult | None, error: str | None = None) -> None:
        self.ctx.transcript.append(
            self.stage_name,
            self.agent,
            self.log_attempt if self.log_attempt is not None else self.attempts + 1,
            self.model.deployment,
            self.messages[self.logged : sent],
            result,
            error=error,
            pass_no=self.ctx.pass_no,
        )
        self.logged = sent

    def _ask(
        self, *, response_schema: type[BaseModel] | None = None, with_tools: bool = True
    ) -> ChatResult | None:
        """One model turn. Returns the reply, or ``None`` when there is none to act on: the
        problem was reported to the model as a user message (and kept in ``last_problem``), or
        ``self.abort`` is set.

        With ``response_schema`` the reply must validate against it (``result.parsed``);
        ``with_tools=False`` sends no tool definitions.
        """
        _elide_old_outputs(self.messages)
        self.last_problem = None
        self.last_error = None
        retries = 0
        while True:
            if self._time_left() <= 0:
                self.abort = self._wall_clock_reason()
                return None
            sent = len(self.messages)
            prompt_chars = self._prompt_chars(response_schema, with_tools)
            try:
                result = self.ctx.backend.chat(
                    self.messages,
                    self.model,
                    tools=self.registry.schemas() if with_tools else None,
                    response_schema=response_schema,
                )
            except LLMTransportError as exc:
                self._log(sent, None, error=f"{type(exc).__name__}: {exc}")
                if exc.retryable and retries < TRANSPORT_RETRIES:
                    self.ctx.sleep(BACKOFF_S[retries])
                    retries += 1
                    continue
                status = f"HTTP {exc.status_code}" if exc.status_code else "no HTTP status"
                again = f" after {retries} retries" if retries else ""
                self.abort = f"the model service failed{again} ({status}): {redact(str(exc), 300)}"
                return None
            except LLMError as exc:
                self.turns += 1
                raw = getattr(exc, "raw_text", "") or ""
                self._bill(exc.usage, prompt_chars, len(raw))
                self._log(sent, None, error=f"{type(exc).__name__}: {exc}")
                if self.abort is None:
                    self.last_error = exc
                    self.last_problem = self._unusable_text(exc)
                    self.messages.append({"role": "user", "content": self.last_problem})
                return None
            self.turns += 1
            self._note_served_model(result.served_model)
            completion = len(result.content or "") + sum(
                len(json.dumps(call.arguments)) for call in result.tool_calls
            )
            self._bill(result.usage, prompt_chars, completion)
            self._log(sent, result)
            if self.abort is not None:
                return None
            if result.finish_reason == "length" or (
                result.finish_reason == "content_filter" and not result.tool_calls
            ):
                # Not usable: a tool call cut off by the length limit may be incomplete in
                # meaning even when its JSON parses, and an empty reply has nothing to act on.
                # The reply is not echoed into the history, so no tool call is left unanswered.
                self.last_problem = self._discarded_text(result)
                self.messages.append({"role": "user", "content": self.last_problem})
                return None
            self.messages.append(assistant_message(result))
            self.logged = len(self.messages)  # the echo is already in the transcript as the reply
            return result

    def _discarded_text(self, result: ChatResult) -> str:
        if result.finish_reason == "length":
            return (
                "Your last reply was cut off at the output limit and was discarded, so none of "
                "it was done. " + CUT_OFF_ADVICE
            )
        return (
            "Your last reply was withheld by the content filter and was discarded. Reply "
            "again with a shorter, plainer answer or a tool call."
        )

    def _unusable_text(self, exc: LLMError) -> str:
        if isinstance(exc, TruncatedOutputError):
            return (
                "Your last reply could not be used: it was cut off at the output limit. "
                + CUT_OFF_ADVICE
            )
        return (
            f"Your last reply could not be used ({type(exc).__name__}: {short(exc)}). Reply "
            "again with a valid tool call or a final answer."
        )


class _StageRun(ModelConversation):
    """The state of one ``run_stage`` call."""

    def __init__(self, stage: Stage, ctx: StageContext) -> None:
        super().__init__(ctx, stage.name, stage.agent)
        self.stage = stage
        self.passed = False
        self.exhausted = False
        self.no_retry = False  # the stage ended because the stage said a retry cannot help
        # failed attempt, question, schema of a structured reply (None: free text)
        self.diagnosis_due: tuple[AttemptRecord, str, type[BaseModel] | None] | None = None
        # A pass that a fix request started must change at least one file of its own (see
        # ``_unchanged_fix_pass``): the files at the start of the attempt, and whether any attempt
        # of the pass has changed them yet.
        self.tracking_changes = False
        self.files_at_start: dict[str, str] = {}
        self.files_changed = False
        self.blank_replies = 0  # blank replies in a row, answered with a nudge
        self.blank_streak_start = 0  # index of the first blank reply of the current streak
        self.did_work = False  # the model has sent a tool call or text in this attempt
        self.free_restarts = 0  # restarts after a blank-only attempt, for the whole stage
        self.attempt_dir = Path()
        self.attempt_started = 0.0
        # tool name and normalised arguments -> hash of the output, for the calls of this attempt
        self.answered: dict[tuple[str, str], str] = {}
        self.warned_left: set[int] = set()  # the turns-left warnings already given in this attempt

    # ------------------------------------------------------------------ attempts and tools

    def _relative(self, path: Path) -> str:
        return self.ctx.run.relative(path) + "/"

    def _start_attempt(
        self, previous_dir: Path | None = None, seeded: SeededAttempt | None = None
    ) -> list[str]:
        """Prepare the directory of the next attempt. With ``previous_dir`` (a retry) and repair
        mode ``in_place`` the agent's files of that attempt are carried over; the files carried
        (run-relative) are returned. With ``seeded`` (the first attempt of a routed pass) the
        directory exists already and holds the seed: it is kept, and the stage's inputs are added
        around it."""
        number = self.attempts + 1
        carried: list[str] = []
        with internal("preparing the attempt directory"):
            if seeded is None:
                self.attempt_dir = self.ctx.run.attempt_dir(
                    self.stage.name, number, self.ctx.pass_no
                )
            else:
                self.attempt_dir = self._seeded_directory(seeded)
            self.stage.prepare_attempt(self.ctx, self.attempt_dir)
            if previous_dir is not None and self.ctx.config.repair_mode == "in_place":
                carried = self.stage.carry_over(self.ctx, previous_dir, self.attempt_dir)
        self.attempt_started = self.ctx.clock()
        self.turns = 0
        self.did_work = False
        self.answered = {}
        self.warned_left = set()
        registry = ToolRegistry()
        for tool in builtin_tools(self.ctx.run, self.stage.scope):
            registry.add(tool)
        registry.add(
            Tool(
                CHECK_TOOL,
                "Run the automatic checks on the current attempt directory. Call it only when "
                "the work is complete: every call uses one of a few attempts. Returns the list "
                "of problems to fix, or confirms that the stage passed.",
                NoArgs,
                lambda _args: self._check(),
            )
        )
        with internal("building the stage tools"):
            extra = self.stage.extra_tools(self.ctx, self.attempt_dir)
        for tool in extra:
            registry.add(tool)
        self.registry = registry
        if self.tracking_changes:
            self.files_at_start = self._writable_files()
        return carried

    def _writable_files(self) -> dict[str, str]:
        """The files of the attempt directory that the stage's scope lets the agent write, as
        path inside the directory -> a fingerprint of the content.

        The directory is hostile input (``rundir``): the walk lists entries without following
        links, descends only into real directories (to ``MAX_DEPTH``), and never opens anything
        but a regular file. A FIFO, a device or a link is left out. A file is opened with
        ``O_NOFOLLOW`` and ``O_NONBLOCK``, checked again with ``fstat`` and hashed in chunks;
        one larger than ``FINGERPRINT_MAX_BYTES`` or one that cannot be read gets a marker built
        from its size and modification time, so that it is never read whole and never taken for
        an absent file."""
        found: dict[str, str] = {}
        root = self.attempt_dir
        stack = [(root, 0)]
        while stack:
            directory, depth = stack.pop()
            try:
                entries = list(os.scandir(directory))
            except OSError:
                continue
            for entry in entries:
                path = Path(entry.path)
                try:
                    if entry.is_symlink() or getattr(entry, "is_junction", lambda: False)():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if depth < MAX_DEPTH:
                            stack.append((path, depth + 1))
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue  # a FIFO, socket or device
                    if not self.stage.scope.can_write(self.ctx.run.relative(path)):
                        continue
                except (OSError, UnsafePath):
                    continue
                found[path.relative_to(root).as_posix()] = _fingerprint(path)
        return found

    def _unchanged_fix_pass(self, result: GateResult) -> GateResult:
        """``result``, or a failure when it passed in a pass that a fix request started and no file
        the agent may write has changed since the pass began: the same files would fail again for
        the same reason that sent the run back. The comparison is made before the gate runs, so
        the files a gate writes do not count. Only a pass that was seeded with the stage's earlier
        files is checked (repair mode ``in_place``); in mode ``fresh`` nothing is seeded, there is
        no baseline, and the check does not apply."""
        if result.ok and self.tracking_changes and not self.files_changed:
            reason = short(self.ctx.fix_request.reason.strip(), 400) if self.ctx.fix_request else ""
            message = UNCHANGED_FIX_PASS.format(reason=reason or "of the request")
            return replace(result, ok=False, errors=[message])
        return result

    def _seeded_directory(self, seeded: SeededAttempt) -> Path:
        """The directory of a seeded first attempt, after checking that it is the one the loop would
        have made itself (the stage, attempt 1, the pass of the context)."""
        expected = self.ctx.run.path(f"attempts/{self.stage.name}-p{self.ctx.pass_no}-1")
        if self.attempts != 0 or self.ctx.pass_no < 1 or Path(seeded.path) != expected:
            raise ToolFailure(
                f"the seeded attempt directory {seeded.path} is not the first attempt of pass "
                f"{self.ctx.pass_no} of stage {self.stage.name!r}"
            )
        return expected

    def _turn_limit(self) -> int:
        """Model turns allowed per attempt: the stage's own limit if the configuration has one."""
        by_stage = self.limits.max_turns_per_attempt_by_stage
        return by_stage.get(self.stage.name, self.limits.max_turns_per_attempt)

    def _attempt_note(self) -> str:
        return (
            f"This is attempt {self.attempts + 1} of {self.limits.max_attempts_per_stage}. "
            f"Work in the attempt directory {self._relative(self.attempt_dir)} (paths are "
            "relative to the run directory). When the work is complete, call check_stage."
        )

    def _check(self) -> str:
        """Run the gate once; the text returned is the tool result (or the user message)."""
        if self._time_left() <= 0:
            self.abort = self._wall_clock_reason()
            return "The run's time budget is used up; the stage stops here."
        if self.tracking_changes and not self.files_changed:
            self.files_changed = self._writable_files() != self.files_at_start
        # An AgentInputError from the gate is the agent's work being wrong: a failed attempt.
        result = as_gate(lambda: self.stage.execute_and_gate(self.ctx, self.attempt_dir))
        result = self._unchanged_fix_pass(result)
        seconds = max(0.0, self.ctx.clock() - self.attempt_started)
        self.attempts += 1
        errors = [] if result.ok else [str(e) for e in result.errors]
        if not result.ok and not errors:
            errors = ["the checks failed without a message"]
        self.record.attempts.append(
            AttemptRecord(n=self.attempts, ok=result.ok, errors=errors, seconds=seconds)
        )
        if result.ok:
            self.passed = True
            return "The checks passed. The stage is complete."
        repeated = bool(self.last_errors) and errors == self.last_errors
        self.last_errors = errors
        request = self.stage.diagnosis_request(self.ctx, list(errors))
        schema = self.stage.diagnosis_schema() if request else None
        self.diagnosis_due = (self.record.attempts[-1], request, schema) if request else None
        listing = truncate_utf8(
            "\n".join(f"- {e}" for e in errors), CHECK_ERROR_BYTES, "\n[errors truncated]"
        )
        limit = self.limits.max_attempts_per_stage
        same = f"{SAME_PROBLEM}\n" if repeated else ""
        text = f"The checks failed (attempt {self.attempts} of {limit}):\n{same}{listing}"
        passed = self.stage.passed_text(result)
        if passed:
            text += f"\n{passed}"
        if self.attempts >= limit:
            self.exhausted = True
            self._progress()
            return text + "\nNo attempts are left."
        if not self.stage.retry_after_failure(list(errors)):
            self.exhausted = True
            self.no_retry = True
            self._progress()
            return text + "\nNo retry: another attempt of this stage cannot fix this failure."
        previous_dir = self.attempt_dir
        previous = self._relative(previous_dir)
        carried = self._start_attempt(previous_dir)
        self._progress()
        return (
            f"{text}\n\nA {'new' if carried else 'fresh'} attempt directory "
            f"{self._relative(self.attempt_dir)} is ready "
            f"(attempt {self.attempts + 1} of {self.limits.max_attempts_per_stage}). "
            f"{self.stage.retry_text(previous, carried)}"
        )

    # ------------------------------------------------------------------ the loop

    def run(self, seeded: SeededAttempt | None = None) -> StageOutcome:
        # Only a stage that was seeded with its earlier files has files that "the request names".
        self.tracking_changes = bool(
            self.ctx.fix_request is not None
            and self.ctx.pass_no >= 1
            and seeded is not None
            and seeded.carried
        )
        self._start_attempt(seeded=seeded)
        parts = [self.stage.opening_message(self.ctx)]
        if self.ctx.fix_request is not None:
            parts.append(fix_request_text(self.ctx.fix_request))
        if seeded is not None and seeded.carried:
            parts.append(seeded_files_text(seeded.carried))
        parts.append(self._attempt_note())
        opening = "\n\n".join(parts)
        self.messages = [
            {"role": "system", "content": self.stage.system_prompt()},
            {"role": "user", "content": opening},
        ]
        while True:
            if self.turns >= self._turn_limit():
                return self._fail(
                    f"stage {self.stage.name!r}: {self.turns} model turns passed without a "
                    "passing check (max_turns_per_attempt)"
                )
            result = self._ask()
            if self.abort is not None:
                return self._fail(self.abort)
            if result is None:
                continue
            blank = not result.tool_calls and not (result.content or "").strip()
            if not blank:
                self.blank_replies = 0
                self.did_work = True
            elif self.blank_replies < MAX_BLANK_NUDGES:
                if self.blank_replies == 0:
                    self.blank_streak_start = len(self.messages) - 1  # the reply just echoed
                self.blank_replies += 1
                # A nudged blank reply is not work the model did: it is refunded, so the turn
                # budget measures real steps. The nudge cap above still ends a stuck model.
                self.turns -= 1
                self.messages.append({"role": "user", "content": self._blank_reply_nudge()})
                continue
            elif not self.did_work and self.free_restarts < MAX_FREE_RESTARTS:
                self._restart_conversation()
                continue
            if not result.tool_calls:
                self.blank_replies = 0  # the gate runs now; a blank reply after it is nudged again
                text = self._check()
                ended = self.passed or self.exhausted or self.abort is not None
                if self.diagnosis_due is not None and self.abort is None:
                    self._tell_gate_ran_for_the_model(text)
                    self._collect_diagnosis()
                    ended = self.passed or self.exhausted or self.abort is not None
                elif not ended:
                    self._tell_gate_ran_for_the_model(text)
                if ended:
                    break
                continue
            ran_gate = False  # at most one gate run per reply
            for call in result.tool_calls:
                before = self.attempts
                output = self._answer(call, ran_gate)
                ran_gate = ran_gate or self.attempts != before
                self.messages.append({"role": "tool", "tool_call_id": call.id, "content": output})
            if not ran_gate and self.abort is None and not (self.passed or self.exhausted):
                self._warn_turns_left()
            self._collect_diagnosis()
            if self.passed or self.exhausted or self.abort is not None:
                break
        if self.abort is not None:
            return self._fail(self.abort)
        if self.passed:
            with internal("promoting the accepted attempt"):
                self.stage.promote(self.ctx, self.attempt_dir)
            self.record.ok = True
            self._progress()
            return StageOutcome(ok=True, attempts=self.attempts, errors=[], reason=None)
        shown = short("; ".join(self.last_errors), MAX_REASON_CHARS - 200)
        route = self.stage.route_after_failure(self.ctx, list(self.last_errors))
        if self.no_retry:
            return self._fail(
                f"stage {self.stage.name!r} failed after {self.attempts} attempt(s) and is not "
                f"retried (another attempt cannot fix it); last errors: {shown}",
                route,
            )
        return self._fail(
            f"stage {self.stage.name!r} failed after {self.attempts} attempts; "
            f"last errors: {shown}",
            route,
        )

    def _restart_conversation(self) -> None:
        """Go back to where the blank streak began, without a gate run: the attempt did nothing
        the gate could judge, so it is not spent. The blank replies and nudges leave the history
        (they stay in the transcript), so the model is asked again from the same state."""
        del self.messages[self.blank_streak_start :]
        self.logged = min(self.logged, len(self.messages))
        self.blank_replies = 0
        self.turns = 0  # every turn of this attempt was a blank reply
        self.free_restarts += 1
        self.record.free_restarts = self.free_restarts
        self._progress()

    def _blank_reply_nudge(self) -> str:
        """The nudge after the ``self.blank_replies``-th blank reply in a row; it gets firmer."""
        core = (
            "Your last reply had no text and no tool call, so nothing was done and no checks were "
            "run. If the files for this stage are not all written yet, continue by calling a "
            f"tool. If they are complete, call {CHECK_TOOL} to have them checked."
        )
        if self.blank_replies <= 1:
            return core
        if self.blank_replies == 2:
            return "You sent an empty reply again. " + core
        return (
            f"You have now sent {self.blank_replies} empty replies in a row. Do not reply with "
            "an empty message: your next reply must be a tool call (for example read an input "
            "file, or write the next output file) or, if the work is complete, a call to "
            f"{CHECK_TOOL}. " + core
        )

    def _tell_gate_ran_for_the_model(self, text: str) -> None:
        self.messages.append(
            {
                "role": "user",
                "content": "You replied without calling a tool, so the checks were run for "
                f"you.\n\n{text}",
            }
        )

    def _collect_diagnosis(self) -> None:
        """Spend one model turn on the diagnosis of the attempt that has just failed, if the stage
        asked for one. The conversation then ends in a user message (unless the stage is over)."""
        if self.diagnosis_due is None:
            return
        attempt, request, schema = self.diagnosis_due
        self.diagnosis_due = None
        if self.abort is not None:
            return
        self.messages.append({"role": "user", "content": request})
        # The turn belongs to the attempt that failed: it is logged under its number, and neither
        # its turn nor its time is taken from the next attempt (the cost is billed as always).
        turns_before, started = self.turns, self.ctx.clock()
        self.log_attempt = attempt.n
        try:
            result = self._ask(response_schema=schema, with_tools=False)
            invalid = self.last_error
            if (
                result is None
                and schema is not None
                and isinstance(invalid, StructuredOutputError)
                and self.abort is None
            ):
                # A reply that is not the structured answer (markdown instead of JSON) is shown
                # its parse error and asked once more.
                self.messages[-1]["content"] = DIAGNOSIS_INVALID.format(problem=short(invalid))
                result = self._ask(response_schema=schema, with_tools=False)
        finally:
            self.log_attempt = None
            self.turns = turns_before
            self.attempt_started += self.ctx.clock() - started
        if self.abort is not None:
            return
        if result is not None:
            for call in result.tool_calls:  # no tools were offered; keep the history well formed
                self.messages.append(
                    {"role": "tool", "tool_call_id": call.id, "content": DIAGNOSIS_TOOL_ANSWER}
                )
        if schema is not None:
            parsed = result.parsed if result is not None else None
            text = self.stage.take_diagnosis(parsed if isinstance(parsed, schema) else None)
            error = self.last_error
            if result is None and not text and isinstance(error, StructuredOutputError):
                # Still not valid: the model's own words are kept rather than dropped.
                raw = error.raw_text.strip()[:MAX_REASON_CHARS]
                if raw:
                    text = self.stage.take_unparsed_diagnosis(raw)
        else:
            text = (result.content or "").strip() if result is not None else ""
        if text:
            attempt.diagnosis = text
            self._progress()
        if self.exhausted:
            return
        self.messages.append(
            {
                "role": "user",
                "content": DIAGNOSIS_RESUME.format(
                    n=self.attempts + 1,
                    limit=self.limits.max_attempts_per_stage,
                    directory=self._relative(self.attempt_dir),
                ),
            }
        )

    def _answer(self, call: ToolCall, ran_gate: bool) -> str:
        """The tool result for one call of a reply. A call that cannot run is still answered."""
        if self.abort is not None:  # only the wall-clock limit can stop a stage while tools run
            return "not run: wall-clock limit reached"
        if self.passed or self.exhausted:
            return "not run: the stage has already ended"
        if self._time_left() <= 0:
            self.abort = self._wall_clock_reason()
            return "not run: wall-clock limit reached"
        if call.name == CHECK_TOOL and ran_gate:
            return (
                "not run: the checks already ran in this reply; work in "
                f"{self._relative(self.attempt_dir)}"
            )
        output = self.registry.dispatch(call)
        if call.name == CHECK_TOOL:
            return output
        return self._note_repeated_call(call, output)

    def _note_repeated_call(self, call: ToolCall, output: str) -> str:
        """``output`` with ``REPEATED_CALL_NOTE`` appended when this exact call was already
        answered in this attempt with this exact output (it found nothing new)."""
        try:
            arguments = json.dumps(call.arguments, sort_keys=True)
        except (TypeError, ValueError):
            arguments = repr(call.arguments)
        key = (call.name, arguments)
        digest = hashlib.sha256(output.encode("utf-8", "replace")).hexdigest()
        repeated = self.answered.get(key) == digest
        self.answered[key] = digest
        return f"{output}\n\n{REPEATED_CALL_NOTE}" if repeated else output

    def _warn_turns_left(self) -> None:
        """Append the turns-left warning to the last tool result when the attempt is running low.
        Only the numbers below the limit apply, and each is given once per attempt (a number that a
        turn skipped, for example after an unusable reply, is given at the next turn)."""
        limit = self._turn_limit()
        left = limit - self.turns
        if left < 1 or not self.messages or self.messages[-1].get("role") != "tool":
            return
        due = {n for n in TURNS_LEFT_WARNINGS if n < limit and left <= n}
        if not due - self.warned_left:
            return
        self.warned_left |= due
        note = TURNS_LEFT_NOTE.format(left=left, limit=limit, check=CHECK_TOOL)
        self.messages[-1]["content"] = f"{self.messages[-1]['content']}\n\n{note}"


def run_stage(stage: Stage, ctx: StageContext, seeded: SeededAttempt | None = None) -> StageOutcome:
    """Run ``stage`` to its end; see the module docstring.

    ``seeded`` is the seeded first attempt of a routed pass (repair mode ``in_place``, see
    ``Stage.seed_from_canonical``); without it the loop makes the first attempt directory itself."""
    return _StageRun(stage, ctx).run(seeded)
