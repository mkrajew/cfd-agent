"""Live check: does the service report cached input tokens for gpt-5.4?

Manual, marker ``e2e``: three small calls, under 0.05 USD. It needs ``CFDAGENT_LLM_ENDPOINT`` (and
a current ``az login`` for Entra authentication, or ``CFDAGENT_LLM_AUTH=api_key`` with
``CFDAGENT_LLM_API_KEY``). Without the endpoint the test is skipped. Run:
``uv run pytest -m e2e tests/e2e/test_cached_tokens.py -s``.

The run's cost cap counts cached input at the cached price only if the service reports the count.
If this test fails because the field is missing, the tracked cost is only an upper bound. The
printed lines hold token counts and the served model name, nothing else about the service.
"""

import os
import time
import uuid

import pytest

from cfdagent.config import RunConfig
from cfdagent.llm.client import LLMClient
from cfdagent.llm.config import ModelConfig
from cfdagent.llm.cost import PRICING, CostTracker

pytestmark = pytest.mark.e2e

CALLS = 3
MIN_PROMPT_TOKENS = 2000
PAUSE_S = 5.0  # time for the service to fill its prompt cache before the next call


def _long_prompt() -> str:
    """At least 2000 tokens of plain text, new in each test run, so that the first call cannot
    find it in the cache of an earlier run."""
    lines = [f"Reference number of this request: {uuid.uuid4().hex}."]
    lines += [
        f"Line {n}: a finite volume method balances the fluxes through the faces of each cell."
        for n in range(200)
    ]
    lines.append("Reply with the single word: done.")
    return "\n".join(lines)


def test_gpt54_reports_cached_tokens():
    if not os.environ.get("CFDAGENT_LLM_ENDPOINT"):
        pytest.skip("CFDAGENT_LLM_ENDPOINT is not set; the live tests need a model endpoint")
    client = LLMClient(RunConfig.llm_settings_from_env())
    model = ModelConfig(deployment="gpt-5.4", reasoning_effort="low", max_tokens=1024)
    messages = [{"role": "user", "content": _long_prompt()}]
    cost = CostTracker(0.05, PRICING["gpt-5.4"])
    results = []
    for number in range(1, CALLS + 1):
        if number > 1:
            time.sleep(PAUSE_S)
        result = client.chat(messages, model)
        usage = result.usage
        assert usage is not None, f"call {number}: the service reported no usage"
        print(
            f"call {number}: prompt {usage.prompt_tokens}, cached {usage.cached_tokens}, "
            f"completion {usage.completion_tokens}, reasoning {usage.reasoning_tokens}, "
            f"served model {result.served_model}"
        )
        cost.add(usage, 0, 0)
        results.append(result)
    print(f"tracked cost of the {CALLS} calls: {cost.total_usd:.5f} USD")
    assert all(r.usage.prompt_tokens >= MIN_PROMPT_TOKENS for r in results)
    assert all(r.usage.cached_tokens is not None for r in results), "no cached-token field"
    assert any(r.usage.cached_tokens > 0 for r in results[1:]), "nothing was read from the cache"
    assert all((r.served_model or "").startswith("gpt-5.4") for r in results)
