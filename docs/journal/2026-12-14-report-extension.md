# 2026-12-14 Extension of the final report

## 2026-12-14 decision: the English report is expanded

The owner asked for the English report to be expanded so that everything is described professionally, in moderation, taking into account the comments given on the Polish version: the text is about the system and the agentic approach with CFD results as evidence, the four series are explained early, failures are described task by task, Claude Code has its own part, Azure has its own section, and all result figures are shown large. The extended report adds the description of the seven agents, limits and checks, the Azure environment, the changes between the series, the failures task by task, and the conditions and figures of M4. The page margins were reduced to 2 cm.

## 2026-12-14 observation: diagnosis of the M3 step run added to the report

The diagnosis of 2026-12-12 had not been in any repository file. The stored M3 step run (20261202-125803) was rerun on a laptop, without an LLM and without Azure, and reproduced exactly (476 iterations). Two defects were found: the parabolic inlet list was written in wall-to-wall order although the mesh orders the inlet faces differently (the mean is exactly right, so no check noticed), and the mesh was irregular with 8,973 cells, 1,430 of them prisms. First sign change of u in the first cell row: run 4.35; inlet corrected 4.51; inlet corrected and mesh twice as fine 4.71 (ended at endTime 1500, residuals about 1e-8, 118 skewed faces); inlet corrected with the `linear` scheme 4.93; M4 solution 4.97 (4.988 from wall shear). The discretisation error dominates; the Critic had returned success. These are diagnostic computations with hand-made changes, not pipeline results. The evidence files are in the session notes and not in the repository. This replaces the earlier statement in the release notes and the carry-over list that the cause was not examined.

## 2026-12-14 observation: eight new figures, scripts not stored

`fig_geometry`, `fig_meshes`, `fig_fields_1`, `fig_fields_2`, `fig_failed_meshes`, `fig_failed_results`, `fig_cylinder_step` and `fig_convergence` were drawn from local result folders by scripts that are not in the repository, as for the Polish report. They replace `fig_cylinder` and `fig_step`, whose drawing functions were removed from `make_figures.py`. No simulation was run and no Azure resource was used.
