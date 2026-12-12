---
title: "Can LLM agents perform a complete CFD simulation from a natural-language task?"
subtitle: "Final report of the cfd-agent project"
author: "mkrajew"
date: "December 2026"
abstract: |
  This report describes a proof of concept that tests one hypothesis: agents based on large language models (LLMs) can autonomously perform a complete computational fluid dynamics (CFD) simulation from a natural-language task description, from geometry to analysis. A pipeline was built in which a deterministic orchestrator drives seven LLM agents through CadQuery, Gmsh and OpenFOAM, with a deterministic check after every stage. A separate program, the Scorer, compares the final quantities with reference data that the agents cannot read. In the main series with an open-weight model (`gpt-oss-120b`), 3 of 15 runs passed this comparison, all of them on one task. With a commercial model (`gpt-5.4`), 2 of 7 runs passed, one run per task, and neither of the two tasks reserved for testing generality did. Of these 22 runs, 15 ended before a result could be scored, most often while geometry, mesh or solver input files were being produced. In a further experiment a general coding agent (Claude Code with `claude-opus-5-5`) solved the same seven tasks without the pipeline and without access to the project's reference data, with unlimited trials on a laptop and up to three full computations per task. Its declared results passed the comparison in 7 of 7 tasks, with one attempt series per task. The hypothesis is therefore supported only in a limited sense: an LLM agent completed these seven laminar, two-dimensional or axisymmetric tasks, but the pipeline built in this project did not do so reliably. The numbers of runs are too small for success rates, the experiments do not compare models, and training knowledge of these classic cases cannot be excluded.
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

## Related work

Several recent systems let LLMs operate OpenFOAM. MetaOpenFOAM [@chen2024] splits the work between agents with fixed roles and retrieves OpenFOAM tutorials. OpenFOAMGPT [@pandey2025] combines retrieval with an iterative correction loop. Foam-Agent [@yue2025] generates case files in the order of their dependencies. ChatCFD [@fan2025] adds structured knowledge and error location; on its own set of 315 cases its authors report 82.1 % execution success and 68.12 % "physical fidelity", which shows how far the two measures can lie apart. CFDLLMBench [@somasekharan2025] offers a benchmark suite for the CFD skills of LLMs.

This project is much smaller than these studies and does not compete with them in breadth. Its emphasis is different: every case starts from CAD, every stage has a deterministic check, and the agents' results are compared with reference data only after the run, by a program that the agents cannot influence.

## Scope

The validated scope is incompressible, single-phase, laminar flow in two-dimensional and axisymmetric geometries. Turbulence, compressibility, heat transfer and three-dimensional flows were not tested. The design allows any task to be attempted, but a result without reference data is assessed by physical checks only and is labelled that way.

# Method

## The pipeline

Figure \ref{fig:pipeline} shows the pipeline. Three terms are used throughout. A **gate** is an automatic check that a stage must pass. The **Critic** is an LLM agent that reviews the finished run. The **Scorer** is an ordinary program that compares the result with reference data. The user writes a task in English. A deterministic orchestrator, a plain Python state machine, calls one LLM agent per stage. Every agent works in its own directory with a small set of allowed tools. The stages and their checks are listed in Table \ref{tab:stages}.

![The pipeline. Each agent stage ends with a deterministic gate. A failed gate returns the errors to the same agent; the Solver Runner and the Critic can send the work back to an earlier stage. The Scorer runs once, after the Critic, and cannot trigger a retry.\label{fig:pipeline}](figures/fig_pipeline.pdf){width=100%}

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

Each stage has at most three attempts per pass. If the solver gate fails, or the Critic objects, the orchestrator starts a new pass from an earlier stage, at most ten times per run. A run also ends when it reaches its limit of cost or wall-clock time. All requests, replies, scripts and logs are stored, together with a machine-readable run record.

Four design decisions matter for interpreting the results:

- **All geometry goes through CAD.** CadQuery creates every body and Gmsh [@geuzaine2009] meshes it; OpenFOAM's own block mesher is not used. This keeps the path general, and it makes meshing harder for simple shapes.
- **Generated code runs in a sandbox.** Scripts written by a model run as a normal user in containers without network access or credentials, and only through an allowed list of tools.
- **Prompts and notes are general.** They may contain general CFD and OpenFOAM knowledge, but nothing specific to a test case. Every change was reviewed against this rule.
- **The agents can search the stock OpenFOAM tutorials.** Some of these are close relatives of the test cases.

The solver is OpenFOAM [@weller1998] in the ESI version v2512, restricted to three incompressible solvers: `icoFoam` (transient, laminar), `simpleFoam` (steady) and `pimpleFoam` (transient). Plane flows are computed on a mesh one cell thick whose front and back faces are excluded from the solution (`empty` patches). Axisymmetric flows are computed on a thin wedge, also one cell thick. `checkMesh` is OpenFOAM's mesh quality check. The whole toolchain is one Docker image with pinned versions. It ran on one Azure virtual machine with 4 virtual CPUs and 16 GB of memory.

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

## Experiments

The results come from four series. Their set-ups differ in more than the model, as Table \ref{tab:series} shows, so **the series must not be read as a comparison of models**.

| Series | Who does the CFD | Model | Tasks × runs | Limits per run |
|:------------|:------------------|:--------------------|:----------|:-----------------------|
| M1, November | Pipeline without Critic and fix loops | `gpt-oss-120b` | 1 × 5 | 2 h; \$1 |
| M2, November | Full pipeline | `gpt-oss-120b` | 5 × 3 | 2 h; \$1 |
| M3, 30 Nov. and 2 Dec. | Full pipeline, improved and frozen (v0.3.0) | `gpt-5.4` | 7 × 1 | 4 h; \$10 |
| M4, 9 Dec. | Claude Code, no pipeline | `claude-opus-5-5` | 7 × 1 | 3 computations per task, 1 h of solver time each |

Table: The four experimental series. \label{tab:series}

`gpt-oss-120b` is an open-weight model and was chosen because of budget. `gpt-5.4` and `claude-opus-5-5` are commercial models. Within each series the code and the prompts did not change between runs.

**The M4 series** was added after M3 to answer the third question. Claude Code is a general coding agent. It worked on a laptop in a folder that held the task texts, a description of the tools, seven general notes and its own earlier work. The seven notes were exactly those of the pipeline, so they carry experience from the development tasks. The stock OpenFOAM tutorials were allowed, as they are in the pipeline. The web was not. It wrote the geometry, mesh and solver set-up, sent each case to the virtual machine, downloaded the result and analysed it. Each task was one fresh session that received one fixed start message. The rules were:

- at most three computations on the virtual machine per task; checks on the laptop (geometry, mesh and a solver trial of a few steps) were not limited;
- a new computation only for a stated reason such as convergence, resolution or a set-up error, never because a value differed from a remembered one;
- the same CAD and meshing route as in the pipeline (CadQuery and Gmsh, no block mesher) and the same convergence gate;
- one declared result per task, fixed before any comparison with outside values;
- scoring only after all seven tasks were declared.

These conditions are more favourable than those of the pipeline, where each stage has at most three attempts at its gate and sees only the files handed over to it. A complete audit of the 592 tool calls in the session transcripts followed, and an independent review of the seven declared set-ups took place before scoring.

# Results

## Overview

Figure \ref{fig:outcomes} shows how every run of the four series ended, and Table \ref{tab:summary} gives the counts.

![How each run ended. Every cell is one run; its label gives the stage at which the run ended or the result of the comparison with reference data.\label{fig:outcomes}](figures/fig_outcomes.pdf){width=100%}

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

**M1** aimed at one case, the cavity at Re 100. The first 22 live runs all failed. The most instructive cause was not CFD at all. The model often seemed to return empty replies. A separate experiment that replayed recorded requests showed that it had written a complete tool call with a slightly wrong format marker, which the model service then dropped. In the last sample of that experiment, all 47 empty replies contained such a call. After the client learned to recover these calls, and the Analyst received a ready-made reader for OpenFOAM results, 2 of the next 5 unchanged runs completed, and both passed. Both changes were made at the same time, so their effects cannot be separated.

**M2** extended the pipeline with the Critic, fix loops, a convergence gate and general knowledge notes. It was developed in 33 further live runs. The final series then ran each of the five development tasks three times on one frozen image. Three of the 15 runs passed, all on the cavity at Re 100, with largest errors between 0.0035 and 0.030 for u and between 0.0075 and 0.019 for v. One cavity run at Re 1000 completed but failed the comparison, with errors of 0.072 and 0.069 against 0.05. No pipe or cylinder run produced a result that could be scored. The goal set for M2, at least one pass for the pipe and for each cylinder, was not met.

One extra run in M2 tried `gpt-5.4` on the pipe. It failed as a run, because the Analyst reached the cost limit before it wrote any result. Its flow solution was then evaluated outside the pipeline with the hand-written post-processing script and lay within the tolerances (pressure drop 0.58 %, profile 0.12 %). This is not counted as a pass, but it shows that a failed run can hide a good solution.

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
- **An unexplained miss.** The step result is 14.9 % below the reference. The cause was not examined.

## A general coding agent without the pipeline (M4)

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

The sessions repeated a computation for three kinds of reason: incomplete convergence (one case), a test of the mesh resolution (five cases) and a set-up error found by the session itself (one case). In that last case, the flat plate, the session had planned a check that the result must not depend on the outer boundaries. The check failed, and the session made the domain three times as large in every direction. This changed the skin friction by 0.17 %.

The first computation of every task was already within the tolerances, as scoring all 14 computations afterwards showed. The repeats improved the evidence for a result but decided no pass.

Figures \ref{fig:cavity} to \ref{fig:profiles} show selected solutions. They support the numbers in the table and show the expected flow structures.

![Cavity at Re 100 and Re 1000: u along the vertical and v along the horizontal centreline. Tabulated values of Ghia et al. (1982), the M3 pipeline runs and the declared M4 results. The curves nearly coincide at this scale; the differences are given in Tables \ref{tab:m3} and \ref{tab:m4}.\label{fig:cavity}](figures/fig_cavity.pdf){width=82%}

![Cylinder at Re 100, M4: vorticity $\omega D/U$ in the wake at the end of the computation (lines are contours), and drag and lift coefficients against time. One time unit D/U is 0.1 s. The mesh becomes coarse downstream, which smears the far wake.\label{fig:cylinder}](figures/fig_cylinder.pdf){width=100%}

![Backward-facing step at Re 100, M4: streamlines, with the recirculation zone behind the step shaded (dashed lines are closed streamlines), and wall shear on the bottom wall, negative where the flow runs backwards, with the computed reattachment point (4.988 h) and the reference (5.11 h).\label{fig:step}](figures/fig_step.pdf){width=100%}

![M4 velocity profiles against theory. Left: pipe at Re 500, 45 diameters from the inlet, with the parabola of fully developed flow. Right: laminar flat plate at three positions, in the similarity coordinate $\eta$, with the Blasius solution.\label{fig:profiles}](figures/fig_profiles.pdf){width=100%}

## Errors relative to the tolerances

Figure \ref{fig:errors} puts all scored quantities on one scale. Most passing results lie well below the limit. They are of the same order as the hand-written solutions, which were written with knowledge of the references; for the cylinders the M4 errors are two to three times larger. The M3 cavity result at Re 1000 is the solution that was not fully converged. The two results beyond the limit are the M2 cavity run at Re 1000 and the M3 step run.

![Error of each scored quantity divided by its tolerance. Values left of the vertical line pass. Strouhal numbers are checked against a range and are not shown.\label{fig:errors}](figures/fig_errors.pdf){width=100%}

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
8. **Incomplete diagnosis.** Most causes of failure were read from logs and not confirmed by experiments. The low step result of M3 was not examined.
9. **An unfixed weakness of the convergence gate.** One of the two M3 passes rests on a solution that was not fully converged.
10. **Only the requested numbers are judged.** The Scorer does not test mesh or domain independence. The checks and uncertainty estimates of the M4 sessions are their own statements.
11. **Narrow physics and complete texts.** The tasks give all parameters, so problem formulation was not tested. Nothing here says anything about turbulence, heat transfer, compressible or three-dimensional flow.
12. **LLMs on both sides.** The software, its reviews, the analysis and this report were produced largely with Claude Code under the direction and approval of the project's owner. Deterministic checks, stored raw data and reference comparisons reduce the risk of shared blind spots, but they do not remove it.

# Conclusions and outlook

LLM agents can carry out a complete CFD simulation from a text description for simple laminar cases: in one blind experiment a general coding agent obtained results within the tolerances for seven of seven tasks. The pipeline developed in this project passed fewer tasks. The two arms differ in model, working method, trial budget and access to earlier work, so this difference cannot be assigned to the design of the pipeline. In its main series it passed 3 of 15 runs with an open-weight model (after 2 of 5 for an earlier version) and 2 of 7 with a commercial one, all on the lid-driven cavity. Neither of the two generality tasks passed. Most pipeline runs stopped before there was a flow solution to judge, because a surface was not named, a mesh was not valid or a dictionary entry was missing.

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

The code, prompts, tasks, decision records and the research journal are public at <https://github.com/mkrajew/cfd-agent> under the MIT licence. Raw run data (transcripts, cases, logs) are kept in the project's cloud storage and not in the repository. The derived data behind the figures are in `docs/report/data/`, and the figures are generated from them by `docs/report/figures/make_figures.py`.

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

Table: Sources of the numbers in this report. Journal files are in `docs/journal/`. \label{tab:sources}
