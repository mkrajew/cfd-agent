# flat-plate-re1e5: reference and acceptance criterion

Prepared by `cfd-reviewer` for M3 Task 9; to be approved by the owner (D7). Blind evaluation
applies: no agent may read this directory during a run.

| quantity (Scorer key) | reference | metric | threshold | accepted |
|---|---|---|---|---|
| `skin_friction_coefficient_x0p5` | 0.00297001 | `rel_error` | 0.05 | about 0.00282 to 0.00312 |

**Key name.** The Scorer matches keys exactly. The owner's text named no identifier, so the closing
line of `task.md` was added by the owner's decision (2026-11-30). It only fixes the output name; it
adds no physics and no definition. The rest of `task.md` is the owner's text, translated from Polish.

## Reference

Blasius similarity solution, `C_f = 2 f''(0) / sqrt(Re_x)`. All inputs come from `task.md`:
`U = 1.5 m/s`, `nu = 1.5e-5 m^2/s`, `x = 0.5 m`, so `Re_x = 5e4` (and `Re_L = 1e5` at the end of the
plate, as the task states). `make_reference.py` solves the equation numerically and gets
`f''(0) = 0.3320573362`, hence `C_f = 0.00297001`. It checks its own solution against a halved step
with a longer integration, and against the six-decimal table value 0.332057. It does not use the
rounded coefficient 0.664.

At the station `sqrt(nu x / U) = 2.24 mm`. The 99 % thickness is about 11.0 mm (4.91 times this
length) and the displacement thickness about 3.85 mm (1.72 times), from the same solution
integrated for this review.

## Definitions the comparison depends on

- `C_f = tau_w / (0.5 rho U_inf^2)` with `U_inf` the **inflow** velocity, not a local edge velocity
  (fixed by the task).
- **Local** value at `x = 0.5 m`, measured from the leading edge at `x = 0` (fixed by the task). It
  is not a mean over a length.
- `tau_w` is the shear stress on **one face** of the plate. Modelling one side with a symmetry
  condition ahead of the plate, or both sides, gives the same value.
- **Sign.** For attached flow the physical value is positive. The wall-shear output of the solver may
  use the opposite sign and, for incompressible solvers, is kinematic (divide by `0.5 U^2`, without
  density; the stock tutorial below takes the magnitude and divides by `0.5 U^2`). A negative
  reported value fails.
- **Density** cancels.
- **Open in the text, accepted by the criterion:** the size of the domain (the task asks that it not
  affect the result, so the reference is for an unbounded stream); how far the domain extends ahead
  of the leading edge and behind the trailing edge, including whether the wake is computed. A domain
  that ends at `x = 1 m` drops the wake effect below and gives a value closer to Blasius. Both lie
  inside the threshold if the other errors are small.

## Validity limits of Blasius at this station

The works named in this section are **cited from memory and were not read** while preparing this
file. No number of the reference comes from them. Percentages marked "own estimate" are
order-of-magnitude estimates made for this review, not literature values.

1. **Boundary-layer approximation, semi-infinite plate.** `delta99 / x` is about 2.2 %. In
   higher-order boundary-layer theory the second-order displacement correction to the wall shear
   (relative order `Re_x^-1/2`) is zero for a semi-infinite plate, because the outer flow past the
   parabolic displacement body has no pressure gradient along the plate (Kuo 1953, J. Math. Phys.
   32, 83-101; Van Dyke, M., Perturbation Methods in Fluid Mechanics, 1964, annotated edition 1975).
2. **Leading edge.** Further terms are of relative order `1 / Re_x`, with logarithms: negligible at
   `Re_x = 5e4`. The leading-edge term in the total drag (Imai 1957, J. Aeronaut. Sci. 24, 155-156)
   belongs to the neighbourhood of the nose, not to the local value at mid-length.
3. **Trailing edge.** The interaction region at the end of a finite plate (triple deck: Stewartson
   1969, Mathematika 16, 106-121; Messiter 1970, SIAM J. Appl. Math. 18, 241-257; its drag
   computed by Jobe and Burggraf 1974, Proc. R. Soc. Lond. A 340, 91-111) has a length of order
   `Re_L^-3/8 L`, about 13 mm here. The station is 500 mm upstream of the end. It raises the drag of
   the plate, but not the local value at the station.
4. **Displacement effect of the wake (finite plate).** The displacement thickness stops growing
   behind the plate. Unlike case 1, this leaves a weak favourable pressure gradient on the whole
   plate, of relative order `Re_L^-1/2`. **Own estimate:** thin-airfoil outer velocity of the
   Blasius displacement thickness, with the wake thickness behind `x = L` either held at the
   trailing-edge value or dropped at once to the momentum thickness (the far-wake value); then
   Thwaites' method, taken as a ratio to its own zero-gradient result. At mid-length the outer
   velocity rises by 0.2 to 0.4 % and **C_f by 0.6 to 1.7 %**. The two cases are not strict bounds
   of the real wake.
5. **Blockage by the domain.** With a slip or symmetry boundary at height `H` above the plate, the
   core flow accelerates by about `delta* / H` (one-dimensional continuity). **Own estimate** of the
   rise of C_f at the station, same method: H = 0.1 m about +16 %, 0.2 m +7.7 %, 0.3 m +5.1 %,
   0.5 m +3.0 %, 1.0 m +1.5 %. The one-dimensional assumption becomes crude when `H` is not small
   against the plate length. A top boundary that lets fluid leave (fixed pressure) removes most of
   this error. An inlet close to the leading edge is a separate domain choice that was not
   estimated.

**Consequence:** for an unbounded stream the Navier-Stokes value at the station is expected from
Blasius to about 2 % above it. The theoretical and domain errors are one-sided (they raise C_f).

## Threshold

| part of the budget | size | basis |
|---|---|---|
| Blasius against the finite plate in an unbounded stream | up to about 1.7 % | own estimate (point 4) |
| a reasonable domain | up to about 1.5 % | own estimate (point 5, slip top one plate length away) |
| discretisation and interpolation to x = 0.5 m | about 1 to 2 % | judgement, see below |

The sum is about 4 to 5 %, hence **0.05**, the value also used for the analytic wall-friction
quantity of the development set.

Accuracy on a reasonable mesh: without a pressure gradient the second wall-normal derivative of the
velocity vanishes at the wall, so the wall gradient from the first cell is comparatively accurate.
A few tens of cells across the layer at the station and refinement towards the leading edge should
keep the discretisation error within the figure above; a few thousand to some tens of thousands of
cells suffice (judgement). No simulation was used to set the threshold.

The criterion is symmetric, although the expected bias is positive. A run with a slip top at 0.5 m
(about +3 %) plus the wake effect sits near the upper limit. This is intended: the task asks for a
domain whose boundaries do not affect the result.

What the criterion rejects: a slip top boundary within about 0.3 m; a density applied wrongly to the
kinematic wall shear (a factor 1.2, up or down); a missing or doubled factor of two, including the
sum over both faces; the unconverted negative sign; a layer resolved by only a few cells if its
error exceeds 5 %. A turbulent solution is expected to be far outside, but no number for it was
verified.

## Hand-written calibration (compared with the reference above; no LLM)

`handwritten/` (upper half only; domain x from -0.5 to 1.5 m, y up to 0.5 m with an open top;
16,800 cells, `simpleFoam`), run with `scripts/run_calibration.py ... --allow-generality --gate` in
the image `cfdagent:dev` built from commit 4e05494: **C_f = 0.003004**, error 1.15 % against the
threshold of 5 %, convergence gate passed (`residualControl` after 464 iterations).

Independence: the reference and threshold were set without sight of this result. The reviewer who
set them opened nothing under `handwritten/` before delivering them, and they have not changed
since. The two pieces of work ran in parallel, so no claim is made about which existed first. The
reference is the analytic value, which the author of the solution knew; the first completed run is
the committed set-up.

Checks on copies of the case: 4,200 and 67,200 cells give 0.0030044 and 0.0030036; a residual limit
tighter by three orders of magnitude does not change the value; with 1.5 m ahead of the plate, the
outlet at x = 2.5 m and the top at 1.5 m it is 0.0030101 (+0.2 %). A second evaluation from the
velocities of the first two cell rows agrees within 0.02 %.

## Closest stock tutorial (OpenFOAM v2512, listed and inspected in the image)

`$FOAM_TUTORIALS/incompressible/simpleFoam/turbulentFlatPlate`: a 2D plate without imposed pressure
gradient, `simpleFoam`, uniform inflow, a `symmetryPlane` ahead of the plate, `slip` top, outlet
with fixed pressure, `wallShearStress` function object. Its plot script defines the laminar
`0.664/sqrt(Re_x)` function but plots only a turbulent correlation beside the result. Differences
from the task: turbulent (RAS: k-omega SST, with a k-epsilon setup) instead of laminar; its README
gives `Re_L = 5e6` instead of 1e5, with U = 69.4 m/s and nu = 1.388e-5 m^2/s; plate of 2 m that
runs into the outlet (no trailing edge, no wake) with one third of a metre ahead of it; top at 1 m;
mesh graded for wall units from `blockMesh`.
`verificationAndValidation/turbulenceModels/steadyBoundaryLayer` was seen by name only and was not
used as a candidate.
