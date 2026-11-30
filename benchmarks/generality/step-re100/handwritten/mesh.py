"""Hand-written mesh script: structured quads in five blocks, one cell in z.

Reads ``geometry.step`` and ``boundary_manifest.json`` from the current working directory and
writes ``mesh.msh`` (MSH 2.2 ASCII). The geometry comes from the STEP file: its base face is cut
by the two lines that continue the step edges (x = 0 up to the top wall, y = 0 to the outlet) and
by a line at x = 12 H, into five rectangles, each meshed transfinitely, then extruded by one layer.

Resolution (times ``REFINE``): uniform cell height H / 40; cells H / 20 long from the step to
x = 12 H, stretched to about 0.3 H at the outlet; the inlet channel is refined towards the step.
"""

import gmsh

from cfdagent.manifest import MANIFEST_FILE_NAME, BoundaryManifest
from cfdagent.tools.gmsh_helpers import assign_physical_groups

H = 0.01
REFINE = 1.0  # changed only in copies of this file, for grid studies
NY = round(40 * REFINE)  # cells over one height H
FINE_END = 12 * H
N_UPSTREAM = round(60 * REFINE)
N_FINE = round(240 * REFINE)
N_FAR = round(120 * REFINE)
EPS = 1e-6  # gmsh bounding boxes are widened by about 1e-7

manifest = BoundaryManifest.from_file(MANIFEST_FILE_NAME)

gmsh.initialize()
gmsh.option.setNumber("General.Terminal", 0)
gmsh.model.add("mesh")
gmsh.model.occ.importShapes("geometry.step")
gmsh.model.occ.synchronize()

(volume,) = gmsh.model.getEntities(3)
# The widened bounding box is rounded back, so that the cut lines end exactly on the outline.
xmin, ymin, zmin, xmax, ymax, zmax = (round(v, 6) for v in gmsh.model.getBoundingBox(*volume))
(base,) = [
    tag
    for _, tag in gmsh.model.getEntities(2)
    if abs(gmsh.model.getBoundingBox(2, tag)[2] - zmin) < EPS
    and abs(gmsh.model.getBoundingBox(2, tag)[5] - zmin) < EPS
]
copied = gmsh.model.occ.copy([(2, base)])
gmsh.model.occ.remove([volume], recursive=True)


def line(a, b):
    p0 = gmsh.model.occ.addPoint(a[0], a[1], zmin)
    p1 = gmsh.model.occ.addPoint(b[0], b[1], zmin)
    return (1, gmsh.model.occ.addLine(p0, p1))


cuts = [
    line((0.0, 0.0), (0.0, ymax)),
    line((0.0, 0.0), (xmax, 0.0)),
    line((FINE_END, ymin), (FINE_END, ymax)),
]
gmsh.model.occ.fragment(copied, cuts)
gmsh.model.occ.synchronize()
faces = gmsh.model.getEntities(2)
assert len(faces) == 5, f"expected 5 blocks, got {len(faces)}"


def curve_cells(tag):
    """Number of cells and geometric ratio of one boundary curve, from its position and length."""
    x0, y0, _, x1, y1, _ = gmsh.model.getBoundingBox(1, tag)
    if x1 - x0 < EPS:  # vertical curve: every block is one height H tall
        return NY, 1.0
    if x1 <= EPS:  # inlet channel: refined towards the step at x = 0
        return N_UPSTREAM, 0.97 ** (1 / REFINE)
    if x1 <= FINE_END + EPS:
        return N_FINE, 1.0
    return N_FAR, 1.0135 ** (1 / REFINE)


for _, curve in gmsh.model.getEntities(1):
    cells, ratio = curve_cells(curve)
    if ratio != 1.0:
        # "Progression" runs along the curve's own parameter, from its start to its end
        (u_start,), (u_end,) = gmsh.model.getParametrizationBounds(1, curve)
        x_start = gmsh.model.getValue(1, curve, [u_start])[0]
        x_end = gmsh.model.getValue(1, curve, [u_end])[0]
        # ratio < 1 (cells shrink) or > 1 (cells grow) is meant in the +x direction
        if x_end < x_start:
            ratio = 1.0 / ratio
    gmsh.model.mesh.setTransfiniteCurve(curve, cells + 1, "Progression", ratio)

for _, face in faces:
    gmsh.model.mesh.setTransfiniteSurface(face)
    gmsh.model.mesh.setRecombine(2, face)

gmsh.model.occ.extrude(faces, 0, 0, zmax - zmin, numElements=[1], recombine=True)
gmsh.model.occ.synchronize()

assign_physical_groups(manifest)

gmsh.option.setNumber("Mesh.MshFileVersion", 2.2)
gmsh.option.setNumber("Mesh.Binary", 0)
gmsh.model.mesh.generate(3)
gmsh.write("mesh.msh")
gmsh.finalize()
