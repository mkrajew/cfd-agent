# CLAUDE.md

Instructions for Claude Code working in this repository. Read them at the start of every session.

## Project

`cfd-agent` is a university research project that tests one hypothesis: **LLM-based agents can autonomously perform a complete CFD simulation from a natural-language task description** (geometry, meshing, case setup, solving, post-processing, analysis) without human intervention. The user writes a task in English; a deterministic orchestrator drives agents through CadQuery, Gmsh, OpenFOAM ESI and PyVista inside one Docker image, on an Azure VM, with models served by Azure AI Foundry (open-weight, chosen because of budget).

It is a proof of concept. A negative or partial result is a valid result; where and why agents fail is part of the value. Never overclaim: every result must state whether it was compared with reference data or assessed by physical checks only.

The full design is `docs/design/2026-10-28-cfd-agent-design.md`. It is the source of truth; when this file and the design disagree, the design wins. Ask the owner before deviating from it.

## Repository map

```
src/cfdagent/        cli, core API, orchestrator, agents, prompts/, tools/, llm/, knowledge/, storage/, bench/
benchmarks/<case>/   task files + reference data + acceptance criteria (never visible to agents during a run)
tests/               unit/ (default), integration/, e2e/, fixtures/ (recorded LLM responses, case fixtures)
docker/              Dockerfile (OpenFOAM ESI + Gmsh + CadQuery + Python stack)
infra/               Bicep, VM scripts; read infra/CLAUDE.md before touching it
examples/            a few curated successful runs (later; no results in git otherwise)
docs/design/         design document (approved 2026-10-28), carry-over lists between milestones
docs/adr/            architecture decision records
docs/runbooks/       VM host set-up, the first live run and the M3 campaign, with observed numbers
docs/release-notes/  notes of each frozen release (v0.2.0, v0.3.0); results with n per task
docs/journal/        research journal (format in docs/journal/README.md)
docs/report/         final report (written by report-writer, milestone M5)
docs/superpowers/    implementation plans
.claude/agents/      local development subagents; .claude/settings.json permissions
```

Cloud-agent prompts live in `src/cfdagent/prompts/` and are not CLAUDE.md files.

Where to look in the design: constraints section 3, pipeline and gates 6.2, cloud agents 6.3, sandbox 6.7, infrastructure 7, repository practices 8, benchmarks and evaluation 9, local agents 10, report process 11, milestones 12, budget 14.

## Status

M3 was closed on 2026-12-02 as a partial result (ADR-0010): release `v0.3.0` (commit 0c6b2e8), `gpt-5.4`, one run per task, 2 of 7 runs passed the Scorer (both cavities; none of the 2 generality tasks). One run per task is an observation, not a success rate, and the M3 and M2 results do not compare the models; state this wherever results appear (README Validation, `docs/release-notes/v0.3.0.md`). M4, a blind Claude Code arm on the same seven tasks (ADR-0011, plan `docs/superpowers/plans/2026-12-02-m4-claude-code-blind-arm.md`), was closed on 2026-12-12: the declared results of 7 of 7 tasks passed the Scorer, one series per task, at most three computations each. That is an observation too; it does not test the pipeline and is not comparable with M3 (limits in README Validation, journal `2026-12-12-m4-complete.md`). M5, the report, was accepted by the owner on 2026-12-12 (`docs/report/`, journal `2026-12-12-m5-report.md`); no further milestone is planned. The owner closed the project on 2026-12-13 (journal `2026-12-13-project-close.md`). The report holds generality reference data, so a session that changes pipeline code does not read `docs/report/`. Open items are in `docs/design/m4-carryover-from-m3.md` and nothing there is decided. The Azure environment was deleted on 2026-12-15 at the owner's request: the VM, disk, public IP and network on the same day, then the whole resource group `rg-cfdagent` including the storage account with the run results (journal `2026-12-15-azure-teardown.md`). Nothing in Azure is running or billed; the run results exist only in the journal, release notes and report. Rule 4 and `infra/` describe the environment as it was and cannot be used without a new deployment. M3 budget: envelope about $60, campaign model budget $50, about $20 expected spent (ADR-0010, journal `2026-12-02-m3-complete.md`).

## Language

- **Everything in the repository is English**: code, comments, docs, commit messages, PR text, journal, agent prompts. The one exception, by the owner's decision of 2026-12-13, is the Polish report in `docs/report/pl/`.
- **Talk to the owner in Polish.** The owner is a mechanical engineer and programmer who approves decisions and does not read code; explain results in plain language.

## Working rules

1. **TDD.** Write a failing test first, watch it fail, implement, watch it pass. Unit tests use no real LLM and cost nothing.
2. **PR flow.** Conventional commits (`feat:`, `fix:`, `docs:`, `chore:`, `infra:`), branches `feat/...`, `fix/...`, `infra/...`, `docs/...`. Every task lands as a pull request with a description (what, why, how verified, Azure cost impact) and green CI. Related general fixes from one live series may share one pull request (each with its own failing test and commit). **The main session merges** (merge commit) once all required CI checks are green and the reviewers of rule 3 returned `approve`, then summarises the merge for the owner (ADR-0009). Never push to `main` directly, never merge with failing or pending checks, never use admin overrides; force pushes are denied in `.claude/settings.json`. Reviewed `feat/`, `fix/`, `docs/` and `infra/` branches may be pushed without asking (owner, 2026-11-24). Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; PR descriptions end with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
3. **Review before PR.** Run `code-reviewer` on the diff (with the spec only, not your reasoning). Prompt, knowledge-note and tool-code changes also need `cfd-reviewer`. A `changes` or `reject` verdict blocks the PR.
4. **Azure: announce, then work; no spending beyond the envelope.** Standing approval (owner's decision, 2026-11-14): inside `rg-cfdagent` and the approved envelope (M0-M2: at most $35, raised from $30 by the owner on 2026-11-14), the main session runs `az` commands, including create, update, delete, role assignments and Bicep deployments, without asking per command. Before starting a task that uses Azure, it tells the owner in chat, in a few sentences, what will be done on the machine or in Azure and what it costs (VM time only, or also changes to resources, with the cost estimate), and then works without further questions in that task. Still needing explicit chat approval first: anything outside `rg-cfdagent` or at subscription or Entra level (`az account`, `az ad`), deleting the resource group, the storage account or the `runs` container (run results are not in git), any task or campaign estimated above $5 and anything that would exceed the envelope. These exceptions are a written rule that the session follows, not a technical barrier: `.claude/settings.json` blocks only the common delete commands for the resource group, the storage account and storage containers (and force pushes) as a backstop, and does not cover every route (`az rest`, `az resource delete`, blob deletion). The project's own deployment (`infra/main.bicep` through `infra/scripts/deploy.ps1`, including its subscription-scope `what-if` and `create`) counts as inside `rg-cfdagent`. Starting, stopping or deallocating the project VM and running tests or benchmarks inside the envelope need no approval either. Every infra change comes with a cost estimate.
5. **No secrets.** No keys, tokens, passwords, subscription IDs, IP addresses or e-mail addresses in the repository. Parameters that need them read environment variables. Authentication is keyless (managed identity, Entra ID). gitleaks runs in pre-commit.
6. **Generality rule.** Prompts, knowledge notes and tool code contain only general CFD/OpenFOAM knowledge, never anything specific to a test case. Tool code in `src/` must not mention cavity, pipe or cylinder. Improvements found while debugging are phrased as general rules. Case-specific content lives only in `benchmarks/` and `tests/fixtures/`. `cfd-reviewer` blocks violations.
7. **Blind evaluation.** Agents must never be able to read `benchmarks/` reference data or acceptance criteria during a run. In M0 keep them out of `src/cfdagent/knowledge/`. `benchmarks/generality/**` is also under a `Read` deny rule in `.claude/settings.json`; only the owner lifts and restores it, by hand, and a session that changes pipeline code does not read it or the journal entries of the generality tasks (ADR-0010 points 5 and 6).
8. **No simulation results in git.** Results go to Azure Blob Storage; `examples/` is curated by hand later.
9. **Pipeline invariants.** CadQuery creates every geometry; there is no blockMesh path (blockMesh only for test fixtures). 2D cases are one cell thick with `empty` front and back patches. Max 4 MPI ranks. OpenFOAM is ESI (openfoam.com) with the exact version pinned in the Dockerfile.
10. **Journal.** Invoke the `scribe` agent at each milestone and at the end of every work session. Larger architecture decisions also become ADRs.
11. **Line endings are LF** (`.gitattributes`); shell scripts run in Linux containers.
12. **Stay in scope.** Do only the task at hand; if the plan or spec is unclear or wrong, stop and ask the owner.

## Local agents (`.claude/agents/`)

| Agent | Use for |
|---|---|
| `implementer` | Implements one plan task with TDD, in scope, ending with green tests and a plain-language summary |
| `code-reviewer` | Independent review of a diff against the spec; verdict approve / changes / reject |
| `cfd-reviewer` | Physics, numerics, benchmark references and thresholds, generality-rule guard |
| `infra-engineer` | Bicep, Docker, GitHub Actions, Azure; cost estimate with every change; deploys under the standing approval of rule 4 |
| `scribe` | Research journal and ADRs |
| `report-writer` | Final report, six stages with owner approval |

The main session coordinates: it plans, delegates, and makes sure nothing merges without green CI and an approving review (ADR-0009). Owner approval points: design decisions and ADRs, CFD results at milestones, Azure work outside the standing approval of rule 4.

## Key commands

```bash
uv sync                                              # create the environment
uv run pytest                                        # unit tests (default: tests/unit)
uv run ruff check . && uv run ruff format --check .  # lint and format check
uv run pre-commit install                            # once per clone: run the hooks on every commit
uv run pre-commit run --all-files                    # ruff, gitleaks, line endings

docker build --target test -f docker/Dockerfile -t cfdagent:dev .  # test image: toolchain + pytest (the default target `runtime` is the shipped image without pytest)
uv run pytest -m sandbox tests/sandbox              # sandbox tests drive real containers (need Docker and the image)
# integration tests run inside the image, with the repository bind-mounted at /work
docker run --rm -v "$PWD:/work" -w /work cfdagent:dev pytest -m integration tests/integration
```

Calibration (a hand-written solution of a benchmark through the toolchain and the Scorer; minutes, no LLM, run in the image; Git Bash needs the `MSYS_NO_PATHCONV=1` prefix):

```bash
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" -w /work cfdagent:dev pytest -m calibration tests/calibration/test_cavity_re1000.py -s
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" -w /work cfdagent:dev python scripts/run_calibration.py tests/fixtures/handwritten/cavity_re1000 --benchmark cavity-re1000   # prints the Scorer table; --keep DIR keeps the work directory; --gate also runs the Solver Runner convergence gate (fixture.json needs time_dependence and periodic_outputs); --allow-generality for a benchmark of the generality set
```

The command-line interface (`uv run cfdagent ...` on a development machine, plain `cfdagent` on the VM, where `/usr/local/bin/cfdagent` loads `/etc/cfdagent/env`). A live run calls the model and costs money, so rule 4 applies; it needs Docker, the sandbox image (`CFDAGENT_IMAGE`, default `cfdagent:runtime`) and `CFDAGENT_LLM_ENDPOINT`:

```bash
cfdagent run --benchmark cavity-re100                   # from the repository root: benchmarks/ is read relative to the working directory
cfdagent run task.md [--detach] [--no-upload] [--model <deployment>] [--reasoning-effort low|medium|high] [--repair-mode fresh|in_place] [--max-cost-usd <usd>] [--wall-clock-min <1-360>]   # repair mode of a retry: fresh (default) or in_place (ADR-0005); cost cap default $1, wall clock default 120 min
cfdagent status <run-id>                                # state, stage, cost
cfdagent logs <run-id> --follow                         # stage events until the run has ended
cfdagent list --limit 10                                # recent runs
python scripts/verify_sandbox.py                        # seven sandbox checks on the machine that runs the executors (on the VM: /opt/cfdagent-host/bin/python); any FAIL blocks live runs
python scripts/replay_scripted_run.py tests/fixtures/scripted/cavity_pipeline.json   # whole pipeline with a scripted model, real sandbox and upload: no LLM cost (VM time only)
scripts/vm-host-setup.sh <commit> --llm-endpoint <url> --storage-account-url <url>   # on the VM, as root; see docs/runbooks/vm-host.md
python scripts/run_campaign.py <plan.json> --log <file.jsonl>   # M3 campaign, from the repository root with the host environment loaded: costs money (rule 4); budget stop and repeat guard, one log per campaign; plan format and exit codes in its docstring
python scripts/campaign_table.py --log <file.jsonl> --notes <notes.json> <run_record.json>...   # results table from run records; notes format in its docstring
```

`cfdagent run` exits with 0 (completed), 1 (failed), 130 (interrupted) or 2 (usage error). Exact VM steps, observed numbers and the run-command form are in `docs/runbooks/vm-host.md` and `docs/runbooks/m1-first-run.md`.

Integration tests need the image; on the host `uv run pytest -m integration` collects nothing (default `testpaths` is `tests/unit`), and `tests/integration` is skipped there because `WM_PROJECT_VERSION` is unset.

**Docker on the Windows laptop.** The command above works as written in PowerShell with `$PWD` written as `${PWD}`:

```powershell
docker run --rm -v "${PWD}:/work" -w /work cfdagent:dev pytest -m integration tests/integration
```

In Git Bash, MSYS rewrites `/work` into `C:/Program Files/Git/work` and Docker rejects the working directory. Prefix the command with `MSYS_NO_PATHCONV=1` (or `export MSYS_NO_PATHCONV=1` once per shell):

```bash
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" -w /work cfdagent:dev pytest -m integration tests/integration
```

Image notes: OpenFOAM ESI is sourced for `docker run <image> <cmd>` (entrypoint), `docker exec ... bash -c` (`BASH_ENV`) and interactive shells. The container user is `cfd` (uid 1000); the bind-mounted repository may belong to another uid (GitHub runner 1001), so tests must write only to pytest's `tmp_path`, never into `/work`. `cfdagent` is also installed in the image, but pytest puts `/work/src` first (`pythonpath = ["src"]`), so mounted sources win. PyVista renders off-screen through EGL (Mesa software rasteriser); no X server or GPU is needed.

On the Windows laptop Azure CLI is not on PATH: `C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd`. `az` calls run without a permission prompt under the standing approval of rule 4 (the catastrophic ones are denied in `.claude/settings.json`); tell the owner before the first one in a task.

## Session routine

At the start of a session:

1. Read this file, then the plan task or the issue you are working on, then the design sections it cites.
2. Check `git status` and the current branch; do not start work on a dirty tree you did not make.
3. Look at the latest entries in `docs/journal/` to see what happened last.

At the end of a session:

1. Run `uv run pytest` and the lint commands; report what passed and what did not, with the command output.
2. Invoke `scribe` to record decisions, obstacles, experiments and observations of the session.
3. Summarise for the owner in Polish: what is done, what is verified, what needs a decision, any Azure cost incurred.

## Definition of done for a task

- The failing test existed first and now passes; the whole suite passes.
- Lint and format are clean; pre-commit hooks pass (never skip them).
- `code-reviewer` returned `approve` (and `cfd-reviewer` for prompts, notes and tool code).
- No secrets, no identifiers, no simulation results, no case-specific content in `src/`.
- The PR description states what, why, how verified and the Azure cost impact (zero if none).
- The journal is up to date for anything the report will need.

## Markers and conventions

- pytest markers: `integration` (needs Docker, OpenFOAM, Gmsh or services), `sandbox` (needs Docker and the image; drives real executor containers), `e2e` (real model, costs money, manual trigger only).
- Python 3.12, `uv`, `ruff` with line length 100.
- Deliberately omitted: CONTRIBUTING, CODE_OF_CONDUCT, CHANGELOG, project boards. Release notes replace a changelog.
