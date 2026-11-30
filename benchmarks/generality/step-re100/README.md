# step-re100: reference and acceptance criterion

Prepared by `cfd-reviewer` for M3 Task 9; to be approved by the owner (D7). Blind evaluation
applies: no agent may read this directory during a run.

| quantity (Scorer key) | reference | metric | threshold | accepted |
|---|---|---|---|---|
| `recirculation_length_over_h` | 5.11 | `rel_error` | 0.08 | about 4.70 to 5.52 |

**Key name.** The Scorer matches keys exactly. The owner's text named no identifier, so the closing
line of `task.md` was added by the owner's decision (2026-11-30). It only fixes the output name; it
adds no physics and no definition. The rest of `task.md` is the owner's text, translated from Polish.

**Strength of the reference: weak to moderate.** One of the five numbers was read in the paper that
computed it (a preprint, on a coarse grid). Four are second-hand. For none of the four is the inlet
geometry verified.

## Definitions the comparison depends on

- **Reynolds number.** The numbers of the task give `U_mean*h/nu = 100`, with `h` the step height,
  which is also the height of the inlet channel. The sentence "the Reynolds number is 100" names no
  length; this is the only one of the usual lengths that reproduces it. The literature mostly uses
  the downstream height `H = 2h`, or the hydraulic diameter `2h` of the inlet channel; both give
  **200** for the same flow. `U_mean`, `h` and `nu` are all given, so the conversion is fixed.
  Published values at "Re = 100" in those conventions belong to a different flow.
- **Length.** The primary recirculation zone behind the step, from the step face to the point on the
  bottom wall where the flow reattaches, divided by `h`. The origin is the step face, not the inlet
  of the domain.
- **Readings the text allows.** Zero of the streamwise wall shear, sign change of the streamwise
  velocity in the first cells above the wall, and the point where the dividing streamline meets the
  wall are the same point in the limit of a fine mesh. They differ by about a cell, which the
  threshold covers.
- **Corner eddy.** A small eddy at the foot of the step face can add a second sign change of the wall
  shear close to the step. The zone the task asks for ends at the far reattachment point. A value
  read at the edge of the corner eddy is a wrong reading, and the criterion rejects it.
- **Nothing else is open** for the comparison. Density does not enter the length. At this Reynolds
  number Katsoudas et al. find no separation bubble on the top wall.

## Published values at the same flow

`make_reference.py` holds the numbers as printed and re-derives the reference.

| source | as printed | x_r/h | read? | inlet treatment |
|---|---|---|---|---|
| Katsoudas et al. (2025), Table 1 | x_r/h = 4.95 at Re_H = 200 | 4.950 | **read** (text and PDF pages 3-9) | inlet section of 1.35 h, parabola at its inlet |
| Erturk (2008) | 2.491 | 4.982 | second-hand (Wei et al., Table 5) | not verified |
| Barton (1995) | 2.565 | 5.130 | second-hand (same table) | not verified |
| Chiu (2018) | 2.608 | 5.216 | second-hand (same table) | not verified |
| Barber and Fonty (2001) | 2.635 | 5.270 | second-hand (same table) | not verified |

The table is on PDF page 33 of Wei et al. Its plain-text extraction shifts the rows, so the values
above were read from the rendered page. The paper's PINN results (2.604 to 2.632) are not used.

### Reynolds number and length unit, source by source

- **Katsoudas et al.** define `Re_H = u_a*H/nu` with `u_a` the mean inlet velocity and `H` the
  downstream height, and state that for expansion ratio 2 this equals the value on the hydraulic
  diameter of the inlet. Their `h` is the step height, `H/2` (read). The geometry places the step at
  `x = 0.675 H = 1.35 h`; the figures show the inlet channel upstream of it. The domain is 15 H long.
  The reattachment point is where the wall shear is zero. Their grid is 199 x 109; every value in
  Table 1 is a multiple of 0.15, close to one grid step in x (15 H / 199 = 0.151 h). The resolution
  of their 4.95 is therefore about +-0.15 (3 %). This is an observation about the table, not a
  statement of the authors. They report grid differences up to 2.3 % for Re from 100 to 800.
- **Wei et al.** print these values in the column headed "200" of their Table 5, and the text calls
  it `Re = 200`. They **do not state** the Reynolds number definition or the unit of x1 for this case
  (no definition found in the text). Derived here: the domain is 20 x 1, the inlet profile
  `u = 24y(0.5 - y)` on the upper half has mean 1 and maximum 1.5, and the equations are
  non-dimensional with `1/Re`. The natural reading is `Re = U_mean*H/nu` with `H = 1`, and x1 in
  units of `H = 2h`. Two consistency checks support it:
  1. Their Fig. 17 (Re = 800) shows, read from the graph, primary reattachment near x = 6 and a top
     bubble from about 5 to about 10.5. Chiang and Sheu (1999, Phys. Fluids, Table II, read) quote
     Gartling (1990) and Gresho et al. (1993) at Re = 800 on the hydraulic diameter of the inlet:
     12.2, 9.7 and 20.96 step heights, that is 6.1, 4.85 and 10.48 in units of H.
  2. The doubled Erturk values at 200 and 400 (4.98 and 8.24 h) are close to the values of Katsoudas
     et al. at Re_H = 200 and 400 (4.95 and 8.10 h) and to the curves of their Fig. 7. With the step
     height as the unit, 2.5 at Re = 200 would lie below their 3.00 at Re = 100.

  The conversion is established by consistency, not by a statement in the paper.
- **The four quoted computations.** Their own Reynolds number definitions, units and geometries
  were not checked. Wei et al. draw their own domain with the parabola at the step plane (no inlet
  channel, Fig. 15) and compare it with these numbers; that does not show what each source did.

### Inlet channel

The task imposes the parabola 5 h upstream of the step. Away from the step the flow in that channel
stays a developed channel flow, but close to the step it starts to adjust to the expansion before it
reaches the corner. Armaly et al. (1983, read) measured such a deviation of the profile at the step
from a parabola and attribute it to the pressure change downstream of the expansion. A computation
that imposes the parabola at the step plane suppresses this, so it solves a slightly different
problem.

The only size of the effect found in the texts read: Chiang and Sheu (1999, Phys. Fluids 11, 862)
attached an inlet channel of 10 inlet heights and found a **3 %** difference in x1 at the symmetry
plane (3D, expansion ratio 1.9423; the passage states neither the Reynolds number of that
comparison nor the sign). They add that Barton's 2D study (1997) reported the same. Barton (1997)
was **not read**, and the size of the effect at this Reynolds number in 2D is **not verified**.

### Sources not used for the number

- Armaly, B. F., Durst, F., Pereira, J. C. F. and Schoenung, B. (1983), J. Fluid Mech. 127, 473-496
  (read): experiment and 2D computations at expansion ratio about 1.94; `Re = V*D/nu` with V the
  mean inlet velocity and D twice the inlet height. Reattachment lengths are given as graphs.
- Chiang, T. P., Sheu, T. W. H. and Fang, C. C. (1999), Appl. Math. Model. 23, 915-932: expansion
  ratio 1.9423, lengths as graphs.
- Gartling (1990), Int. J. Numer. Methods Fluids 11, 953-967: not read. Only its values at Re = 800
  were available, second-hand, and they are used above only to check units.
- Erturk (2008), full text not obtained; Barton (1997), Int. J. Numer. Methods Fluids 25, 633-644,
  record only; Biswas, Breuer and Durst (2004), J. Fluids Eng. 126, 362-374, other expansion ratios
  according to its abstract. None of the three was read while preparing this file.

## Reference and threshold

The reference **5.11** is the midpoint of the five values, 4.95 to 5.27 (their mean is 5.110), as in
the development benchmarks where published values scatter.

| part of the budget | size | basis |
|---|---|---|
| half-spread of the published values | 3.1 % | table above |
| inlet channel against profile at the step plane | about 3 % | second-hand for 2D, see above |
| discretisation and reading of the zero crossing | about 2 % | judgement for a second-order solution with a few tens of cells across the step; compare the 2.3 % above |

The linear sum is about 8 %, hence **0.08**. The lowest published value then lies 5 % above the lower
limit (about 4.70) and the highest 4.7 % below the upper limit (about 5.52).

What the criterion still rejects: half the Reynolds number (x_r/h about 3.0, from Table 1 of
Katsoudas et al. at their Re = 100); a length divided by the downstream height (about 2.6); a length
measured from the inlet of the domain (about 10).

The criterion cannot tell apart errors of a few percent, for example a profile imposed at the step
plane instead of 5 h upstream. It tests that the flow was set up and read correctly, not
high-accuracy numerics.

**What would strengthen it before D7:** the table of x1 and the geometry statement of Erturk (2008),
and the 2D numbers with and without inlet channel of Barton (1997). If they put the inlet-channel
case outside 4.9 to 5.3, the reference should be reconsidered. After the first generality run
nothing changes.

## Hand-written calibration (compared with the reference above; no LLM)

`handwritten/` (five structured blocks, 31,200 cells, `simpleFoam`, parabola imposed with
`exprFixedValue`), run with `scripts/run_calibration.py ... --allow-generality --gate` in the image
`cfdagent:dev` built from commit 4e05494: **x_r/h = 4.984**, error 2.5 % against the threshold of
8 %, convergence gate passed (`residualControl` after 962 iterations).

Independence: the reference and threshold were set without sight of this result. The reviewer who
set them opened nothing under `handwritten/` before delivering them, and they have not changed
since. The two pieces of work ran in parallel, so no claim is made about which existed first. The
author of the solution had collected the sources and seen published values before writing it. The
only changes made before the first completed run repaired errors of the mesh script, and no setting
was changed afterwards to move the result.

Checks on copies of the case: half the resolution (7,800 cells) gives 4.985, double (124,800 cells)
4.983, and a residual limit tighter by three orders of magnitude 4.984. The computed value, with
the inlet channel of the task, is thus close to the lower published values (4.95 to 4.98) and 2.5 %
below the midpoint. It is not part of the reference.

## Closest stock tutorial (OpenFOAM v2512, listed and inspected in the image)

`$FOAM_TUTORIALS/incompressible/simpleFoam/pitzDaily`: a 2D step with expansion ratio 2 (inlet
height and step both 25.4 mm), one cell thick with `empty` front and back, outlet with fixed
pressure and zero velocity gradient. Differences from the task: turbulent (RAS, k-epsilon) instead
of laminar; uniform inlet of 10 m/s instead of a parabolic profile; inlet channel of 20.6 mm (about
0.8 step heights) instead of 5 h; the outlet section narrows to a contraction from x = 206 mm to
290 mm, while the task has a straight top wall; air-like viscosity (1e-5 m^2/s); geometry from
`blockMesh`.

`incompressible/simpleFoam/backwardFacingStep2D` is closer by name only: turbulent at a step-height
Reynolds number of 36000 (Driver and Seegmiller), expansion ratio 1.125, k-omega SST, symmetry
planes ahead of the walls. No laminar step tutorial was found among the tutorial directories
searched by name.
