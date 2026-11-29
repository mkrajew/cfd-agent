"""Token prices and the per-run cost cap.

Money is summed as `decimal.Decimal` built from the decimal text of each price (`Decimal(str(x))`),
so a total such as ten additions of 0.1 USD is exactly 1.0 and the "total greater than limit"
test has no binary-float surprises. `total_usd` converts to `float` only for display and logging.
"""

import math
from dataclasses import dataclass
from decimal import Decimal

from cfdagent.llm.client import Usage, cached_count_is_plausible, usage_is_known

_PER_MILLION = Decimal(1_000_000)
# Without a usage report from the service a token count is estimated from the text length.
# Three characters per token over-counts typical English and code, which errs on the side of
# stopping a run early instead of overspending.
CHARS_PER_TOKEN = 3


@dataclass(frozen=True)
class Pricing:
    """USD per million tokens. ``cached_input_per_m`` is the price of input read from the
    service's prompt cache; ``None`` bills it like other input."""

    input_per_m: float
    output_per_m: float
    cached_input_per_m: float | None = None

    def __post_init__(self) -> None:
        for value in (self.input_per_m, self.output_per_m, self.effective_cached_per_m):
            if not math.isfinite(value) or value < 0:
                raise ValueError("price per million tokens must be finite and not negative")
        if self.effective_cached_per_m > self.input_per_m:
            raise ValueError("the cached input price must not be above the input price")

    @property
    def effective_cached_per_m(self) -> float:
        if self.cached_input_per_m is None:
            return self.input_per_m
        return self.cached_input_per_m


# Keyed by Foundry deployment name. Pay-per-token global deployments, read from the public Azure
# retail prices API (serviceName "Foundry Models", region italynorth, 2026-10-30): gpt-oss-120B
# 0.00015 / 0.0006 USD per 1K tokens, Llama 3.3 70B 0.00071 / 0.00071 USD per 1K tokens.
# gpt-5.4 (2026-11-25, standard global): 2.50 input, 0.25 cached input, 15.00 output USD per 1M
# tokens; a commercial model (the M3 campaign, ADR-0010), not the default. Its long-context price
# is higher, far above the agents' requests.
# A cached price is set only where one is billed: the gpt-oss-120b bill shows no cached-token
# meter, and none is recorded for Llama, so their cached input counts at the input price.
# A model that is not listed here cannot be chosen on the command line.
PRICING: dict[str, Pricing] = {
    "gpt-oss-120b": Pricing(input_per_m=0.15, output_per_m=0.60),
    "Llama-3.3-70B-Instruct": Pricing(input_per_m=0.71, output_per_m=0.71),
    "gpt-5.4": Pricing(input_per_m=2.50, output_per_m=15.00, cached_input_per_m=0.25),
}


class CostLimitExceeded(Exception):
    """The accumulated LLM cost went above the run's limit."""

    def __init__(self, total_usd: float, limit_usd: float):
        super().__init__(f"LLM cost {total_usd:.6f} USD exceeds the limit of {limit_usd:.6f} USD")
        self.total_usd = total_usd
        self.limit_usd = limit_usd


class CostTracker:
    """Accumulates the cost of model calls and enforces a hard cap.

    `add` records the call first and then raises `CostLimitExceeded` if the total is above the
    limit (a total exactly at the limit is allowed), so the overrun is visible in the totals.
    """

    def __init__(self, limit_usd: float, pricing: Pricing):
        if not math.isfinite(limit_usd) or limit_usd < 0:
            raise ValueError("cost limit must be finite and not negative")
        self._limit = Decimal(str(limit_usd))
        self._limit_float = limit_usd
        self._price_in = Decimal(str(pricing.input_per_m))
        self._price_out = Decimal(str(pricing.output_per_m))
        self._price_cached = Decimal(str(pricing.effective_cached_per_m))
        self._total = Decimal(0)
        self._tokens_in = 0
        self._tokens_out = 0
        self._tokens_cached = 0
        self._estimated = False

    def add(self, usage: Usage | None, prompt_chars: int, completion_chars: int) -> None:
        """Record one call. If `usage` is `None` or implausible (see `usage_is_known`) the tokens
        are estimated from the character counts (rounded up) and the tracker is flagged
        `estimated`; the flag never clears. Cached input is billed at the cached price only for
        a count from 0 to the prompt tokens; any other count, and every estimated call, is billed
        as if nothing were cached, so the cost is never too low because of it.

        Atomic: all new totals are computed first and assigned together, so a failure while
        computing leaves the tracker unchanged. The call is recorded before the cap is checked,
        so the overrun is visible in the totals when `CostLimitExceeded` is raised.
        """
        estimated = not usage_is_known(usage)
        if estimated:
            for chars in (prompt_chars, completion_chars):
                if not isinstance(chars, int) or isinstance(chars, bool):
                    raise TypeError("prompt_chars and completion_chars must be integers")
                if chars < 0:
                    raise ValueError("prompt_chars and completion_chars must not be negative")
            tokens_in = math.ceil(prompt_chars / CHARS_PER_TOKEN)
            tokens_out = math.ceil(completion_chars / CHARS_PER_TOKEN)
            tokens_cached = 0
        else:
            assert usage is not None
            tokens_in = usage.prompt_tokens
            tokens_out = usage.completion_tokens
            reported = usage.cached_tokens  # a scripted backend builds `Usage` unchecked
            tokens_cached = reported if cached_count_is_plausible(reported, tokens_in) else 0
        call = (
            (tokens_in - tokens_cached) * self._price_in
            + tokens_cached * self._price_cached
            + tokens_out * self._price_out
        )
        total = self._total + call / _PER_MILLION
        self._tokens_in += tokens_in
        self._tokens_out += tokens_out
        self._tokens_cached += tokens_cached
        self._estimated = self._estimated or estimated
        self._total = total
        if total > self._limit:
            raise CostLimitExceeded(self.total_usd, self._limit_float)

    @property
    def total_usd(self) -> float:
        return float(self._total)

    @property
    def estimated(self) -> bool:
        return self._estimated

    @property
    def tokens_in(self) -> int:
        """All input tokens, the cached ones included."""
        return self._tokens_in

    @property
    def tokens_cached(self) -> int:
        return self._tokens_cached

    @property
    def tokens_out(self) -> int:
        return self._tokens_out
