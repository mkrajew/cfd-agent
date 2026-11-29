# Infrastructure

Bicep for the cfd-agent research environment. One subscription-scope deployment creates the resource
group `rg-cfdagent` and everything in it. Read `infra/CLAUDE.md` first: **deployments follow the standing
approval of rule 4 in `CLAUDE.md` (announce first)**, and every change carries a cost estimate.

## What is deployed

| Resource | Details |
|---|---|
| Resource group | `rg-cfdagent` in `italynorth` |
| Network (`vmLocation`) | VNet `vnet-cfdagent`, NSG `nsg-cfdagent` (one inbound allow rule: SSH 22 from any source; everything else denied), Standard static public IP `pip-cfdagent` |
| VM (`vmLocation`) | `vm-cfdagent`, `Standard_D4as_v4` (4 vCPU, 16 GB), Ubuntu 24.04 LTS (Canonical `ubuntu-24_04-lts` / `server`, Gen2), SSH key only, system-assigned identity, 64 GiB StandardSSD_LRS OS disk |
| Daily shutdown | systemd timer on the VM, 23:00 `Europe/Warsaw`, then every 10 minutes while the VM stays up (`OnUnitActiveSec`; a VM started after 23:00 is not touched until the next 23:00) (parameters `shutdownTime`, `shutdownTimeZone`; applied only when the VM is created, see "Redeploying"); deferred while a run is active (see "Idle shutdown") |
| Idle shutdown | systemd timer every 5 min; deallocates after 30 idle minutes (see below) |
| Storage (`vmLocation`) | StorageV2, LRS, Hot, shared keys disabled, TLS 1.2, no public blob access, container `runs`, lifecycle: Cool after 30 days |
| AI Services | account `cfdagent-ai-<hash>` (custom subdomain) with deployments `gpt-oss-120b`, `Llama-3.3-70B-Instruct` and `gpt-5.4` version `2026-03-05`, the M3 campaign model, ADR-0010 (all GlobalStandard, pay per token; capacity 50, 20 and 100) |
| Roles | VM identity: Storage Blob Data Contributor (storage account today; scoped to the container `runs` in `roles.bicep`, effective after the owner-approved deploy and the deletion of the old account-scoped assignment), Cognitive Services OpenAI User (AI account), custom `cfdagent VM Deallocate` (read + deallocate, assigned on the VM only). Owner: Storage Blob Data Reader (storage), Cognitive Services OpenAI User (AI account) |
| Budget | subscription budget `budget-cfdagent`, 100 USD per month, actual-cost alerts at 25/50/75/90 % |

Outputs: `vmPublicIp`, `aiEndpoint` (OpenAI v1 base URL `https://<account>.services.ai.azure.com/openai/v1/`),
`storageAccountName`, `resourceGroupName`, `vmName`.

### Decisions that differ from the first sketch

- **SSH is open to the Internet (owner decision 2026-10-29).** The owner switches networks and uses a university
  VPN, so a source-IP rule is not workable. The NSG allows TCP 22 from any source (`*`, not the `Internet` service tag, which excludes Azure-owned ranges); there is no `ownerIp`
  parameter. Compensating controls, installed by cloud-init: `PasswordAuthentication no`,
  `KbdInteractiveAuthentication no` and `PermitRootLogin no` in
  `/etc/ssh/sshd_config.d/10-cfdagent-hardening.conf`, and `fail2ban` with an sshd jail (5 failures in 10 minutes
  ban the address for 1 hour). Authentication is by the ed25519 key only. Check with
  `sudo fail2ban-client status sshd` and `sudo sshd -T | grep -Ei 'passwordauth|kbdinteractive|permitroot'`.
  `20-cfdagent-ssh-extra.conf` adds `MaxAuthTries 3` and `AllowUsers <admin user>`; cloud-init writes it on new
  VMs, `scripts/vm-host-setup.sh` installs it on a running VM (only after `sshd -t` accepts it).

- **VM region and size (owner decision 2026-10-28).** `italynorth` has no usable 4-vCPU size for this
  subscription (`Standard_F4s_v2` is `NotAvailableForSubscription`, the available v7 sizes have quota 0;
  checked with `az vm list-skus --all` and `az vm list-usage`). Network, VM and storage therefore use
  `vmLocation` (default `belgiumcentral`) with `Standard_D4as_v4`. The resource group and the AI account
  stay in `italynorth`. Alternatives that were considered: `Standard_F4s_v2` in `denmarkeast` (0.27 USD/h),
  `Standard_D4s_v4` in `spaincentral` (0.214 USD/h).
- **Daily shutdown on the VM.** `Microsoft.DevTestLab/schedules` is not offered in any allowed region, so the
  daily shutdown is a systemd timer (`cfdagent-daily-shutdown.timer`) that runs the same deallocate call
  with `--daily`: it waits while `/var/lib/cfdagent/active-run` is younger than 4 hours, and the timer fires
  again every 10 minutes (`OnUnitActiveSec=10min`) for as long as the VM stays up.
- **Metadata firewall.** `cfdagent-iptables.service` drops traffic from Docker bridge networks to the IMDS
  (169.254.169.254) and the WireServer (168.63.129.16, DNS excepted) in the `DOCKER-USER` chain, so a container
  cannot obtain the VM identity token. Executors run with `--network none` anyway. Runbook:
  `docs/runbooks/vm-host.md`.
- **`qwen3-32b` is not deployed.** ARM preflight rejects it on an AIServices account in `italynorth`
  (`GlobalStandard` and `DeveloperTier` both "not supported by the model"). Add it to `modelDeployments`
  if a later model list shows it deployable.
- **Key authentication on the AI account is off** (`disableLocalAuth = true`, Entra ID only). Entra access was
  verified in the M0 spike (ADR-0002) and from the VM's managed identity, and key auth is not needed. The
  deployed account still has keys enabled until an owner-approved redeploy applies this default. If Entra
  access fails for a model, set the parameter to `false` temporarily; `Cognitive Services OpenAI User` may not
  cover non-OpenAI models, in which case add `Cognitive Services User` for the VM identity.

## Parameters from the environment

`main.bicepparam` reads these with `readEnvironmentVariable()`. Nothing personal is committed.

| Variable | Meaning | `deploy.ps1` default |
|---|---|---|
| `CFDAGENT_SSH_PUBLIC_KEY` | SSH public key of the admin user | contents of `~/.ssh/id_cfdagent.pub` |
| `CFDAGENT_OWNER_OBJECT_ID` | owner's Entra object id | `az ad signed-in-user show --query id -o tsv` |
| `CFDAGENT_BUDGET_EMAIL` | budget alert address | none, must be set |

## Commands

Azure CLI is not on PATH on the owner's machine: `C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd`
(the scripts find it).

```powershell
# lint (no Azure access needed)
az bicep build --file infra/main.bicep

# preview, creates nothing
$env:CFDAGENT_BUDGET_EMAIL = '<address>'
infra/scripts/deploy.ps1 -WhatIfOnly

# deploy, only after the owner approved the what-if and the cost estimate
infra/scripts/deploy.ps1

# daily use
infra/scripts/vm-up.ps1              # start, print the ssh command
infra/scripts/vm-down.ps1            # deallocate
```

Copy `infra/scripts/ssh-config.example` into `~/.ssh/config` and fill in the `vmPublicIp` output to use
`ssh cfdagent`.

## Idle shutdown

`infra/vm/idle-shutdown.sh` is installed as `/usr/local/sbin/cfdagent-idle-shutdown` and run every 5 minutes
by `cfdagent-idle-shutdown.timer`. The VM is busy when `who` lists a session, an established SSH
connection exists (covers Remote-SSH, which has no tty), a `cfdagent` process runs, or a container from
`ghcr.io/mkrajew/cfd-agent` runs. After 30 consecutive idle minutes (start time in
`/var/lib/cfdagent/idle-since`, never earlier than the boot) it calls the ARM `deallocate` action with the
managed-identity token from IMDS. The identity may only read and deallocate this one VM.

The decision logic is tested without Azure by `tests/unit/test_idle_shutdown.py`, which runs the script with
stub commands (`who`, `ss`, `pgrep`, `docker`, `curl`, `wall`) first on `PATH`, plus `--dry-run`. The test is
skipped on Windows and runs in CI and in the Linux image. `shellcheck infra/vm/*.sh` runs in CI and in
pre-commit.

`cfdagent-idle-shutdown --daily` (the daily timer) is `--force` with one exception: while
`/var/lib/cfdagent/active-run` exists and its modification time is younger than 4 hours it logs
`deferred: active run` and exits 0 without deallocating. A missing, older, future-dated or non-regular marker is
ignored (older ones with a `stale` log line); the script never creates or removes it, `cfdagent run` does.
Tested without Azure by `tests/unit/test_daily_shutdown_deferral.py`. `--dry-run` combines with `--daily` and
`--force`.

`cfdagent-idle-shutdown --check` gets an IMDS token and reads the VM through ARM. It proves the identity, the
role assignment and the network path without deallocating anything. Every deallocation (idle, `--daily` from the
daily timer) is tried 3 times with a growing pause; a failure is logged (`IMDS token failed (HTTP n)` or
`ARM returned n: <body>`, never the token), the script exits non-zero and keeps its state, so the next timer run
tries again. Read the log with `journalctl -u cfdagent-idle-shutdown -u cfdagent-daily-shutdown`.

## Verifying a fresh deployment

Over SSH on the VM (`ssh cfdagent`), after the first boot:

```bash
systemctl list-timers 'cfdagent-*'          # both timers listed with a next run time
sudo cfdagent-idle-shutdown --dry-run       # prints the decision, no Azure call
sudo cfdagent-idle-shutdown --check         # expects: check ok (role assignments may take a few minutes)
sudo fail2ban-client status sshd            # sshd jail active
sudo sshd -T | grep -Ei 'passwordauth|kbdinteractive|permitroot'   # no, no, no
docker image ls ghcr.io/mkrajew/cfd-agent   # pre-pulled image, if the package is public
sudo tail -n 50 /var/log/cloud-init-output.log   # package install, timers, image pull
cloud-init status --long
```

From the owner's machine: `az vm get-instance-view` shows the VM running,
`ssh cfdagent docker run --rm ghcr.io/mkrajew/cfd-agent:latest icoFoam -help` works, and
`az consumption budget show --budget-name budget-cfdagent` exists. Then `infra/scripts/vm-down.ps1` must end in
`VM deallocated`.

## Redeploying and tearing down

- **`customData` is create-time.** cloud-init runs once and Azure does not allow changing `customData` on an existing
  VM. A redeploy that changes `idle-shutdown.sh`, the units, `shutdownTime` or `shutdownTimeZone` therefore fails
  or has no effect on the running VM. Either copy the new files over SSH (`scp`, then `sudo systemctl
  daemon-reload && sudo systemctl restart cfdagent-*.timer`; `scripts/vm-host-setup.sh` installs the idle-shutdown
  script and units, the daily-shutdown service and timer, the metadata firewall script and unit and the sshd
  drop-in from `infra/vm`, see `docs/runbooks/vm-host.md`) or recreate the VM (delete it and its OS disk, then
  deploy again; the static IP keeps its address if the IP resource is kept).
- **`main.bicep` and the existing VM.** The VM module builds `customData` from the files in `infra/vm`. Since the
  metadata firewall, the SSH drop-in and the multi-entry daily timer were added, `customData` no longer matches the
  running VM, so a what-if of `main.bicep` shows a change of `osProfile.customData` that Azure rejects. Do not deploy
  `main.bicep` over the existing VM; see `docs/runbooks/vm-host.md` section 4 for the variant that touches only the
  roles and the AI account.
- **Soft-deleted AI account.** Deleting the resource group soft-deletes the Cognitive Services account and keeps
  its custom subdomain reserved. Before deploying again, purge it:
  `az cognitiveservices account list-deleted`, then
  `az cognitiveservices account purge --location italynorth --resource-group rg-cfdagent --name <account>`.
  Otherwise the next deployment fails with a subdomain conflict. Deleting it falls under the standing approval of rule 4.
- **Budget start date** defaults to the first day of the current month at deployment time, so a redeploy in a later
  month would move the start of an existing budget (the effect on an existing budget is unverified). The budget
  was created with start date 2026-10-01, so **a redeploy after 1 November 2026 must pass
  `budgetStartDate=2026-10-01T00:00:00Z`** (or the first of the month in which the budget was created).

## Cost estimate (Azure retail prices API, belgiumcentral, checked 2026-10-28)

| Item | Price | Per month |
|---|---|---|
| VM `Standard_D4as_v4` Linux running (belgiumcentral) | 0.208 USD/h | only while running |
| OS disk StandardSSD E6 (64 GiB) | 4.80 USD/month plus about 0.0026 USD per 10K operations | 4.80 |
| Public IP, Standard static IPv4 | 0.005 USD/h, **billed also while the VM is deallocated** | 3.65 |
| Storage Hot LRS | about 0.02 USD/GB/month | under 0.2 for the first GB-scale runs |
| VNet, NSG, roles, budget, AI account | free | 0 |
| Foundry `gpt-oss-120b` | 0.15 USD / 1M input tokens, 0.60 USD / 1M output tokens | per token |
| Foundry `Llama-3.3-70B-Instruct` (global) | 0.71 USD / 1M input tokens, 0.71 USD / 1M output tokens | per token |
| Foundry `gpt-5.4` (global) | 2.50 USD / 1M input tokens, 0.25 USD / 1M cached input tokens, 15.00 USD / 1M output tokens (long-context meters: 5.00 / 0.50 / 22.50) | per token |

The `gpt-5.4` row was checked on 2026-11-29: product `Azure OpenAI GPT5`, meters `5.4 inp Gl`,
`5.4 cd inp Gl`, `5.4 opt Gl` and the `5.4 longco ... Gl` meters. The API lists no `italynorth` row for
them; each meter has one price in all the regions that list it. Recording this existing pay-per-token
deployment in `main.bicep` adds no fixed cost and no hourly cost; only model calls are billed.

Fixed cost while the environment exists: about 8.7 USD/month. To stop it completely, delete the resource
group (still needs the owner's explicit approval; the public IP changes on the next deployment).
