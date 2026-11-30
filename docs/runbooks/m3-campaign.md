# Runbook: M3 campaign on gpt-5.4

For Tasks 8 and 10 of `docs/superpowers/plans/2026-11-26-m3-fixes-and-gpt-5-4-campaign.md`. Read first:
`infra/CLAUDE.md`, ADR-0010, the run rules in the plan (Phase C), `docs/runbooks/vm-host.md` (section 2.2) and the
docstrings of `scripts/run_campaign.py` and `scripts/campaign_table.py`. The campaign calls the model and costs money:
rule 4 of `CLAUDE.md` applies, and the announcement comes before the first `az` call. Values in angle brackets are
placeholders; no real endpoint, account name or address is committed here.

## 1. The frozen build

| Item | Value |
|---|---|
| Tag | `v0.3.0`, commit `0c6b2e8cb0d36577ab2dac4fa991c5b5c2d88bf5` |
| Image | `ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8` (also published as `:0.3.0`) |
| Configuration | `gpt-5.4`, reasoning effort `medium`, `--repair-mode in_place`, wall clock 240 min, cap $10 per run, campaign budget $50 of tracked model cost; everything else default |

From the tag until the last campaign run ends, `src/`, `docker/`, `pyproject.toml`, `uv.lock`, `scripts/`, the
development benchmarks, the image, the prompts, the notes and the campaign configuration do not change.
`benchmarks/generality/`, `tests/` and `docs/` may. The one exception and the rules for repeating a run are in the
plan. **Do not run `scripts/vm-host-setup.sh` at another ref during the campaign.** The one exception is a move to a
new freeze tag (such as `v0.3.1`) after such a fix; then the expected tag, commit and image below change, and the host
checks (section 4, step 4) and `verify_sandbox.py` are repeated.

The record of the freeze (image digest, prompt hashes, timing) is in the research journal, `docs/journal/`.

## 2. Checks made at the freeze

Observed on 2026-11-30, with no model call. The VM ran about 20 minutes, from the start request to the deallocation
(about $0.07).

| Check | Result |
|---|---|
| CI run of the tag | all seven jobs green, `publish` included; `:0.3.0` and `:sha-0c6b2e8` got the same digest |
| `az vm start` | returned after 45 s |
| `vm-host-setup.sh 0c6b2e8cb0d36577ab2dac4fa991c5b5c2d88bf5 ...` (run-command) | exit 0, 51 s with the image pull; one old image tag removed; 39 GB free |
| `/etc/cfdagent/env` | names the tag commit and its image `sha-0c6b2e8` |
| Checkout, after `git fetch --tags` | `describe --tags` is `v0.3.0`; `status --porcelain` empty, before and after the timing |
| `verify_sandbox.py` | 7 of 7 PASS |
| `cfdagent run --help` | lists `--wall-clock-min` |
| Scripted replay | `completed`, Scorer passed (compared with reference data), Critic `success`, `upload: done, 254 file(s)`; 254 blobs counted from the laptop, `run_record.json` and `run.log` among them; 60 s wall time |
| Hand-written `cylinder_re100`, 4 ranks, `run_calibration.py --gate` | PASS (compared with reference data): Strouhal 0.1637 (range 0.16 to 0.17), `cd_mean` error 0.0043 (threshold 0.05); convergence gate PASS; **solver 798 s, whole case 811 s** (about 13.5 min) |

The timing is of one hand-written case of 25,444 cells. On the laptop the same case took 459 s in the solver and 471 s
in all, at the freeze. It is below the plan's mark of about 30 minutes. It says nothing about the mesh or the time
step an agent will choose, nor about the model's share of the 240 minutes.

## 3. How to reach the VM

Use `az vm run-command` (`docs/runbooks/vm-host.md`, section 2.2). Each script is a file outside the repository:

```powershell
az vm run-command invoke --resource-group rg-cfdagent --name vm-cfdagent --command-id RunShellScript --scripts "@<script>.sh"
```

- Scripts run as **root**, possibly with `sh`: avoid bash-only syntax, or put `bash -c '...'` around it.
- The output is cut to the last few kilobytes. Print little, or print in pieces.
- Only one run-command can run at a time on a VM.
- A run-command session does not count as activity for the 30-minute idle shutdown.
- If the VM agent does not answer, the owner opens SSH in a terminal tab; only the owner types the key's passphrase.
  A full disk has caused this before.

**git on the VM runs as root** (`sudo git -C /opt/cfdagent-src ...`), because root cloned the checkout.

## 4. Before the first batch

1. Check that `az` is signed in to the account that owns `rg-cfdagent`.
2. **Model version, before.** The `gpt-5.4` deployment is set to `OnceNewDefaultVersionAvailable`: the service may
   move it to a new default version on its own, and `infra/main.bicep` does not prevent that. Read it (read-only)
   and note the answer; repeat after the last run (section 11). `<ai-account>` is the AI Services account of the
   `foundry` deployment.

   ```powershell
   az cognitiveservices account deployment list -g rg-cfdagent -n <ai-account> --query "[?name=='gpt-5.4'].{version:properties.model.version, upgrade:properties.versionUpgradeOption}" -o table
   ```

   At the freeze it was `2026-03-05`. If it differs, tell the owner before starting a run. The check shows a change;
   it does not block one. Every run record also holds the model name the service returned (`served_models`).
3. Start the VM (`infra/scripts/vm-up.ps1` or `az vm start`). `az vm start` can hang while it waits for the VM
   agent: run it in the background and check the power state separately.

   ```powershell
   az vm get-instance-view -g rg-cfdagent -n vm-cfdagent --query "instanceView.statuses[].displayStatus" -o tsv
   ```

4. Check the frozen host, in one run-command script. Expected: `v0.3.0`, no output from `status --porcelain`, the
   commit and image of section 1, at least 10 GiB free, and no campaign process.

   ```bash
   git -C /opt/cfdagent-src describe --tags
   git -C /opt/cfdagent-src status --porcelain
   grep -E '^CFDAGENT_(COMMIT|IMAGE)=' /etc/cfdagent/env
   df -h /
   pgrep -af '^/opt/cfdagent-host/bin/python scripts/run_campaign' || echo "no campaign process"
   pgrep -af '^/opt/cfdagent-host/bin/python -m cfdagent run' || echo "no run process"
   ```

   Repeat the two process checks before **every** start, not only the first: the run (`-m cfdagent run`) can outlive
   the campaign process. Both patterns are anchored on purpose (section 6).

## 5. Plan files and the log

Everything of the campaign lives in `/home/azureuser/campaign/`, owned by the admin user:

| File | Use |
|---|---|
| `m3-dev-canary.json` | Task 8 Step 3: the first development run alone |
| `m3-dev.json` | Task 8 Step 4: the other four development benchmarks, in order |
| `m3-generality.json` | Task 10 |
| `m3-log.jsonl` | **the one log of the whole campaign**, for every plan |
| `<plan>.out` | the console output of one start of a plan |

The log is the campaign's memory: the guard against running a benchmark twice and the spend both come from it. **A
mistyped `--log` path starts an empty campaign**, which resets both. Copy the command, and check the path.

`m3-dev-canary.json`:

```json
{
  "llm_budget_usd": 50,
  "max_cost_usd": 10,
  "wall_clock_min": 240,
  "run_args": ["--model", "gpt-5.4", "--reasoning-effort", "medium", "--repair-mode", "in_place"],
  "benchmarks": ["cavity-re100"]
}
```

`m3-dev.json`:

```json
{
  "llm_budget_usd": 50,
  "max_cost_usd": 10,
  "wall_clock_min": 240,
  "run_args": ["--model", "gpt-5.4", "--reasoning-effort", "medium", "--repair-mode", "in_place"],
  "benchmarks": ["cavity-re1000", "pipe-re500", "cylinder-re20", "cylinder-re100"]
}
```

`m3-generality.json` (the identifiers come from the list the owner approves in Task 9; none is written here):

```json
{
  "llm_budget_usd": 50,
  "max_cost_usd": 10,
  "wall_clock_min": 240,
  "run_args": ["--model", "gpt-5.4", "--reasoning-effort", "medium", "--repair-mode", "in_place", "--allow-generality"],
  "benchmarks": ["<generality-id-1>", "<generality-id-2>"]
}
```

A repeat that the owner approved needs `"repeat_of": {"<benchmark id>": "<run id>"}` in its plan.

The configuration, wall clock included, is **final when the first campaign run starts** (ADR-0010). Before that the
owner may change the wall clock, and the change is recorded. After that only the money limits may change, only by the
owner, each change recorded: the budget, and the cap, which can only be lowered ($10 is the command line's maximum).

To create a file, from a run-command script:

```bash
sudo -u azureuser mkdir -p /home/azureuser/campaign
sudo -u azureuser tee /home/azureuser/campaign/m3-dev-canary.json > /dev/null <<'EOF'
{ ... }
EOF
```

## 6. Start a batch

As the admin user, with the host interpreter and environment, detached (`<plan>` is the plan file's name without
`.json`):

```bash
sudo -u azureuser -H bash -c 'cd /opt/cfdagent-src && set -a && . /etc/cfdagent/env && set +a && nohup /opt/cfdagent-host/bin/python scripts/run_campaign.py /home/azureuser/campaign/<plan>.json --log /home/azureuser/campaign/m3-log.jsonl > /home/azureuser/campaign/<plan>.out 2>&1 &'
```

`>` overwrites `<plan>.out`: before a plan file's name is started a second time, rename the old output.

Then check that it runs: `<plan>.out` shows the `start` line, and this shows **one** line:

```bash
pgrep -af '^/opt/cfdagent-host/bin/python scripts/run_campaign'
```

Check again in a later run-command, a few minutes on. A plain `pgrep -af run_campaign` shows **two** lines for one
campaign, the Python process and the shell that started it (seen in a container with the same shell structure, without
`sudo`). That is not a second start: do not kill either. Inside a `bash -c` wrapper the plain pattern also matches the
wrapper itself.

What was tested at the freeze, with `sleep` in place of the campaign and without the `cd` and environment steps: a
process started from a run-command as `sudo -u azureuser -H bash -c 'nohup ... &'` was still alive when the next run-command looked, 45 s
after its start. It stays in the cgroup of the run-command extension, and no level of that cgroup had a CPU or memory
limit (executor containers run in Docker's own cgroups). **Not tested:** survival over hours, and across an update or
restart of the VM agent. If the process is gone and the log has no `end` line for the last `start`, treat it as a
broken run (section 8).

- **Start only one campaign process.** Nothing locks the log; two processes could run the same benchmark.
- Do not run it in a foreground terminal: Ctrl-C also kills the run under way, which then counts as a broken run.
- Nobody edits anything on the VM while it runs.

## 7. Time of day: the shutdown timers

- **Daily shutdown, 23:00 Europe/Warsaw** (then every 10 minutes while the VM stays up). It waits while a run holds
  its active-run marker. Between two runs there is no marker, so **it can fire in that gap and deallocate the VM in
  the middle of a batch**. A start that was logged without an `end` line counts as spent up to its cap and blocks a
  new start without `repeat_of`.
- So start each batch early enough that it ends before 23:00 even in the worst case, which is the number of runs
  times the 240-minute wall clock (plus a few minutes of upload each), or split it by listing fewer benchmarks:

  | Batch | Worst case | Start no later than (Europe/Warsaw), 30 min to spare |
  |---|---|---|
  | canary, 1 run | 4 h | 18:30 |
  | 2 runs | 8 h | 14:30 |
  | 4 runs (`m3-dev.json`) | 16 h | 06:30 |

  To split, start with the first benchmarks of the list and, after the batch has ended, edit `benchmarks` to the
  remaining ones. Keep the order and the same log.
- A VM started after 23:00 is not touched by the daily timer until the next 23:00 (`vm-host.md`, section 3.3).
- **Idle shutdown, 30 minutes.** It counts a running `cfdagent` (and a container of the project image) as busy, so
  it does not stop a batch. An image pull does not count. After the batch ends, it deallocates an idle VM; do not
  rely on it, deallocate yourself (section 12).

## 8. Read the log

`m3-log.jsonl` has one JSON object per line:

| `event` | Meaning |
|---|---|
| `start` | `benchmark`, `run_id`, `cap_usd` |
| `end` | `benchmark`, `run_id`, `exit_code` (0 completed, 1 failed, anything else is a broken run), `status`, `failed_stage`, `failure_reason`, `cost_usd`, the token counts and `spend_usd` (the campaign total so far) |
| `budget_stop` | `next` was not started: spend plus the cap would pass the budget |

The script's own exit status is not kept by the detached command; read the last lines of `<plan>.out`. A line that
starts with `campaign:` says why it stopped: `refused` or `stopped` (exit 2: environment, plan, log or repeat
guard), `budget stop` (exit 3) or `broken run` (exit 4). The batch ran to the end (exit 0) if there is no such line,
no campaign or run process is left, and the log has an `end` line with the `run_id` of the latest `start` line of the
last listed benchmark (in a repeat plan, the older run's lines do not count). A failed run is still a result.

**On 3 or 4,** report to the owner and apply the run rules before starting anything. A plan that lists a benchmark
with a start already in the log is refused as a whole, so the next plan lists only the benchmarks that never started,
plus approved repeats with their `repeat_of`.

**Money, before any repeat or new plan.** The script enforces only the $50 of tracked model cost. **No tool enforces
the M3 envelope of about $60.** Check by hand that the sum of these stays within it: Cost Management of `rg-cfdagent`
from 2026-11-27 (it lags: count at least the tracked model cost), the fixed items to the planned end, and what the
plan can still spend (each run's cap, one last call and VM time).

Short commands for a run-command script (the output is cut, so keep them short):

```bash
tail -n 4 /home/azureuser/campaign/m3-log.jsonl
tail -n 5 /home/azureuser/campaign/<plan>.out
pgrep -af '^/opt/cfdagent-host/bin/python scripts/run_campaign' || echo "no campaign process"
pgrep -af '^/opt/cfdagent-host/bin/python -m cfdagent run' || echo "no run process"
sudo -u azureuser -H bash -c 'cfdagent list --limit 8'
sudo -u azureuser -H bash -c 'cfdagent status <run-id>'
tail -n 15 /home/azureuser/runs/<run-id>/run.log
```

**A completed run without a Critic verdict needs a look.** If the model service fails during the Critic step, the run
still ends `completed`, without a `failure_reason`, and the campaign goes on. For every completed run without a
verdict (`critic_verdict` null in the record, `-` in the table), read the Critic's line in `run.log`; a service
failure there is a matter for run rule (a).

```bash
grep -E 'stage critic' /home/azureuser/runs/<run-id>/run.log
```

**Every run's upload.** An incomplete or failed upload changes neither the exit code nor the record, so the campaign
goes on. Check each run's last upload line before deallocating; it must read `upload: done`. Only the VM's copy of
`run.log` has that line (it is written after the upload). If it says anything else, tell the owner; the run directory
stays on the VM's disk, so take the record from there.

```bash
grep ' upload' /home/azureuser/runs/<run-id>/run.log | tail -n 1
```

The record is too long for a run-command output. This prints the fields that the checks below need:

```bash
python3 - /home/azureuser/runs/<run-id>/run_record.json <<'EOF'
import json, sys
r = json.load(open(sys.argv[1]))
for k in ("status", "failed_stage", "failure_reason", "source_commit", "repair_mode", "wall_clock_s",
          "max_cost_usd", "cost_usd", "tokens_in_cached", "served_models"):
    print(k, "=", str(r.get(k))[:300])
for agent, m in r["models"].items():
    print(agent, m["deployment"], m.get("reasoning_effort"))
EOF
```

**Canary (Task 8 Step 3).** Before more money is spent, `run_record.json` of the first run shows: `tokens_in_cached`
above 0; `served_models` names `gpt-5.4`; `repair_mode` `in_place`; `wall_clock_s` 14400; `max_cost_usd` 10; the
reasoning effort in `models` is `medium` for every agent; `source_commit` is the commit of section 1 (the campaign
script only checks that `CFDAGENT_COMMIT` is not empty, and the record keeps it only if it is a full commit id); no
`internal_error`. The upload line reads `upload: done`. **If a check fails, stop and tell the owner before spending
more**; a pipeline cause follows the run rules. If the canary stopped on its cost cap, that is its result: tell the
owner before the next run (the cap cannot be raised; the owner may change the budget or stop). The same configuration
fields are checked in every later run (run rule (c)).

## 9. After a batch: log, records, table

1. Copy the log verbatim into `docs/journal/m3-log.jsonl`. It can be longer than one run-command output, and so can
   a single line with a long `failure_reason`. Print it as base64 in pieces
   (`base64 -w0 /home/azureuser/campaign/m3-log.jsonl | cut -c1-3000`, then `cut -c3001-6000`, and so on), join the
   pieces and decode, or have the owner copy the file over SSH. Compare
   `sha256sum /home/azureuser/campaign/m3-log.jsonl` on the VM with the copy's.
2. Download each `run_record.json` from Blob into a directory outside the repository (no results in git):

   ```powershell
   az storage blob download --auth-mode login --account-name <account> --container-name runs --name <run-id>/run_record.json --file <outside-the-repo>/<run-id>.json
   ```

3. Write the owner's validity decisions and the `post.py` checks into `docs/journal/m3-run-notes.json` (format in
   the docstring of `scripts/campaign_table.py`; `{}` is valid), then:

   ```powershell
   uv run python scripts/campaign_table.py --log docs/journal/m3-log.jsonl --notes docs/journal/m3-run-notes.json <run_record.json files>
   ```

## 10. Before the generality batch (Task 10)

Only after Task 8 has finished, Task 9 is merged and the owner has approved the list (D7). Sections 4 and 7 apply too.
The session does not need the deny rule on `benchmarks/generality/` lifted: it passes identifiers to the VM.

**Money first, for the whole list, before the first generality run.** Both must hold:

1. The campaign's spend from the log + the number of tasks x (cap + $0.60 for one last call) is at most the campaign
   budget ($50).
2. The M3 spend, plus the fixed items to the planned end, plus these runs at their cap, one last call each and their
   wall clock, is at most $60. As model cost, count the larger of Cost Management (`rg-cfdagent`, from 2026-11-27;
   it lags) and the tracked cost.

If either fails, the owner decides **now, before any generality result**: a higher budget (an envelope above $60 needs
explicit approval), a lower cap for the generality runs, or dropping tasks from the end of the list. A dropped task is
recorded with its reason.

**Then add only the data** to the checkout of the latest freeze tag, with no new host setup:

```bash
git -C /opt/cfdagent-src fetch
git -C /opt/cfdagent-src checkout <Task 9 merge commit> -- benchmarks/generality
git -C /opt/cfdagent-src diff --name-only <freeze tag>
```

The last command must list only paths under `benchmarks/generality/`. From here on `status --porcelain` is no longer
empty: it shows those files, and nothing else may be there. `describe`, `CFDAGENT_COMMIT` and the image do not change.

## 11. Model version, after

Run the command of section 4, step 2, again, and record both answers with the series. If the version changed, tell
the owner: the runs before and after the change may not have used the same model.

## 12. Deallocate

```powershell
az vm deallocate --resource-group rg-cfdagent --name vm-cfdagent
```

```powershell
az vm get-instance-view -g rg-cfdagent -n vm-cfdagent --query "instanceView.statuses[].displayStatus" -o tsv
```

The second command must show `VM deallocated`. Deallocate only after the batch has ended and its upload is done. The
VM costs about $0.208/h while it runs; the disk, the public IP and the storage account are billed all the time. Keep
the public IP. Never delete the resource group, the storage account or the `runs` container.
