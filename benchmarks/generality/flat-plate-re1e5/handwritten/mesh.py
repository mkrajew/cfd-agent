"""Hand-written mesh script: structured quads in four blocks, one cell in z.

Reads ``geometry.step`` and ``boundary_manifest.json`` from the current working directory and
writes ``mesh.msh`` (MSH 2.2 ASCII). The base face of the STEP solid is cut by vertical lines at
the leading edge (x = 0), at x = 0.1 and at the trailing edge (x = 1) into four rectangles, each
meshed transfinitely and extruded by one layer.

Resolution (times ``REFINE``): across the stream the first cell is 2e-4 m high and the cells grow
away from the lower boundary; along the stream the cells are 5e-4 m long at the leading edge and
grow upstream and downstream, up to 7.5e-3 m on the rest of the plate.
"""

import gmsh

from cfdagent.manifest import MANIFEST_FILE_NAME, BoundaryManifest
from cfdagent.tools.gmsh_helpers import assign_physical_groups

REFINE = 1.0  # changed only in copies of this file, for grid studies
LEADING = 0.1  # end of the finely graded part of the plate
PLATE = 1.0
FIRST_X = 5e-4 / REFINE  # cell length at the leading edge
PLATE_X = 7.5e-3 / REFINE  # cell length on the plate downstream of x = LEADING
FIRST_Y = 2e-4 / REFINE  # height of the first cell
NY = round(70 * REFINE)
N_UP = round(50 * REFINE)
N_LEADING = round(40 * REFINE)
N_PLATE = round((PLATE - LEADING) / PLATE_X)
N_WAKE = round(30 * REFINE)
EPS = 1e-6


def growth_ratio(first, length, cells):
    """The ratio r > 1 of ``cells`` geometrically growing cells that start at ``first``."""
    low, high = 1.0 + 1e-9, 2.0
    for _ in range(200):
        mid = 0.5 * (low + high)
        if first * (mid**cells - 1.0) / (mid - 1.0) > length:
            high = mid
        else:
            low = mid
    return low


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


def vertical(x):
    p0 = gmsh.model.occ.addPoint(x, ymin, zmin)
    p1 = gmsh.model.occ.addPoint(x, ymax, zmin)
    return (1, gmsh.model.occ.addLine(p0, p1))


gmsh.model.occ.fragment(copied, [vertical(0.0), vertical(LEADING), vertical(PLATE)])
gmsh.model.occ.synchronize()
faces = gmsh.model.getEntities(2)
assert len(faces) == 4, f"expected 4 blocks, got {len(faces)}"

for _, curve in gmsh.model.getEntities(1):
    # "Progression" runs along the curve's own parameter, from its start to its end
    (u_start,), (u_end,) = gmsh.model.getParametrizationBounds(1, curve)
    start = gmsh.model.getValue(1, curve, [u_start])
    end = gmsh.model.getValue(1, curve, [u_end])
    if abs(end[0] - start[0]) < EPS:  # vertical: refined towards the lower boundary
        cells, ratio = NY, growth_ratio(FIRST_Y, ymax - ymin, NY)
        reverse = end[1] < start[1]
    else:
        left, right = sorted((start[0], end[0]))
        backwards = end[0] < start[0]
        if right <= EPS:  # upstream of the plate: cells grow towards the inlet
            cells, ratio = N_UP, growth_ratio(FIRST_X, right - left, N_UP)
            reverse = not backwards
        elif right <= LEADING + EPS:
            cells, ratio = N_LEADING, growth_ratio(FIRST_X, right - left, N_LEADING)
            reverse = backwards
        elif right <= PLATE + EPS:
            cells, ratio, reverse = N_PLATE, 1.0, False
        else:  # behind the plate
            cells, ratio = N_WAKE, growth_ratio(PLATE_X, right - left, N_WAKE)
            reverse = backwards
    if reverse:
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
