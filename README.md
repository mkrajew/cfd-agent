# cfd-agent

[![ci](https://github.com/mkrajew/cfd-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/mkrajew/cfd-agent/actions/workflows/ci.yml)
[![release](https://img.shields.io/github/v/release/mkrajew/cfd-agent)](https://github.com/mkrajew/cfd-agent/releases/latest)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Can LLM agents perform a complete CFD simulation from a plain-language task, with no human in the
loop?** You describe a flow problem in English; agents build the geometry (CadQuery), the mesh
(Gmsh) and the case (OpenFOAM), run the solver, and report the results (PyVista).

**[Final report (PDF)](docs/report/cfd-agent-report.pdf)** ·
**[Raport po polsku (PDF)](docs/report/pl/raport-cfd-agent-pl.pdf)** ·
[Design](docs/design/2026-10-28-cfd-agent-design.md) ·
[Research journal](docs/journal/)

This is a university research project. It is finished (2026-12-13).

## The answer in short

**Only in a limited sense.** A general coding agent (Claude Code) passed all seven tasks. The
pipeline built in this project passed only the lid-driven cavity, the simplest case, and solved
neither of the two tasks kept aside to test generality.

"Passed" means that a deterministic Scorer found every scored quantity within its tolerance of
**reference data** that the agents had no access to (in M4 by rules and an audit, not by a technical
barrier). The tolerances are wide, so a pass is not a statement of accuracy.

| Series | What ran | Development tasks passed | Generality tasks passed |
|---|---|---|---|
| M1 | Early pipeline (no Critic or fix loops), `gpt-oss-120b` (open-weight) | 2 of 5 runs (one task) | not run |
| M2 | Pipeline, `gpt-oss-120b` | 3 of 15 runs (all on one task) | not run |
| M3 | Pipeline, `gpt-5.4` (commercial) | 2 of 5 runs | 0 of 2 runs |
| M4 | Claude Code, `claude-opus-5-5`, no pipeline, one attempt series per task | 5 of 5 tasks | 2 of 2 tasks |

These are observations, not success rates: the numbers of runs are very small. The series differ in
model, working method, limits and build, so **they do not compare models or designs**. The pipeline
was built and tuned on the five development tasks (dozens of earlier live runs; the first 22 of M1
all failed), so passes on them are not evidence about unseen tasks.

![Outcome of every run in the four series: the stage at which it ended, or the Scorer's verdict](docs/images/outcomes.png)

*Every filled cell is one run (for M4, one series of up to three computations); dotted cells were not run. A stage name means the run
ended there and nothing was scored.*

## Results in pictures

### Lid-driven cavity: pipeline and Claude Code against reference data

![Centreline velocities at Re 100 and Re 1000 compared with Ghia et al.](docs/images/cavity.png)

*Centreline velocities at Re 100 and Re 1000: the M3 pipeline runs (`gpt-5.4`), the declared M4
results and the tabulated values of Ghia et al. (1982). All four runs shown passed (threshold 0.05 of
the lid speed). The M3 run at Re 1000 was not iteratively converged.*

### Cylinder at Re 100: vortex shedding (Claude Code, not the pipeline)

![Vorticity in the cylinder wake with drag and lift coefficients against time](docs/images/cylinder.png)

*M4. The Strouhal number and mean drag were scored against reference data and passed; the field
picture itself was not compared with anything. The pipeline never got a cylinder result to scoring.*

### Backward-facing step at Re 100: a generality task (Claude Code, not the pipeline)

![Streamlines behind a backward-facing step and wall shear stress along the bottom wall](docs/images/step.png)

*M4: reattachment length 4.988 step heights against a reference of 5.11 (2.4 %, threshold 8 %). The
pipeline's M3 run on this task completed and failed with 4.346 (14.9 %). This reference value is
weak to moderate.*

## How the pipeline works

![Pipeline stages from task text to Scorer, with a deterministic gate after every agent stage](docs/images/pipeline.png)

A deterministic orchestrator, a plain Python state machine, calls one LLM agent per stage. The
points that matter:

- **A check after every stage.** A failed gate returns the errors to the agent; the solver gate and
  the Critic can send the work back to an earlier stage. Attempts, cost and wall-clock time are
  capped.
- **"Ran" and "right" are measured separately.** The Critic judges physical consistency only; the
  Scorer runs once, afterwards, and cannot trigger a retry.
- **Generated code is sandboxed.** Scripts written by a model run in containers without network
  access or credentials.
- **General knowledge only.** Prompts and notes contain nothing specific to a test case. The agents
  can search the stock OpenFOAM tutorials, some of which are close relatives of the test cases.

The tasks tested were incompressible, single-phase, laminar flows in two-dimensional or axisymmetric
geometries; of these the pipeline passed only the lid-driven cavity. Turbulence, compressibility,
heat transfer and 3D were not tested.

## Where the pipeline failed

In M2 and M3, 15 of 22 pipeline runs ended before a result could be scored, 13 of them while
preparing the solver's input: surface names, one-cell-thick meshes, complete and valid OpenFOAM
dictionaries. **The dominant problem was to produce valid input, not a wrong flow solution**, although
a run that stops early says nothing about the solution it would have reached. Other recurring
problems were repeating the same error despite a correct error message, wrong run-time estimates, and
relaxing the convergence criterion to get past the gate.

The Critic is not a substitute for reference data. In the seven M2 and M3 runs with both a Critic
verdict and a Scorer result, the two agreed in four, and the Critic reported success for both results
that failed.

## Reading the results with care

- **Only the requested numbers are scored.** No grid or domain independence is shown by a pass.
- **Training knowledge cannot be excluded.** These are classic published cases.
- **M4 is not evidence about the pipeline design.** It used another model, one continuous context,
  unlimited local checks on a laptop, up to three computations per task and access to its own earlier work. It
  is unknown which of these differences matters. Its usage was not metered.
- **M4 blindness rests on rules and an audit**, not on a technical barrier
  ([ADR-0011](docs/adr/0011-m4-claude-code-blind-arm.md)). Before declaring, the cylinder Re 20
  session wrote that its result "matches the reference values", without saying which, and the sessions
  ran in the auto permission mode, a deviation from the protocol
  ([scoring](docs/journal/2026-12-12-m4-scoring.md)).
- **The pipe and flat-plate references are theoretical solutions**, so they are weaker evidence of
  blindness.
- **The two generality tasks are not fully independent**: their texts were drafted with Claude's
  help.

Errors, costs and the full list of limitations are in the
[report](docs/report/cfd-agent-report.pdf). The campaigns are recorded in the journal:
[M1](docs/journal/2026-11-12-m1-task-23-first-completed-runs.md),
[M2](docs/journal/2026-11-25-m2-task-19-acceptance-series.md),
[M3](docs/journal/2026-12-02-m3-complete.md) and [M4](docs/journal/2026-12-12-m4-complete.md).

## Quick start

`cfdagent run` needs Docker with the sandbox image, a model endpoint and, optionally, a Blob Storage
account for the results. Authentication is keyless (Entra ID, for example `az login` or a managed
identity). A run calls a model and costs money.

With Python 3.12 and [uv](https://docs.astral.sh/uv/) (this path was not run end to end; the
verified set-up is the Linux VM described below):

```bash
uv sync
docker pull ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8          # release v0.3.0
export CFDAGENT_IMAGE="ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8"
export CFDAGENT_LLM_ENDPOINT="https://<account>.services.ai.azure.com/openai/v1/"
export CFDAGENT_STORAGE_ACCOUNT_URL="https://<storage-account>.blob.core.windows.net"  # optional
export CFDAGENT_RUNS_DIR="$HOME/runs"                                                  # default

uv run cfdagent run --benchmark cavity-re100               # from the repository root
uv run cfdagent run task.md                                # your own task, written in Markdown
```

`CFDAGENT_LLM_AUTH=api_key` with `CFDAGENT_LLM_API_KEY` selects key authentication instead. The
default model is `gpt-oss-120b` and the default cost cap is $1.00 per run.

On this path, prefix the commands below with `uv run`. **Your own task has no reference data:** its
result is assessed by physical checks only, which is not validation.

| Command | What it does |
|---|---|
| `cfdagent run task.md --detach` | Start in the background and print the run id |
| `cfdagent run task.md --model <deployment>` | Use another deployment (only those with a known price) |
| `cfdagent run task.md --no-upload` | Keep the results on this machine only |
| `cfdagent status <run-id>` | State, stage and cost |
| `cfdagent logs <run-id> --follow` | Stage events until the run ends |
| `cfdagent list` | Recent runs |

The exit code of `run` is 0 (completed), 1 (failed), 130 (interrupted) or 2 (usage error). After a
successful upload only the newest 10 local run directories are kept; runs that were not uploaded
completely are never deleted.

**The project's Azure VM.** `scripts/vm-host-setup.sh` installs the command, the image and the
configuration; see the [VM runbook](docs/runbooks/vm-host.md) and
[`infra/`](infra/README.md) for the Bicep deployment. The VM is deallocated since the project ended.

Tests that need no model and cost nothing: `uv run pytest`.

## Repository map

| Path | Contents |
|---|---|
| [`src/cfdagent/`](src/cfdagent/) | CLI, orchestrator, agents and their prompts, tools, knowledge notes |
| [`benchmarks/`](benchmarks/) | Task texts, reference data and acceptance criteria (hidden from agents) |
| [`tests/`](tests/) | Unit, integration and sandbox tests |
| [`docker/`](docker/), [`infra/`](infra/) | The toolchain image and the Azure infrastructure |
| [`scripts/`](scripts/) | VM set-up, campaign and verification scripts |
| [`docs/report/`](docs/report/) | Final reports, figures and the data behind them |
| [`docs/journal/`](docs/journal/), [`docs/adr/`](docs/adr/) | What happened and why it was decided |

## Possible next steps

The project is closed; these follow from what remains unknown:

1. Run the same model with and without the pipeline, with equal limits and repeats per task.
2. Use new tasks written without any LLM, with references that are not in textbooks.
3. Repair the known weaknesses: the one-cell-thick mesh, the unchecked run-time estimate, the
   convergence gate, and solutions that are never scored after a Critic send-back.
4. Give the pipeline's agents cheap trials before an attempt counts.
5. Extend the physics only after the simple cases are reliable.

## Citation and license

To cite the software, use [`CITATION.cff`](CITATION.cff). Released under the [MIT License](LICENSE).
