# ADR-0011: M4 is a blind Claude Code arm; the report moves to M5

- **Status:** Accepted, 2026-12-03, at gate G1 of `docs/superpowers/plans/2026-12-02-m4-claude-code-blind-arm.md`. Asked in chat (in Polish) whether they approve the M4 plan and decisions D1-D5 as recommended, the owner answered "Tak, zatwierdzam" ("Yes, I approve"). The approval covers this ADR, the plan, D1-D5 as recommended (envelope at most $5; `claude-opus-5-5` at reasoning effort `high`; the seven general notes of `v0.3.0`; one fresh session per task in the plan's order) and the plan's four readings of point 3 listed under G1. Proposed 2026-12-02; points 1 to 3 of the decision are the owner's decisions of 2026-12-02, given in Polish in chat; the repository records the English translation.
- **Deciders:** the owner

## Context

M1 to M3 tested one arm: the project's pipeline, a deterministic orchestrator that drives LLM agents (open-weight `gpt-oss-120b` in M1 and M2, the commercial `gpt-5.4` in M3) through gated stages. M3 closed on 2026-12-02 as a partial result (ADR-0010): on the frozen build `v0.3.0`, one run per task, 2 of 7 runs passed the Scorer (both cavities). Pipe, both cylinders and the two generality tasks (`step-re100`, `flat-plate-re1e5`) failed, four of them before any result was scored.

Hand-written calibration solutions of all seven tasks pass the Scorer through the same toolchain (`tests/fixtures/handwritten/*` and the `handwritten` directories of the generality set). The toolchain can therefore reach the references; what M3 does not show is whether an LLM can, when it is not constrained by the pipeline's stages, prompts and limits. The calibration solutions were written with knowledge of the references and the acceptance criteria, so they are calibration, not evidence that the tasks can be solved blind.

Design 12 planned M4 as the report.

## Decision

1. **New milestone M4: a Claude Code arm.** For the seven tasks of M3 (the development benchmarks `cavity-re100`, `cavity-re1000`, `pipe-re500`, `cylinder-re20`, `cylinder-re100` and the generality tasks `step-re100`, `flat-plate-re1e5`), Claude Code itself acts as the CFD engineer: it writes the geometry, the mesh and the solver set-up on the laptop, sends the case to the project VM to be computed, downloads the results and analyses them on the laptop. It uses the same toolchain as the pipeline (the image of `v0.3.0`) and the same fixture format as the hand-written calibrations, so that the same deterministic Scorer judges the results. The report becomes **M5**, with the process of design 11 unchanged.
2. **Blind.** The work is done by a fresh Claude Code session that has never seen reference data, acceptance criteria, calibration solutions, journals or earlier results; it works from the task texts only, in a folder outside the repository. The deterministic Scorer compares its results with the references only after the session has finished. The blind session never sees a Scorer result.
3. **Fixes on physical grounds only, at most three computations per task.** The blind session may change its case and compute again only for a physical reason it states (residuals, mass or momentum balance, mesh quality, physical plausibility, the deterministic convergence gate that runs with every computation), never by comparison with published values. Every computation that started on the VM counts, failed ones included. A submission that failed before it started, for example in the upload, does not count; the plan lists this reading of the owner's rule, with its other readings of this point, for confirmation at G1. Every attempt and its reason is recorded. The session declares one attempt per task as its result. Nothing is changed after the Scorer has run.
4. **Protocol, interface and route** are those of the M4 plan: a blind folder outside the repository that holds only the task texts, a README of the interface, the general knowledge notes, the attempt log, the backstop settings, the helper and its configuration, and the session's own work; a pre-flight check of that folder before and after each session; the owner sends only the start text and one fixed reply; compute on the VM in the image `ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8` without the Scorer, through a script installed on the VM by the coordinating session; a transcript audit before scoring; scoring of the declared attempt's `quantities.json` by the coordinating session, with the deny rule on `benchmarks/generality/**` lifted and restored by the owner.

## Consequences and limits

- **n = 1 per task.** Seven tasks, one blind attempt series each. A pass means the declared result of that series was within the thresholds; a failure shows one way the work can fail. These are observations, not rates, as in ADR-0010.
- **Not comparable 1:1 with the pipeline.** The model differs (an Opus-class Claude model against `gpt-5.4` and `gpt-oss-120b`). The loop differs: an interactive tool loop like a human engineer's, with free choice of tools on the laptop, against the pipeline's fixed stages, gates and prompts. The limits differ: at most three computations per task and a one-hour solver limit per computation, against a per-run cost cap and wall clock; the Claude Code usage is not metered like the pipeline's model cost. The report presents the arm beside the pipeline arms, never as a comparison of models or of systems.
- **No orchestrator.** The arm tests whether an LLM can do the CFD engineering of these tasks; it does not test the project's orchestrator, and its result is no evidence for or against the pipeline design.
- **Training knowledge.** Blind evaluation withholds the project's files only. The development tasks are classic published cases (cavity, Poiseuille pipe, cylinder), and the model may know their reference values from training. Nothing prevents it from using that knowledge in a check of plausibility; the protocol forbids looking values up (no web access) and forbids redoing a computation because a value differs from a remembered one, but it cannot remove what the model knows. The transcript audit records any place where the session names a literature value.
- **The generality texts were drafted with Claude's help** (owner's texts after a Claude draft, `docs/design/m4-carryover-from-m3.md`, open item 7). They are not independent of Claude, so in this arm they are weaker evidence of generality than for the `gpt-5.4` pipeline, and the report says so.
- **Blindness rests on rules and an audit, not on a technical barrier.** The blind folder holds nothing else. Its settings file denies Claude Code's built-in file tools on the repository, web access, other sessions and some shell command prefixes, but shell commands (a file read, a Python `subprocess` call), Docker and the owner's Azure sign-in can still reach the repository, the VM checkout and the M1-M3 results. Every command the session ran is in its transcript, and the coordinating session audits the transcript before scoring. An audit finding is reported with the result; it does not change the result.
- **The owner does not steer.** The owner sends only the start text and, to any question, one fixed reply, and approves only commands that stay inside the blind folder; the audit lists every message and approval.
- **Pipe and flat plate are weaker evidence of blindness.** Their references are closed-form or similarity solutions of the equations being solved, which a competent engineer knows. The protocol lets the session write such a comparison but not act on it, and the audit checks the order; it cannot remove the knowledge.
- **The notes and earlier work carry experience.** Some knowledge notes contain experience from debugging the development tasks (phrased as general rules), and each blind session may read the work of the tasks done before it, so the generality sessions could read the development work. The report says so.
- **Hand-written calibrations are not evidence for this arm.** They stay calibration, and the blind session never sees them.
- **Cost.** VM time only (about $0.21 per hour while running) and cents of storage, in an M4 envelope proposed in the plan (at most $5, from the unused part of the M3 envelope). Claude Code usage is outside the Azure budget.
- **The frozen pipeline is untouched.** `src/` stays at `v0.3.0`. M4 changes only the scripts and storage used by this arm:
  - compute-only, mesh-only, trial and score-only modes of `scripts/run_calibration.py`, with the compute steps split into a new `scripts/calibration_steps.py` that holds no scoring code;
  - in `scripts/m4/`: the laptop helper, the VM script and its installer, the blob helper, the pre-flight check, and the blind README, attempt-log template and settings template;
  - in `infra/`: one blob container with its role assignments;
  - the milestone names in `scripts/github-setup.sh`.

## Alternatives considered

- **Keep M4 as the report.** Not chosen by the owner: the report gains a third arm that separates the toolchain and the model from the pipeline.
- **Let the coordinating session do the work.** Rejected: it has read references, calibration solutions and M3 results; its work would not be blind.
- **Unlimited recomputation.** Rejected: with no cap, a session can try variants until something looks right; three computations is what a careful engineer might spend on a first attempt, a correction and a refinement.
- **Score every attempt as it finishes.** Rejected: the session would learn from the Scorer, which breaks blind evaluation.
- **Recompute the final case at scoring time.** Rejected: it doubles VM time and scores output that the blind session never analysed; the Scorer reads the `quantities.json` of the declared attempt.

## Changes to the design document (applied with this ADR)

- Section 12, table: new row **M4 Claude Code blind arm** (ADR-0011); the row "M4 Report" becomes "M5 Report".
- Section 12, a line under the table: "Amended by ADR-0011 (owner decisions 1-3 of 2026-12-02; details pending the owner's approval of the M4 plan): M4 is the Claude Code blind arm; the report moved from M4 to M5."
- Section 14.2: a table row "M4 Claude Code blind arm: ≤ $5 proposed, out of the unused M3 envelope", and a note on its source, as for the earlier changes.
