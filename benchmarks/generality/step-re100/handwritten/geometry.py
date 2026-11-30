"""Hand-written geometry script: 2D plane channel with a downward-facing step.

The step face is the plane x = 0. The inlet channel (height h) occupies x in [-5h, 0] and
y in [0, h]; behind the step the floor is at y = -h and the channel runs to x = 30h. The top wall
y = h is straight. The solid is one cell thick in z. Writes ``geometry.step`` and
``boundary_manifest.json`` into the current working directory.
"""

import json

import cadquery as cq

H = 0.01  # inlet channel height and step height [m]
UPSTREAM = 5 * H
DOWNSTREAM = 30 * H
THICKNESS = 0.001

outline = [
    (-UPSTREAM, 0.0),
    (0.0, 0.0),
    (0.0, -H),
    (DOWNSTREAM, -H),
    (DOWNSTREAM, H),
    (-UPSTREAM, H),
]
solid = cq.Workplane("XY").polyline(outline).close().extrude(THICKNESS)
cq.exporters.export(solid, "geometry.step")


def plane(axis, value):
    return {"kind": "plane", "axis": axis, "value": value}


manifest = {
    "dimensionality": "2D",
    "patches": [
        {"name": "inlet", "type": "patch", "locators": [plane("x", -UPSTREAM)]},
        {"name": "outlet", "type": "patch", "locators": [plane("x", DOWNSTREAM)]},
        {"name": "topWall", "type": "wall", "locators": [plane("y", H)]},
        {"name": "floor", "type": "wall", "locators": [plane("y", -H)]},
        # the floor of the inlet channel and the vertical step face
        {"name": "stepWalls", "type": "wall", "locators": [plane("y", 0.0), plane("x", 0.0)]},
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
