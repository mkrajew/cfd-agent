---
title: "Can LLM agents perform a complete CFD simulation from a natural-language task?"
subtitle: "Final report of the cfd-agent project"
author: "Mateusz Krajewski"
date: "December 2026"
abstract: |
  This report describes a proof of concept that tests one hypothesis: agents based on large language models (LLMs) can autonomously perform a complete computational fluid dynamics (CFD) simulation from a natural-language task description, from geometry to analysis. A pipeline was built in which a deterministic orchestrator drives seven LLM agents through CadQuery, Gmsh and OpenFOAM, with automatic checks between the stages. A separate program, the Scorer, compares the final quantities with reference data that the agents cannot read. In the main series with an open-weight model (`gpt-oss-120b`), 3 of 15 runs passed this comparison, all of them on one task. With a commercial model (`gpt-5.4`), 2 of 7 runs passed, one run per task, and neither of the two tasks reserved for testing generality did. Of these 22 runs, 15 ended before a result could be scored, most often while geometry, mesh or solver input files were being produced. In a further experiment a general coding agent (Claude Code with `claude-opus-5-5`) solved the same seven tasks without the pipeline and without access to the project's reference data, with unlimited trials on a laptop and up to three full computations per task. Its declared results passed the comparison in 7 of 7 tasks, with one attempt series per task. Full automation of these simple cases is therefore possible, but the pipeline built in this project did not achieve it reliably. The numbers of runs are too small for success rates, the experiments do not compare models, and training knowledge of these classic cases cannot be excluded.
---

# Introduction

## Motivation

A CFD study needs several different skills. The engineer turns a question into a well-posed problem, draws the geometry, builds a mesh, chooses a solver, schemes and boundary conditions, judges convergence, and extracts and interprets the result. Each step has its own tools and file formats, and an error in any of them can spoil the final number without any warning. LLMs can write code and configuration files and can use tools, so the question arises whether they can carry out the whole chain on their own.

Two properties make CFD a demanding test. First, the chain is long, and a failure in one stage stops everything after it. Second, a simulation can run to the end and still be wrong. "It ran" and "it is right" must therefore be measured separately. This report keeps the two apart throughout.

## Hypothesis and questions

The project tests one hypothesis:

> LLM-based agents can autonomously perform a complete CFD simulation from a natural-language task description (geometry, meshing, case set-up, solving, post-processing and analysis) without human intervention.

It was planned as a proof of concept in which a negative or partial result is also a valid result. Four questions structure the report:

1. Can the pipeline built here take a task text to a result that agrees with reference data?
2. Where do runs fail, and what kinds of error end them?
3. Is the toolchain able to reach the references at all, and can an LLM agent do so without the pipeline?
4. What does a run cost in money and time?

## The four series M1 to M4

The work went through four series of experiments. Their names are used throughout the report.

- **M1** (November 2026): the first working pipeline, without the Critic and without fix loops, tested on one task with the open-weight model `gpt-oss-120b`.
- **M2** (November 2026): the full pipeline with the same model, tested on five development tasks, three runs each.
- **M3** (30 November and 2 December 2026): the improved and frozen pipeline with the commercial model `gpt-5.4`, one run on each of seven tasks, two of which were new to the pipeline.
- **M4** (9 December 2026): no pipeline. A general coding agent, Claude Code with the model `claude-opus-5-5`, solved the same seven tasks on its own.

M1 to M3 test the system that the project built. M4 asks whether an LLM agent with the same tools can reach the references at all.

## Related work

Several recent systems let LLMs operate OpenFOAM. MetaOpenFOAM [@chen2024] splits the work between agents with fixed roles and retrieves OpenFOAM tutorials. OpenFOAMGPT [@pandey2025] combines retrieval with an iterative correction loop. Foam-Agent [@yue2025] generates case files in the order of their dependencies. ChatCFD [@fan2025] adds structured knowledge and error location; on its own set of 315 cases its authors report 82.1 % execution success and 68.12 % "physical fidelity", which shows how far the two measures can lie apart. CFDLLMBench [@somasekharan2025] offers a benchmark suite for the CFD skills of LLMs.

This project is much smaller than these studies and does not compete with them in breadth. Its emphasis is different: every case starts from CAD, every stage has a deterministic check, and the agents' results are compared with reference data only after the run, by a program that the agents cannot influence.

## Scope

The validated scope is incompressible, single-phase, laminar flow in two-dimensional and axisymmetric geometries. Turbulence, compressibility, heat transfer and three-dimensional flows were not tested. The design allows any task to be attempted, but a result without reference data is assessed by physical checks only and is labelled that way.

# The multi-agent system

## Overview

Figure \ref{fig:pipeline} shows the pipeline. Three terms are used throughout. A **gate** is an automatic check that a stage must pass. The **Critic** is an LLM agent that reviews the finished run. The **Scorer** is an ordinary program that compares the result with reference data. The user writes a task in English. A deterministic orchestrator, a plain Python state machine, calls one LLM agent per stage. Every agent works in its own directory with a small set of allowed tools. The stages and their checks are listed in Table \ref{tab:stages}.

![The pipeline. Each agent stage ends with a check. A failed check returns the errors to the same agent; the Solver Runner and the Critic can send the work back to an earlier stage. The Scorer runs once, after the Critic, and cannot trigger a retry.\label{fig:pipeline}](figures/fig_pipeline.pdf){width=100%}

| Stage | Output | Deterministic check (gate) |
|:----------|:----------------------|:------------------------------------------|
| Planner | Structured case specification | Schema; consistency of derived numbers; estimated run time within limits |
| Geometry | CadQuery script, STEP file, named boundaries | One valid solid; dimensions and volume as planned; every surface named exactly once |
| Mesh | Gmsh script, OpenFOAM mesh | `checkMesh`; patch names; quality limits; one cell thick for 2D cases; run time scaled to the real cell count |
| Case Setup | OpenFOAM dictionaries | Files complete and readable; boundary conditions fit the patches; short trial run |
| Solver Runner | Solved case and logs | Run finished; steady state or periodic regime reached |
| Analyst | Requested quantities, plots, text | All requested quantities present and finite; convergence discussed |
| Critic | Verdict on physics and consistency: success, partial or failed | Verdict complete and free of contradictions; at most two send-backs |

Table: Stages of the pipeline and their checks. \label{tab:stages}

The agents do not talk to each other. A stage passes files to the next one: the plan (called `CaseSpec`), the STEP geometry with a list of boundary surfaces (the boundary manifest), the mesh, the case dictionaries, the solver logs and the analysis. Each agent therefore starts with a fresh context and knows about earlier stages only what is written in those files. This keeps the contexts small and makes every hand-over visible, and it also means that an agent cannot ask an earlier one what it meant.

## The seven agents

**Planner.** The Planner turns the task text into a structured plan: dimensionality, flow regime, fluid, reference scales, geometry, boundary roles, solver, requested outputs, assumptions and an estimate of cells, run time and memory. It has a calculator and is told to use it for every derived number. Its check verifies the schema, the consistency of derived values such as the fluid volume and the bounding box, and whether the estimated resources are within the limits.

**Geometry.** This agent writes a CadQuery script that builds the fluid domain and names every boundary face. It can write and read files, use the calculator, search the notes and tutorials and run the check. The check runs the script and verifies that there is one valid solid, that its size and volume agree with the plan and that each face belongs to exactly one named surface.

**Mesh.** The Mesh agent writes a Gmsh script that reads the STEP file and the manifest. Helper functions for naming the faces and for finding the base face of a one-cell-thick mesh are provided. The check converts the mesh to OpenFOAM, runs `checkMesh`, compares patch names and cell limits, requires one cell through the thickness in two-dimensional cases and rescales the run-time estimate to the actual cell count.

**Case Setup.** This agent writes the dictionaries of the OpenFOAM case around the finished mesh: initial and boundary conditions, material properties, schemes, linear solvers, time control and the function objects that write the requested quantities. It can validate the dictionaries without using an attempt. The check ends with a trial run of 3 time steps.

**Solver Runner.** The Solver Runner starts the solver, chooses the number of parallel ranks, reads the log and reports what happened. It cannot change the case. When a run fails or does not converge, it gives a diagnosis and names the stage that should fix the cause, which is Case Setup or Mesh.

**Analyst.** The Analyst writes a post-processing script that extracts the requested quantities, plots them and writes a short analysis with a statement on convergence and conservation. It may run a few OpenFOAM post-processing utilities on a copy of the case. Its check requires every requested quantity to be present and finite and the convergence to be discussed.

**Critic.** The Critic reviews the finished run with a fresh context. It can read files and use a calculator, and change nothing, for at most 12 model turns, and then returns a structured verdict with four required checks: requested outputs, task parameters, convergence and plausibility. It has no reference data. It can send the work back to an earlier stage with an instruction.

## Checks, retries and fix loops

Each stage has at most three attempts per pass. If the solver gate fails, or the Critic objects, the orchestrator starts a new pass from an earlier stage, at most ten times per run. A run also ends when it reaches its limit of cost or wall-clock time. All requests, replies, scripts and logs are stored, together with a machine-readable run record.

The **convergence gate** belongs to the Solver Runner. For a steady case it is satisfied when the solver stops by its own residual criterion (`residualControl`), or when every monitored quantity changes by less than 0.1 % over the last tenth of the run and the final initial residuals are below $10^{-4}$. For a periodic case it requires at least 10 periods in the developed part of the record and agreement of mean and amplitude within 2 %. The limits of a run are listed in Table \ref{tab:limits}.

\Needspace{5cm}

| Limit | Value |
|:----------------------------------------------|:-------------------------------------------|
| Attempts per stage and pass | 3 |
| Model turns per attempt | 40 (Case Setup 60) |
| Fix loops per run | 10 |
| Send-backs by the Critic | 2 |
| Parallel solver ranks | at most 4 |
| Cells | at most 2,000,000 |
| Estimated solver run time | 90 min |
| Wall-clock time and model cost per run | 2 h and \$1 by default; 4 h and \$10 in M3 |

Table: Limits of a pipeline run. \label{tab:limits}

## Critic and Scorer

The two judges of a run are deliberately different. The Critic is an LLM and decides on physical grounds whether the result is credible; it works without reference data and can change what happens next. The Scorer is an ordinary program that holds the reference data; it runs once, after the Critic has finished, and its result never returns to an agent. The Critic therefore controls the loop, and only the Scorer says whether a result is correct within the tolerances.

## Knowledge available to the agents

The agents have two sources besides their prompts: the tutorials distributed with OpenFOAM and seven short notes written by the project, on CadQuery, Gmsh, function objects, forces and coefficients, the axisymmetric wedge, steady solvers and the transient time step. The notes record, in general form, rules from documentation checks, trial runs and failed runs.

Four design decisions matter for interpreting the results:

- **All geometry goes through CAD.** CadQuery creates every body and Gmsh [@geuzaine2009] meshes it; OpenFOAM's own block mesher is not used. This keeps the path general, and it makes meshing harder for simple shapes.
- **Generated code runs in a sandbox.** Scripts written by a model run as a normal user in containers without network access or credentials, and only through an allowed list of tools.
- **Prompts and notes are general.** They may contain general CFD and OpenFOAM knowledge, but nothing specific to a test case. Every change was reviewed against this rule.
- **The agents can search the stock OpenFOAM tutorials.** Some of these are close relatives of the test cases.

The solver is OpenFOAM [@weller1998] in the ESI version v2512, restricted to three incompressible solvers: `icoFoam` (transient, laminar), `simpleFoam` (steady) and `pimpleFoam` (transient). Plane flows are computed on a mesh one cell thick whose front and back faces are excluded from the solution (`empty` patches). Axisymmetric flows are computed on a thin wedge, also one cell thick. `checkMesh` is OpenFOAM's mesh quality check. The whole toolchain is one Docker image with pinned versions. It ran on one Azure virtual machine with 4 virtual CPUs and 16 GB of memory.

## Sandbox and run records

Each script or solver call runs in a fresh container from the project image. The container has no network, no Linux capabilities, a read-only root file system, bounded memory, processors and processes, and a non-root user. The only directory mounted into it is the run directory, and no environment variables are passed, so cloud credentials and keys do not reach generated code. The repository and the reference data are not mounted.

A run leaves a directory with the task text, the plan, scripts, mesh, case, logs, plots, a summary, the full transcript of model requests and replies and a run record with stages, attempts, tokens, cost and outcome. The directory is copied to cloud storage, so that a run can be examined after the virtual machine has been stopped. The failure analysis in this report rests on these records.

# Infrastructure in the Azure cloud

## Resources

The environment is one resource group in Microsoft Azure, described in Bicep files and created by one subscription-level deployment. Table \ref{tab:azure} lists its parts. The model `gpt-5.4` was first deployed outside the template and recorded in it later.

| Resource | Configuration | Purpose |
|:----------------------|:---------------------------------------------------|:-------------------------------|
| Virtual machine | `Standard_D4as_v4`: 4 vCPU, 16 GB, Ubuntu 24.04, Docker, 64 GiB disk | orchestrator and computations |
| AI Services (Foundry) | deployments `gpt-oss-120b`, `gpt-5.4` and `Llama-3.3-70B-Instruct` (not used in any series) | models of the agents |
| Blob Storage | containers `runs` and `m4-blind` | run records and results |
| Network | virtual network, static public IP address, security group | only SSH is open inbound |
| Managed identity | roles for the models, the storage and stopping the VM itself | access without stored keys |
| Budget | 100 USD per month, alerts at 25, 50, 75 and 90 % | cost control |

Table: Resources in Azure. \label{tab:azure}

The models are billed per token and need no dedicated hardware. The virtual machine has no graphics processor; the computations run on its processor cores. Because no suitable machine size was available in the region of the models, the machine, its network and the storage are in a second region.

## Operation

The environment was operated from a laptop with the Azure command-line interface (`az`):

- `az login` signs in;
- `az deployment sub what-if` previews changes of the infrastructure and `az deployment sub create` applies them;
- `az vm start` and `az vm deallocate` start and stop the machine, so that compute is paid for only while it is used;
- `az vm run-command invoke` runs a script on the machine without an interactive connection;
- `az storage blob` lists, uploads and downloads files in the storage.

SSH with a key is the second way to reach the machine and was used for set-up, monitoring and repairs.

**A pipeline run** takes place on the virtual machine. The command `cfdagent run` starts the orchestrator, which calls the models in Azure AI Foundry, executes generated code in containers on the same machine and writes the run directory, which is then uploaded to the `runs` container. A run can be detached from the terminal and followed later.

**An M4 computation** is split. Claude Code works on the laptop and checks geometry, mesh and a few solver steps there. For a full computation it places the case in the `m4-blind` container, starts the machine, runs the case through `run-command`, downloads the results and deallocates the machine. There were 14 such computations, each with its own start and stop.

## Security

Access to models and storage uses Entra ID and the managed identity of the machine, and no keys or passwords are stored in the repository. A firewall rule on the machine blocks containers from the service that issues identity tokens. SSH accepts only key authentication, password and root logins are disabled, and repeated failed attempts are banned. SSH is open to the Internet because the owner's network address changes, which is an accepted risk.

## Cost control

The machine deallocates itself after 30 minutes without activity and is also shut down daily at 23:00. Every run has a cost cap for model calls, the M3 campaign had a budget stop, and the Azure budget sends alerts. A running hour of the machine costs about \$0.21. The idle environment (disk, address and storage) costs about \$8.60 per month.

# Evaluation method

## Test tasks and reference data

Table \ref{tab:tasks} lists the seven tasks. Five are **development tasks**: the pipeline was built and debugged on them. Two are **generality tasks**: flow types that the pipeline never saw before its code, prompts and image were frozen. The two sets are always reported separately.

| Task | Set | Scored quantities | Reference | Tolerance |
|:--------------------|:-----|:-----------------|:-------------------------|:-------------|
| `cavity-re100` | dev. | Profiles of u and v on the centrelines | @ghia1982 | 0.05 of lid speed |
| `cavity-re1000` | dev. | Same | @ghia1982 | 0.05 of lid speed |
| `pipe-re500` | dev. | Velocity profile; pressure drop | Hagen-Poiseuille, analytic | 3 % of centreline velocity; 5 % |
| `cylinder-re20` | dev. | Drag coefficient; recirculation length | 2.025, from values in @fornberg1980; 0.93 D, @coutanceau1977 | 4 %; 10 % |
| `cylinder-re100` | dev. | Strouhal number; mean drag coefficient | 0.16 to 0.17, around 0.164 [@williamson1988; @williamson1989] and 0.165 [@park1998]; 1.34 | in range; 5 % |
| `step-re100` | gen. | Reattachment length $x_r/h$ | 5.11, from five published values | 8 % |
| `flat-plate-re1e5` | gen. | Skin friction at mid-plate | 0.00297, Blasius solution | 5 % |

Table: Test tasks. "dev." = development set, "gen." = generality set. \label{tab:tasks}

The exact definitions matter for judging the errors:

- **Cavity:** side L = 1 m, lid speed 1 m/s. The error of a profile is the largest absolute difference from the tabulated points, in units of the lid speed.
- **Pipe:** diameter D = 10 mm, length 50 D, uniform inlet at 0.05 m/s. The profile is taken at 45 D and the pressure drop between 35 D and 45 D. Both lie behind the entrance region, which is about 29 D long at Re 500. The error of the profile is the largest absolute difference, divided by the centreline velocity.
- **Cylinder:** D = 0.1 m and a free stream of 1 m/s without walls. The recirculation length is measured from the rear surface of the cylinder. The Strouhal number is the dimensionless shedding frequency $fD/U$.
- **Step:** step height and inlet channel height are both h = 10 mm, so the channel doubles in height. The inlet has a parabolic profile 5 h upstream of the step, and the outlet lies 30 h downstream. Re = 100 is based on h and the mean inlet velocity. Studies that use the hydraulic diameter of the inlet call the same flow Re = 200.
- **Plate:** length 1 m, stream of 1.5 m/s, Re = $10^5$ based on the length. The local skin friction $C_f$ is taken at x = 0.5 m.

The texts give all these values, so no task tests whether an agent can formulate a problem from an incomplete description. The references assume ideal conditions, such as an unbounded stream. The size of the computed domain was left to the agents.

The references differ in strength:

- The **cavity** tables come from a 129 × 129 grid and have an error of their own. Our mesh study suggests about 0.005 to 0.009 at Re 100; this was not verified independently.
- The **cylinder drag** reference at Re 20 is the middle of published numerical values from 1.998 to 2.053. The recirculation length of 0.93 D is an experimental value; Fornberg's computation gives 0.91 D [@fornberg1980].
- The **step** reference is weak to moderate. It is the middle of five published values between 4.95 and 5.27. Only one of them was read in its own paper [@katsoudas2025]; the other four are quoted from a secondary source [@wei2026] whose definitions had to be inferred.
- The **pipe** and **plate** references are theoretical solutions, so these comparisons are checks against theory, not against independent measurements.

The generality tasks were not written independently of an LLM. A Claude session drafted both texts, and the owner of the project then wrote close versions of the drafts.

## How a result is judged

A result passes when the Scorer finds every requested quantity within its tolerance. The Scorer is an ordinary program. It runs once, after the Critic's verdict is final, and its result never goes back to an agent. Reference data and tolerances are not available to the agents during a run. This is called blind evaluation here. It withholds the project's files; it cannot remove what a model learned in training about these classic cases.

A pass means only that the scored numbers lie within the tolerances. The tolerances are wide, because they must cover the spread of the references and a reasonable discretisation error. The cavity tolerance at Re 100 is about a quarter of the largest negative velocity in the profiles, and a separate check showed that it already accepts a 20 × 20 mesh. Passes on the cavity therefore carry less weight than passes on the other tasks, whose tolerances are 3 to 10 % of the scored value. A pass is not proof of accuracy or of independence from mesh and domain.

The Critic's verdict is something else: an LLM's judgement based on physical checks, without reference data. Comparing it with the Scorer shows how far such a judgement can be trusted.

## Calibration of the toolchain

Before the agents were judged, each task was solved by fixed scripts, without an LLM in the run, using the same tools and the same Scorer. The scripts were prepared during development, with Claude Code; they are called hand-written here because they were not produced by a run of the pipeline. All seven hand-written solutions pass (Table \ref{tab:calibration}). The toolchain and tolerances therefore allow a correct solution to pass. These solutions were written with knowledge of the references and are not evidence for the hypothesis.

| Task | Errors of the hand-written solution | Tolerance |
|:------------------|:-------------------------------------------|:----------------|
| `cavity-re100` | u 0.0049; v 0.0087 | 0.05 |
| `cavity-re1000` | u 0.0054; v 0.0105 | 0.05 |
| `pipe-re500` | profile 0.0036; pressure drop 0.46 % | 0.03; 5 % |
| `cylinder-re20` | drag 0.55 %; recirculation length 0.97 % | 4 %; 10 % |
| `cylinder-re100` | Strouhal 0.1637 (in range); mean drag 0.43 % | range; 5 % |
| `step-re100` | 2.5 % | 8 % |
| `flat-plate-re1e5` | 1.15 % | 5 % |

Table: Calibration with hand-written, LLM-free solutions, compared with reference data. \label{tab:calibration}

## Configuration of the series

The results come from four series. Their set-ups differ in more than the model, as Table \ref{tab:series} shows, so **the series must not be read as a comparison of models**. In this report "stronger model" names the class of the model; the project did not measure the capability of any model.

| | M1 | M2 | M3 | M4 |
|:------------------|:----------------|:----------------|:----------------|:----------------|
| Who does the CFD | pipeline without Critic and fix loops | full pipeline | full pipeline, frozen (v0.3.0) | Claude Code, no pipeline |
| Model | `gpt-oss-120b` | `gpt-oss-120b` | `gpt-5.4` | `claude-opus-5-5` |
| Reasoning effort | medium | medium | medium | high chosen, not recorded |
| Tasks × runs | 1 × 5 | 5 × 3 | 7 × 1 | 7 × 1 |
| Limits | 2 h; \$1 per run | 2 h; \$1 per run | 4 h; \$10 per run | 3 computations per task, 1 h solver time each |
| Repeated attempt | empty directory | keeps earlier files | keeps earlier files | same session, all files |
| Convergence gate | no | yes | yes | yes |
| Model cost of the series | \$0.54 | \$1.93 | \$16.92 | not metered |
| Date | 12 Nov. | 25 Nov. | 30 Nov., 2 Dec. | 9 Dec. |

Table: Configuration of the four series. \label{tab:series}

`gpt-oss-120b` is an open-weight model and was chosen because of budget. `gpt-5.4` and `claude-opus-5-5` are commercial models. Within each series the code and the prompts did not change between runs.

# Development of the system

The pipeline was developed by running it, reading the records of failed runs, making a general correction and running it again. Table \ref{tab:dev} lists the main changes. "Observed afterwards" is what later runs showed; with a few runs and several changes at once it does not prove that a change caused the effect.

| Series | Problem seen | Change | Observed afterwards |
|:-----|:-----------------------|:---------------------------|:--------------------------------|
| M1 | replies of the model appeared empty; Analyst produced no result | dropped tool calls recovered from the raw output; ready-made reader for results | 2 of the next 5 runs completed and passed (both changes together) |
| M2 | a retry from an empty directory lost files | retry keeps the earlier files | no such run lost files, but one spent its whole time on repairs |
| M2 | wrong fluid volume or wedge bounds in the plan | consistency checks of the plan | pipe plans consistent afterwards; a cylinder volume was still wrong in two runs |
| M2 | faulty search for the base face of a one-cell mesh | helper function `base_face` | the next pipe run passed the mesh stage at once |
| M2 | the same tool call repeated until the turn limit | repetition is reported to the agent | a later Analyst wrote its script; in another run the message did not help |
| M2 | runs ended at once on a too large resource estimate | one further Planner attempt | did not take effect in the following series |
| M3 | force calculation failed one entry at a time | all problems reported together | not assessed separately |
| M3 | run time estimated before the mesh existed | estimate rescaled to the real cell count | acted on a wrong plan in `cylinder-re20` |

Table: Main changes between the series. \label{tab:dev}

## Empty replies in M1

**M1** aimed at one case, the cavity at Re 100. The first 22 live runs all failed. The most instructive cause was not CFD at all. The model often seemed to return empty replies. A separate experiment that replayed recorded requests showed that it had written a complete tool call with a slightly wrong format marker, which the model service then dropped. In the last sample of that experiment, all 47 empty replies contained such a call. After the client learned to recover these calls, and the Analyst received a ready-made reader for OpenFOAM results, 2 of the next 5 unchanged runs completed, and both passed. Both changes were made at the same time, so their effects cannot be separated.

## The repair mode

At first, each retry of a stage started in an empty directory, and the agent often failed to write again a file it had already written. A flag was added so that a retry could instead start from the files of the failed attempt. A comparison of three runs per mode on `cavity-re100` showed one completed run in each mode. Both failed runs of the empty-directory mode had lost files during a fix loop, while no run of the other mode did; one of the latter used the whole two hours on repeated repairs. The owner chose to keep the files. This is a first observation, not a measured rate.

## One run with `gpt-5.4` during M2

One extra run in M2 tried `gpt-5.4` on the pipe. It failed as a run, because the Analyst reached the cost limit before it wrote any result. Its flow solution was then evaluated outside the pipeline with the hand-written post-processing script and lay within the tolerances (pressure drop 0.58 %, profile 0.12 %). This is not counted as a pass, but it shows that a failed run can hide a good solution.

# Results of the pipeline

## Overview

Figure \ref{fig:outcomes} shows how every run of the four series ended, and Table \ref{tab:summary} gives the counts.

![How each run ended. Every cell is one run; its label gives the stage at which the run ended or the result of the comparison with reference data.\label{fig:outcomes}](figures/fig_outcomes.pdf){width=100%}

\Needspace{5cm}

| Series | Set | Runs | Result scored | Passed |
|:-------------------------------|:-------------|:------|:--------------|:-------|
| M1, pipeline, `gpt-oss-120b` | development | 5 | 2 | 2 |
| M2, pipeline, `gpt-oss-120b` | development | 15 | 4 | 3 |
| M3, pipeline, `gpt-5.4` | development | 5 | 2 | 2 |
| M3, pipeline, `gpt-5.4` | generality | 2 | 1 | 0 |
| M4, Claude Code, `claude-opus-5-5` | development | 5 | 5 | 5 |
| M4, Claude Code, `claude-opus-5-5` | generality | 2 | 2 | 2 |

Table: Summary of the four series. "Passed" means compared with reference data by the Scorer. An M4 "run" is one attempt series with up to three computations. These are observations, not success rates. \label{tab:summary}

## The pipeline with an open-weight model (M1 and M2)

**M1** aimed at one case, the cavity at Re 100. The first 22 live runs all failed, one important reason being the empty replies described above. After the two corrections, 2 of the next 5 unchanged runs completed, and both passed.

**M2** extended the pipeline with the Critic, fix loops, a convergence gate and general knowledge notes. It was developed in 33 further live runs. The final series then ran each of the five development tasks three times on one frozen image. Three of the 15 runs passed, all on the cavity at Re 100, with largest errors between 0.0035 and 0.030 for u and between 0.0075 and 0.019 for v. One cavity run at Re 1000 completed but failed the comparison, with errors of 0.072 and 0.069 against 0.05. No pipe or cylinder run produced a result that could be scored. The goal set for M2, at least one pass for the pipe and for each cylinder, was not met.

## The pipeline with a stronger model (M3)

M3 first fixed general weaknesses seen in M2 and then froze the pipeline as release v0.3.0. Each task was run once with `gpt-5.4` (Table \ref{tab:m3}).

| Task | Set | Outcome | Scored? |
|:---------------------|:------|:--------------------------------------------------|:----------|
| `cavity-re100` | dev. | **Passed**: errors 0.0049 and 0.0090 | yes |
| `cavity-re1000` | dev. | **Passed**: errors 0.0159 and 0.0145; solution not fully converged | yes |
| `pipe-re500` | dev. | Ended by the 4 h limit in the Analyst stage, after two Critic send-backs | no |
| `cylinder-re20` | dev. | Failed at Mesh after three attempts | no |
| `cylinder-re100` | dev. | Failed at Mesh after three attempts | no |
| `step-re100` | gen. | Completed, **failed**: 4.346 against 5.11, error 14.9 % against 8 % | yes |
| `flat-plate-re1e5` | gen. | Failed at Mesh after three attempts | no |

Table: M3 results, one run per task. "Scored" means compared with reference data. \label{tab:m3}

Three points need explanation:

- **A pass for a doubtful solution.** After a failed first pass, the agent loosened the steady-state stopping criterion in `cavity-re1000` (the limit on the initial residuals) from $10^{-10}$ to $10^{-4}$, and the solver stopped while the profiles were still changing. A review estimated the remaining change at about 0.017 (u) and 0.020 (v), as large as the errors themselves. The numbers pass, but the u error in particular mostly does not measure the accuracy of the discretisation.
- **Solutions that were never scored.** In `pipe-re500` the solver produced two solutions. The Critic sent both back and time then ran out. The Scorer runs only after the Critic has finished, so their quality is unknown.
- **A low result.** The step result is 14.9 % below the reference. The cause was examined afterwards and is described in the analysis of failures.

## Cost and time

Figure \ref{fig:cost} shows the tracked model cost of the M2 and M3 runs. The 15 M2 runs cost \$1.93 in total, between \$0.02 and \$0.37 each. The seven M3 runs cost \$16.92, between \$1.13 and \$5.72 each, and took between 12 minutes and the full 4 hours. Both figures come from list prices and token counts. For the five M3 development runs the bill agreed with the tracked cost. Over all of M1 and M2 the bill for `gpt-oss-120b` was \$0.43 above the run records, so the M2 figure is approximate.

![Tracked model cost per run in M2 and M3 by outcome (left), and wall-clock time per stage in the M3 runs, solver time included (right). The run records do not split the cost by stage.\label{fig:cost}](figures/fig_cost.pdf){width=100%}

The virtual machine cost about \$0.21 per hour. M4 used about 4.5 hours of it, about \$0.93. The use of Claude Code was outside the Azure budget and was not metered, so **the cost of M4 is not known in full and cannot be set against M3**. The seven M4 sessions took about 5.5 hours in total, waiting time included.

The billed Azure cost of M0 to M3 was \$43.07 in the snapshot of 2 December 2026, which did not yet include the last two runs. Keeping the idle environment costs about \$8.60 per month.

# Analysis of failures

## Where runs end

The M2 and M3 series together contain 22 pipeline runs. Seven produced a scored result, and five of these passed. The other 15 ended earlier (Table \ref{tab:failures}).

| Last stage | M2 | M3 | Typical errors |
|:------------|:----|:----|:-----------------------------------------------------------|
| Planner | 1 | 0 | Fluid volume not computed with the calculator |
| Geometry | 3 | 0 | Surfaces matched by no name or by several names; planned volume ignored the body cut out of the domain |
| Mesh | 0 | 3 | Invalid or tetrahedral extrusion of a 2D mesh; the same faulty Gmsh call in all attempts |
| Case Setup | 6 | 0 | Invalid entries for schemes, boundary types and force functions; one plan naming an unsupported solver |
| Analyst | 1 | 1 | Convergence not discussed in the report; time limit |
| **Total** | **11** | **4** | |

Table: Pipeline runs that ended before a result was scored, by stage. \label{tab:failures}

Thirteen of these 15 runs ended in the stages that prepare the solver's input. In one of the 13 the solver had already finished once, before the Critic sent the work back. **The dominant problem was to produce valid input, not a wrong flow solution.** This statement has a limit: a run that stops early shows nothing about the quality of the solution it would have reached.

## M2, task by task

Table \ref{tab:m2tasks} summarises the 15 runs of the final M2 series. The causes were read from the run records and logs and were not tested by further experiments.

| Task | Runs that passed | What ended the other runs |
|:----------------|:------|:------------------------------------------------------------------|
| `cavity-re100` | 3 of 3 | none |
| `cavity-re1000` | 0 of 3 | one completed with errors of 0.072 and 0.069; one analysis did not mention convergence in three attempts; one case used a boundary type that OpenFOAM does not have |
| `pipe-re500` | 0 of 3 | twice surfaces with no name or several names; once an invalid scheme entry |
| `cylinder-re20` | 0 of 3 | twice a force function object stopped the trial run; once the plan's volume did not come from a calculator |
| `cylinder-re100` | 0 of 3 | a plan naming an unsupported solver; a volume that ignored the cylinder; incomplete force function objects |

Table: The final M2 series by task. \label{tab:m2tasks}

Three patterns stand out. In the force calculations, OpenFOAM reported one missing entry at a time, and each correction used an attempt. In the geometry, the agent described surfaces by boxes that missed a face by a very small distance, and after being told so enlarged them until they caught several faces (seen in a development run). The volume error of `cylinder-re100` was in the plan and not in the geometry: the expected volume was that of the outer box, while the solid with the cylinder removed was correct. The cavity run at Re 1000 that failed the comparison had been reported as a success by the Critic.

## M3, task by task

The M3 runs show the same kinds of problem with a different model. Figure \ref{fig:failedmeshes} shows the failed meshes of the cylinders and of the step next to valid meshes from M4.

- **`cavity-re100` and `cavity-re1000`** passed, after two and one fix loops. In both, the agent relaxed the stopping criterion after a failed convergence check; for Re 1000 this affects what the pass means.
- **`pipe-re500`.** The solver converged by its criterion in the first pass, but the Critic sent the work back, citing a residual of the swirl velocity, which the convergence gate deliberately does not judge, and a linear solve that stopped at its limit of 1000 iterations. In the next pass the linear solver for pressure reached its iteration limit in most iterations, and the solver stage alone took 2 h 48 min. After a second send-back the four-hour limit ended the run in the Analyst stage. Why the pressure solver stalled was not tested.
- **`cylinder-re20`.** The Planner computed the run time in seconds and labelled it as minutes, which set a ceiling of 50,000 cells. The first mesh had a cell of negative volume. The agent then switched off recombination and obtained tetrahedra, which are not one cell thick. The third mesh passed `checkMesh` but had 2.2 million cells and was rejected by the cell limit.
- **`cylinder-re100`.** The first mesh had open cells and a maximum non-orthogonality of 171°. The second script stopped with an error, and the third mesh again consisted of tetrahedra. The check reported "not one cell thick" without naming tetrahedra as the cause, which may have contributed; this was not tested.
- **`flat-plate-re1e5`.** All three mesh scripts contained the same faulty call of a Gmsh function, with a list inside a list. The stored error text was shortened before the decisive lines of the traceback; what the agent saw in the first two attempts was not checked.
- **`step-re100`** completed and failed the comparison (next section).

![Failed meshes of the pipeline and valid meshes of M4. a) and b) First meshes of the two cylinder runs of M3, with damaged cells marked in red. c) Tetrahedra of the second attempt at Re 20 against one layer of hexahedra. d) The mesh of the step run of M3, with prisms marked, against the mesh of M4; $x_r$ is the reattachment length.\label{fig:failedmeshes}](figures/fig_failed_meshes.pdf){width=100%}

## The step run: a wrong result that every check accepted

The step run of M3 is the most serious failure, because nothing in the pipeline noticed it: every gate passed, the solver converged with initial residuals near $10^{-8}$ or below, and the Critic reported success. Its reattachment length was 4.346 step heights against a reference of 5.11. The stored case was later run again on a laptop, without any LLM, and reproduced the result exactly (476 iterations). Two defects were found.

1. **Wrong inlet profile.** The agent wrote the list of parabolic inlet velocities in order from one wall to the other, but the mesh numbers the inlet faces in a different order. The velocities therefore sat on the wrong faces (Figure \ref{fig:failedresults}a). The mean velocity was exactly right, so the flow rate and the Reynolds number looked correct.
2. **A coarse, irregular mesh** with 8,973 cells, of which 1,430 were prisms.

To separate the effects, the case was recomputed with hand-made changes. In all rows of Table \ref{tab:step} the reattachment point is the first change of sign of the streamwise velocity in the cell row next to the wall, which gives 4.97 for the M4 solution instead of the 4.988 obtained from the wall shear.

| Case | $x_r/h$ |
|:----------------------------------------------------------|:--------|
| M3 run as computed | 4.35 |
| inlet corrected | 4.51 |
| inlet corrected, mesh twice as fine | 4.71 |
| inlet corrected, `linear` convection scheme | 4.93 |
| M4 solution | 4.97 |

Table: Recomputations of the step case. These are diagnostic computations with changes made by hand, not results of the pipeline. The finer mesh had 118 skewed faces, and its computation ended at its iteration limit of 1500 with residuals near $10^{-8}$. \label{tab:step}

The inlet correction alone recovers 0.16 of the difference of 0.62 to the M4 value. With the inlet corrected, the `linear` scheme recovers a further 0.42 and a mesh twice as fine a further 0.20, so the **discretisation error is the larger part**. The lesson is that a converged solution with a correct flow rate can still be wrong in two ways that no check of the pipeline looks for. A gate comparing the imposed boundary values with their positions, or a mesh refinement check for the scored quantity, would have been candidates; neither was built or tested.

![Wrong results of the pipeline. a) Inlet velocities of the M3 step run on the inlet faces against the intended parabola. b) Velocity and streamlines of the step in M3 and M4. c) Reattachment length of the recomputations, with the reference and its tolerance. d) The M2 cavity run at Re 1000 against the tabulated values and the M4 result.\label{fig:failedresults}](figures/fig_failed_results.pdf){width=100%}

## Recurring patterns

**Repeating the same mistake.** Agents often received a correct error message and did not act on it. The flat-plate run of M3 kept one faulty call to the Gmsh library in all three mesh scripts. In an M2 development run the model switched 17 times between a right and a wrong file layout and ended with the wrong one. More attempts help only if the agent can use the message.

**One error at a time.** OpenFOAM stops at the first missing entry. In M2 several runs used all three attempts on three different missing entries of a force calculation. M3 therefore included a check that reports all such problems together.

**Wrong estimates that steer the run.** In `cylinder-re20` of M3 the Planner computed the run time in seconds and labelled it as minutes. The plan's 72 minutes, correctly 1.2, set a ceiling of 50,000 cells for the Mesh agent. No check verified the arithmetic. Whether the run would have succeeded with the right number was not tested.

**Meshes for two-dimensional cases.** Both cylinder runs of M3 failed when a surface mesh had to be extruded into exactly one layer of cells. After a first broken mesh, the agents turned off the option that keeps the layer intact, and obtained tetrahedra. The route itself is not the obstacle. The M4 sessions used the same tools and the same note on Gmsh, and made structured surface meshes that extrude or revolve cleanly into one layer of hexahedra.

**Loosened convergence.** In at least three runs, one in M2 development and both M3 cavity runs, the agent answered a failed convergence check by relaxing the stopping criterion, sometimes together with other changes. The gate accepts any stop that the solver itself declares, so it can be satisfied this way. This is a weakness of the gate, and it is not yet fixed.

## Can the Critic be trusted?

In seven runs of M2 and M3 both a final Critic verdict and a Scorer result exist (Table \ref{tab:critic}). The two agreed in four cases. In two cases the Critic reported success for a result that failed the comparison. In one case it reported only partial success for a result that passed.

| Series | Runs with both | Agreed | Critic "success", Scorer fail | Critic "partial", Scorer pass |
|:-------|:---------------|:-------|:--------------------|:--------------------|
| M2 | 4 | 2 | 1 | 1 |
| M3 | 3 | 2 | 1 | 0 |

Table: Critic verdict against the Scorer. The models and builds differ, so the rows are not a comparison. One of the M3 agreements concerns the cavity solution that was not fully converged. \label{tab:critic}

Both results that failed the comparison had been accepted by the Critic. The cases are few, but they show that a plausible explanation from an LLM is not validation. For a task without reference data, the pipeline can offer only such physical checks, and its summary has to say so.

# Claude Code without the pipeline (M4)

## Same and different conditions

**The M4 series** was added after M3 to answer the third question. Claude Code is a general coding agent. It worked on a laptop in a folder that held the task texts, a description of the tools, seven general notes and its own earlier work. The seven notes were exactly those of the pipeline, so they carry experience from the development tasks. The stock OpenFOAM tutorials were allowed, as they are in the pipeline. The web was not. It wrote the geometry, mesh and solver set-up, sent each case to the virtual machine, downloaded the result and analysed it. Each task was one fresh session that received one fixed start message. The rules were:

- at most three computations on the virtual machine per task; checks on the laptop (geometry, mesh and a solver trial of a few steps) were not limited;
- a new computation only for a stated reason such as convergence, resolution or a set-up error, never because a value differed from a remembered one;
- the same CAD and meshing route as in the pipeline (CadQuery and Gmsh, no block mesher) and the same convergence gate;
- one declared result per task, fixed before any comparison with outside values;
- scoring only after all seven tasks were declared.

These conditions are more favourable than those of the pipeline, where each stage has at most three attempts at its gate and sees only the files handed over to it. A complete audit of the 592 tool calls in the session transcripts followed, and an independent review of the seven declared set-ups took place before scoring.

Table \ref{tab:samediff} compares the conditions with those of M3.

| The same as in M3 | Different from M3 |
|:--------------------------------------|:-------------------------------------------------------|
| task texts and reference data, hidden from the solver | model (`claude-opus-5-5`) |
| project image with CadQuery, Gmsh and OpenFOAM v2512 | one agent that chooses its own steps, in one continuous context |
| the seven notes and the stock tutorials | unlimited checks on the laptop |
| the CAD and meshing route | up to three full computations per task, with analysis between them |
| the convergence gate | access to its own work on earlier tasks |
| scoring by the same Scorer | no Critic; a reviewer read the declared set-ups before scoring |

Table: Conditions of M4 compared with M3. \label{tab:samediff}

## How it worked

Each session read the task and the notes, wrote scripts for geometry, mesh and case, tried them on the laptop and only then submitted a full computation. After the result it analysed convergence and resolution and either declared a result or stated a reason for a further computation. Table \ref{tab:repeats} gives these reasons.

| Task | Comp. | Reason for each further computation | Change |
|:-----------------|:----|:----------------------------------------|:-----------------------------------|
| `cavity-re100` | 2 | monitored values still changing | residual criterion $10^{-6}$ to $10^{-8}$ |
| `cavity-re1000` | 2 | mesh resolution | 65,536 to 147,456 cells |
| `pipe-re500` | 1 | none | none |
| `cylinder-re20` | 2 | mesh resolution | 72,704 to 163,584 cells |
| `cylinder-re100` | 2 | mesh resolution | 42,816 to 75,776 cells |
| `step-re100` | 2 | mesh resolution | 50,920 to 203,680 cells |
| `flat-plate-re1e5` | 3 | own boundary check failed; then resolution | domain three times as large; then finer mesh near the plate |

Table: Computations of the M4 sessions and the reasons for repeating them. \label{tab:repeats}

The sessions repeated a computation for three kinds of reason: incomplete convergence (one case), a test of the mesh resolution (five cases) and a set-up error found by the session itself (one case). In that last case, the flat plate, the session had planned a check that the result must not depend on the outer boundaries. The check failed, and the session made the domain three times as large in every direction. This changed the skin friction by 0.17 %.

For the flat plate, the session declared its second computation and not the last one, arguing that the remaining influence of the boundaries was larger than the discretisation error.

## Geometry and meshes

Figure \ref{fig:geometry} shows the bodies built by the sessions, and Figure \ref{fig:meshes} parts of the declared meshes. All meshes are structured and consist of hexahedra, one cell thick or, for the pipe, a thin wedge with a row of prisms along its axis. For the cylinders the outer boundary lies 200 diameters from the body, and the cells are refined towards the body. The meshes of the cavities are uniform, and near the step and the leading edge of the plate the cells are refined.

![Computational domains of the seven tasks as built in M4, with the boundary surfaces. Scales are changed in places for legibility, as noted in each panel.\label{fig:geometry}](figures/fig_geometry.pdf){width=100%}

![Meshes of the declared M4 computations; N is the number of cells.\label{fig:meshes}](figures/fig_meshes.pdf){width=100%}

## Convergence

Figure \ref{fig:convergence} shows the initial residuals of the steady computations and the change of each scalar scored quantity between the coarser and the finer mesh, where two meshes were computed. All these changes are below 0.2 %. For the flat plate the pair is the first and third computation, not the declared second one. For the cavity at Re 1000, whose scored quantities are profiles, the largest change between its two meshes was about 0.001 of the lid speed. A small change between two meshes indicates that resolution is not the main error, but it is not a full mesh-convergence study.

![Residual histories of the steady M4 computations (a to f) and relative change of the scored quantities between the coarser and the finer mesh (g).\label{fig:convergence}](figures/fig_convergence.pdf){width=100%}

## Results

In M4 the declared results of all seven tasks passed (Table \ref{tab:m4}). All 14 computations finished and passed the convergence gate, which is a weak test (see the analysis of failures). The sessions added stricter checks of their own. A reviewer read the declared set-ups but did not repeat these checks. No computation failed, and no result file was changed after its computation.

| Task | Set | Comp. | Cells | Declared result and error | Tolerance |
|:---------------------|:-----|:------|:---------|:---------------------------------------|:-----------|
| `cavity-re100` | dev. | 2 | 40,000 | errors 0.0049 (u) and 0.0093 (v) | 0.05 |
| `cavity-re1000` | dev. | 2 | 147,456 | errors 0.0067 (u) and 0.0177 (v) | 0.05 |
| `pipe-re500` | dev. | 1 | 60,000 | profile 0.0015; 1.607 Pa, 0.42 % | 0.03; 5 % |
| `cylinder-re20` | dev. | 2 | 163,584 | drag 2.004, 1.1 %; length 0.905 D, 2.7 % | 4 %; 10 % |
| `cylinder-re100` | dev. | 2 | 75,776 | Strouhal 0.1636, in range; mean drag 1.322, 1.3 % | range; 5 % |
| `step-re100` | gen. | 2 | 203,680 | $x_r/h$ = 4.988, 2.4 % | 8 % |
| `flat-plate-re1e5` | gen. | 3 | 175,175 | $C_f$ = 0.00301, 1.3 % | 5 % |

Table: M4 results of the declared computations, compared with reference data. "Comp." = computations used. \label{tab:m4}

The first computation of every task was already within the tolerances, as scoring all 14 computations afterwards showed. The repeats improved the evidence for a result but decided no pass.

Figure \ref{fig:errors} puts all scored quantities on one scale. Most passing results lie well below the limit. They are of the same order as the hand-written solutions, which were written with knowledge of the references; for the cylinders the M4 errors are two to three times larger. The M3 cavity result at Re 1000 is the solution that was not fully converged. The two results beyond the limit are the M2 cavity run at Re 1000 and the M3 step run.

![Error of each scored quantity divided by its tolerance. Values left of the vertical line pass. Strouhal numbers are checked against a range and are not shown.\label{fig:errors}](figures/fig_errors.pdf){width=100%}

## Profiles

The profiles in Figures \ref{fig:cavity} and \ref{fig:profiles} compare the solutions with tabulated values and theory.

![Cavity at Re 100 and Re 1000: u along the vertical and v along the horizontal centreline. Tabulated values of Ghia et al. (1982), the M3 pipeline runs and the declared M4 results. The curves nearly coincide at this scale; the differences are given in Tables \ref{tab:m3} and \ref{tab:m4}.\label{fig:cavity}](figures/fig_cavity.pdf){width=100%}

![M4 velocity profiles against theory. Left: pipe at Re 500, 45 diameters from the inlet, with the parabola of fully developed flow. Right: laminar flat plate at three positions, in the similarity coordinate $\eta$, with the Blasius solution.\label{fig:profiles}](figures/fig_profiles.pdf){width=100%}

## Flow fields

Figures \ref{fig:fields1} to \ref{fig:cylstep} show the computed fields. They support the numbers in Table \ref{tab:m4} and show the expected structures: the primary and corner vortices of the cavity, the development of the pipe flow towards the parabolic profile, the steady wake at Re 20 and the vortex street at Re 100, the recirculation behind the step and the boundary layer of the plate. The pictures are not themselves a test of correctness.

![Flow fields of the lid-driven cavity and of the pipe (M4).\label{fig:fields1}](figures/fig_fields_1.pdf){width=100%}

![Flow fields of the cylinder, of the backward-facing step and of the flat plate (M4). The thick line in panel a, which marks the dividing streamline, is drawn only in part by the streamline tracing.\label{fig:fields2}](figures/fig_fields_2.pdf){width=100%}

![Drag and lift coefficients of the cylinder at Re 100 and wall shear stress on the wall behind the step (M4).\label{fig:cylstep}](figures/fig_cylinder_step.pdf){width=100%}

## The agents' own uncertainty estimates

Each M4 session stated how far it trusted its result before anything was scored. In all seven tasks the distance to the reference was larger than the session's own estimate (Table \ref{tab:trust}).

| Task | Session's own estimate | Distance to the reference |
|:----------------------|:-------------------------------|:-------------------------------|
| `cavity-re100` | about 0.001 of the lid speed | 0.0049 (u), 0.0093 (v) |
| `cavity-re1000` | about 0.001 near the walls | 0.0067 (u), 0.0177 (v) |
| `pipe-re500` | pressure drop 0.2 to 0.3 % | 0.42 % |
| `cylinder-re20` | about 0.5 % | 1.1 % (drag), 2.7 % (length) |
| `cylinder-re100` | about 0.5 % | 1.3 % (mean drag) |
| `step-re100` | about 0.05 % | 2.4 % |
| `flat-plate-re1e5` | about 0.1 % | 1.3 % |

Table: Uncertainty stated by the M4 sessions and distance to the reference. \label{tab:trust}

This does not show that the sessions were overconfident, because the two columns measure different things. The sessions estimated the numerical error of their own solution. The distance also contains the spread or the idealisation of the reference. Several results lie much closer to individual published values than to the reference chosen here. For the cavity, the error of the tabulated values alone could explain most of the distance at Re 100. The computed drag at Re 20 is 0.2 % from Fornberg's value of 2.0001 [@fornberg1980]. The step result lies inside the range of the published values. That the references cause most of the gap is therefore plausible, but it was not tested.

# Discussion

## Answers to the four questions

**1. Can the pipeline take a task to a correct result?** Sometimes, for the simplest case. Both model set-ups solved the lid-driven cavity at Re 100, and one run at Re 1000 also passed, with the reservation stated above. For the pipe, both cylinders and both generality tasks the pipeline delivered no result that passed. For the pipe, one flow solution within the tolerances existed in an extra run but was never delivered, and the two M3 solutions were never scored. The step run completed and failed. The generality result, 0 of 2, gives no support to the claim that the pipeline works on new flow types.

**2. Where does it fail?** Mostly in preparing the solver's input: names of surfaces, meshes of one-cell thickness, and complete and valid dictionaries. Repetition of the same error and wrong run-time estimates made this worse.

For the step, the examination described above shows that a wrong inlet profile and a coarse, irregular mesh passed every check.

**3. Can the toolchain and an LLM reach the references?** Yes, on these seven tasks. The hand-written solutions show it for the toolchain, and M4 shows it for an LLM agent working with the same tools. M4 differs from M3 in the model, in the freedom to choose its own steps, in one continuous context instead of a hand-over between agents, in unlimited checks on the laptop, in up to three computations, and in access to its own earlier solutions. **It is therefore unknown which of these differences matters.** In particular, M4 does not show that the pipeline design is the cause of the M3 failures, or that one model is better than another.

**4. What does it cost?** A pipeline run cost between a few cents and about six dollars in model fees, plus well under one dollar for the virtual machine. Whether the more expensive model is worth its price cannot be judged from these runs.

## What this means for the hypothesis

The hypothesis asks whether LLM agents *can* do the whole job autonomously. In M4 a general coding agent took seven tasks from text to analysed result without a person editing its work or answering a technical question. It worked with notes and tools prepared by the project, with free local trials and up to three computations per task. This supports the hypothesis for these tasks and under these conditions. The support is limited in three ways:

- the tasks are classic, laminar, and two-dimensional or axisymmetric;
- there is one attempt series per task;
- the model may know these cases from its training (see also limitations 3 to 6).

For the system that this project set out to build, the answer is different. The pipeline completed single cases, but not reliably, and it solved no task outside its development set. As evidence for the hypothesis, the pipeline series are a partial and mostly negative result.

## What seems worth keeping

Some elements proved useful whatever the final result:

- **Separate "ran" from "right".** Without the Scorer, at least two wrong results would have been reported as successes.
- **Calibrate the tests first.** The hand-written solutions showed that every tolerance can be met, so a failed run points to the agents or the pipeline and not to an impossible task.
- **Look at the raw replies.** The empty replies in M1 looked like a weak model and were a format problem between the model and its service.
- **Let the agent test before it commits.** In M4 the sessions checked geometry, mesh and a few solver steps locally and only then used one of their three computations. No computation was lost to an input error. Whether this habit explains the difference from M3 was not tested.

# Limitations

1. **Very few runs.** M3 and M4 have one run or one attempt series per task. These are observations, and the random variation of an LLM was hardly sampled. No success rate, confidence interval or ranking can be derived from them.
2. **No comparison of models or systems.** The series differ in model, software version, freedom of action and limits at the same time. The pipeline had also been tuned on the development tasks in about 60 earlier live runs.
3. **Training knowledge.** The tasks are published textbook cases. The models may know the expected values. Three M4 sessions wrote down remembered literature values after declaring their results, and one M3 plan called its task a "benchmark" although the text did not. The pipe and the plate are the weakest evidence, because their references are textbook formulas.
4. **The generality set is small and not independent.** It has two tasks. Their texts were drafted with Claude's help, which weakens them most for M4, where a Claude model solved them. The M4 sessions could also read their own earlier work on the development tasks.
5. **Blindness in M4 rests on rules and an audit.** Technical barriers were only partial. The audit of all 592 tool calls found no read of a forbidden source. The stored reasoning is only partly visible. One remark remains unexplained: before its declaration, the `cylinder-re20` session noted that its result "matches the reference values" without saying which. The next step it took had been planned before the first computation.
6. **A deviation from the M4 protocol.** The sessions were meant to ask for approval of their commands. The owner switched them to an automatic mode during the first session.
7. **Wide tolerances and imperfect references.** A pass is not a proof of accuracy. The step reference is weak to moderate.
8. **Incomplete diagnosis.** Most causes of failure were read from logs and not confirmed by experiments. The exception is the low step result of M3, which was examined by recomputation.
9. **An unfixed weakness of the convergence gate.** One of the two M3 passes rests on a solution that was not fully converged.
10. **Only the requested numbers are judged.** The Scorer does not test mesh or domain independence. The checks and uncertainty estimates of the M4 sessions are their own statements.
11. **Narrow physics and complete texts.** The tasks give all parameters, so problem formulation was not tested. Nothing here says anything about turbulence, heat transfer, compressible or three-dimensional flow.
12. **LLMs on both sides.** The software, its reviews, the analysis and this report were produced largely with Claude Code under the direction and approval of the project's owner. Deterministic checks, stored raw data and reference comparisons reduce the risk of shared blind spots, but they do not remove it.

# Conclusions and outlook

**Full automation is possible.** For seven simple laminar tasks an LLM agent went from a text description to an analysed result without a person editing its work. The same tools and notes with which the pipeline on `gpt-5.4` passed 2 of 7 tasks were enough for Claude Code to pass 7 of 7. The tools were therefore not the limit; the limit was the capability of the model and the way its work was organised.

This conclusion has limits. These two factors were not separated, and the capability of the models was not measured independently. M4 had more favourable conditions: unlimited local trials, up to three computations per task and access to its own earlier work. The pipeline was never run on `claude-opus-5-5`. Each M3 and M4 task was run once.

The pipeline itself passed 3 of 15 runs with an open-weight model in its main series (after 2 of 5 for an earlier version) and 2 of 7 with a commercial one, all on the lid-driven cavity. Neither of the two generality tasks passed. Most pipeline runs stopped before there was a flow solution to judge, because a surface was not named, a mesh was not valid or a dictionary entry was missing. The checks usually stopped invalid input, but the agent often could not repair it, and the Critic's judgement did not replace the comparison with reference data.

The most useful next steps follow from what remains unknown:

1. **Separate the model from the pipeline.** Run the same model with and without the pipeline, with the same limits and several repeats per task. This is the experiment that the present data call for.
2. **Use new tasks.** Tasks written independently of any LLM, with unusual parameters or geometry and references that are not in textbooks, would reduce the problem of training knowledge.
3. **Repair the known weaknesses.** These are the one-cell-thick mesh, the unchecked run-time estimate, the convergence gate, and solutions that are never scored after a Critic send-back.
4. **Give the pipeline's agents more room for cheap trials** before an attempt counts, and measure whether it helps.
5. **Extend the physics** only after the simple cases are reliable.

# References {-}

::: {#refs}
:::

\appendix

# Reproducibility and sources

The code, prompts, tasks, decision records and the research journal are public at <https://github.com/mkrajew/cfd-agent> under the MIT licence. Raw run data (transcripts, cases, logs) are kept in the project's cloud storage and not in the repository. The derived data behind Figures \ref{fig:outcomes}, \ref{fig:cost}, \ref{fig:errors}, \ref{fig:cavity} and \ref{fig:profiles} are in `docs/report/data/`; these figures and Figure \ref{fig:pipeline} are generated by `docs/report/figures/make_figures.py`. The other eight figures were drawn from local result folders by scripts that are not stored in the repository.

The frozen pipeline release is v0.3.0 (commit `0c6b2e8`), with the image `ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8`. M3 was served by the model version `gpt-5.4-2026-03-05`. M4 used the same image for its computations and Claude Code 2.1.337. High reasoning effort was chosen for M4, but the transcripts do not record the setting.

| Results | Source in the repository |
|:-----------------------------------|:---------------------------------------------------------------------|
| M1 live runs, empty replies | `docs/journal/2026-11-12-m1-task-23-first-completed-runs.md`, `2026-11-10-m1-blank-reply-probe.md` |
| M2 development runs | `2026-11-22-m2-task-17-repair-mode-series.md`, `2026-11-25-m2-task-17-step2-live-development-series.md` |
| M2 final series, extra run, cost | `2026-11-25-m2-task-19-acceptance-series.md`, `2026-11-25-m2-stronger-model-comparison-run.md`, `2026-11-26-m2-close-out.md` |
| Calibration | `2026-11-30-m3-task-7-freeze.md`, `2026-12-01-m3-task-9-generality-set.md` |
| M3 runs, Critic, cost | `2026-11-30-m3-task-8-development-campaign.md`, `2026-12-02-m3-task-10-generality-results.md`, `2026-12-02-m3-complete.md` |
| M4 sessions and audit | `2026-12-09-m4-blind-work.md` |
| M4 scoring, uncertainty, cost | `2026-12-12-m4-scoring.md`, `2026-12-12-m4-complete.md` |
| Design and decisions | `docs/design/2026-10-28-cfd-agent-design.md`, `docs/adr/` (ADR-0001 to ADR-0011) |
| Known open problems | `docs/design/m4-carryover-from-m3.md` |
| Step diagnosis and this extended text | the journal entry on the extension of the report, dated 14 December 2026; the evidence files of the recomputations are not in the repository |
| Limits, convergence gate, sandbox, infrastructure | `src/cfdagent/`, `infra/`, `docs/adr/` |

Table: Sources of the numbers in this report. Journal files are in `docs/journal/`. \label{tab:sources}
