"""Hand-written geometry script: 2D flow along a thin flat plate of zero thickness.

By symmetry only the half above the plate is modelled. The plate is the part 0 <= x <= 1 m of the
lower boundary y = 0; ahead of the leading edge and behind the trailing edge the lower boundary is
the symmetry plane. The extents are in ``domain.json`` next to this script (``up``: distance from
the leading edge to the inlet, ``end``: x of the outlet, ``height``: of the open upper boundary).
The solid is one cell thick in z. Writes ``geometry.step`` and ``boundary_manifest.json`` into the
current working directory.
"""

import json
from pathlib import Path

import cadquery as cq

PLATE = 1.0  # plate length [m]
THICKNESS = 0.01
extent = json.loads((Path(__file__).parent / "domain.json").read_text(encoding="utf-8"))
UP, END, HEIGHT = extent["up"], extent["end"], extent["height"]

outline = [(-UP, 0.0), (0.0, 0.0), (PLATE, 0.0), (END, 0.0), (END, HEIGHT), (-UP, HEIGHT)]
# clean=False keeps the three parts of the lower boundary as separate faces
solid = cq.Workplane("XY").polyline(outline).close().extrude(THICKNESS, clean=False)
cq.exporters.export(solid, "geometry.step")


def plane(axis, value):
    return {"kind": "plane", "axis": axis, "value": value}


def lower(x0, x1):
    margin = 1e-4
    return {
        "kind": "box",
        "box": [x0 - margin, -margin, -margin, x1 + margin, margin, THICKNESS + margin],
    }


manifest = {
    "dimensionality": "2D",
    "patches": [
        {"name": "inlet", "type": "patch", "locators": [plane("x", -UP)]},
        {"name": "outlet", "type": "patch", "locators": [plane("x", END)]},
        {"name": "top", "type": "patch", "locators": [plane("y", HEIGHT)]},
        {"name": "plate", "type": "wall", "locators": [lower(0.0, PLATE)]},
        {
            "name": "symmetry",
            "type": "symmetryPlane",
            "locators": [lower(-UP, 0.0), lower(PLATE, END)],
        },
        {
            "name": "frontAndBack",
            "type": "empty",
            "locators": [plane("z", 0.0), plane("z", THICKNESS)],
        },
    ],
}
with open("boundary_manifest.json", "w", encoding="utf-8") as f:
    json.dump(manifest, f, indent=2)
    f.write("\n")
