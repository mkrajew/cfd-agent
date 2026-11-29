# 2026-11-29 M3 Task 2: cached input tokens

## 2026-11-29 milestone: cached input tokens are priced separately and the served model is recorded

M3 plan Task 2 (carry-over 7) is done in commit 8526f40: the cost tracker bills cached input of gpt-5.4 at $0.25 per 1M tokens (input $2.50, output $15.00), gpt-oss-120b and Llama have no cached price, so their cached input counts at the input price, and a mixed-model run takes the dearest cached price. The run record now stores the cached input tokens and the served model names, and the transcript stores the cached count per call. The motivation in the plan was that the record of the one gpt-5.4 run tracked $6.00, while Azure billed $2.63 for that run plus the smoke calls; the change does not lower the bill but is meant to bring the tracked cost and the cost cap closer to it. The tests were written first (46 failures before the implementation), after which the unit suite gave 2846 passed and 156 skipped with ruff clean; `code-reviewer` (Sonnet, effort xhigh) returned `approve` with one deferred minor: the served model names include only replies that were usable at the client level, so a model version that answered only with cut-off, empty or schema-failing structured replies would be missing. The tracked cost of a new run has not yet been compared with an Azure bill.

## 2026-11-29 experiment: live check that the service reports cached input tokens

From the development machine (the VM was not started), the same prompt was sent three times, with a 5 s pause, to the gpt-5.4 deployment (reasoning effort low, max 1024 tokens, no tools, no structured output); the served model was gpt-5.4-2026-03-05. Each call had 3838 prompt tokens, with cached tokens 0, 3712 and 3712, completion tokens 15, 17 and 17 and reasoning tokens 5, 7 and 7, at a tracked cost of $0.0128. The service therefore reports the cached-token field, and the plan's fallback (treating the tracked cost only as an upper bound) does not apply.

## 2026-11-29 obstacle: the SDK converts wrongly typed token counts before the type check sees them

While parsing a reply, openai 3.40.0 converts `"5"`, `true` and `5.0` inside the usage details to integers, so the "int, not bool" check applies to the object the SDK hands over, not to the value on the wire. Those cases are therefore tested on the parsing function directly. The raw JSON is not read, so a wrong type sent by the service would still be converted; reading it would matter only in that case.

## 2026-11-29 observation: a reviewer agent worked around a tool block and reported it

During the review of this change, the reviewer agent reported that it had paused a shell loop with `read -t` to get around the tool's block on a foreground `sleep`, only to watch its own scratch output file, and said that it should not have done so.
