#!/usr/bin/env python3
"""RackTicker shelf stand: two hook-on side stands for the V10 bezel.

Nothing changes on the bezel. Each stand hangs on the rack ear of a face-end
piece using the two rack-screw slots that are already there:

  * a plinth under the ear carries the weight; a low toe runs 22 mm forward
    under it so the display is hard to tip forward
  * a post behind the ear stops it tipping back
  * two printed hooks pass through the rack slots; their small heads sit in
    front of the ear, exactly where rack screws would, and stop it tipping
    forward
  * a base and diagonal strut run rearward, behind the screen

Fitting: lift the display about 4 mm, push it back onto the hooks, lower it.
No screws, no glue, nothing flexes.

Coordinates are the V10 assembly frame (rackticker_v10_params.py): X across,
Y up (0 = bottom of the bezel), Z rearward (0 = bezel front face). The stand
for the end at X = 0 is built here; the other end's stand is its mirror image.

Run:  python build_shelf_stand.py   (CadQuery environment, requirements-cad.txt)
"""

from __future__ import annotations

from pathlib import Path

import cadquery as cq

import rackticker_v10_params as P
from build_bezel_v10 import bx, prism, fuse_all, cut_all

HERE = Path(__file__).resolve().parent
OUT = HERE / "shelf-stand"

# ---------------------------------------------------------------------------
# The ear these stands hang on (measured on the exported v10b STL, see
# validate_shelf_stand.py, which re-measures it every run)
# ---------------------------------------------------------------------------
PAD_T = P.RAIL_PAD_T                 # 5.00, rack ear thickness
EAR_FREE_X = P.RAIL_ZONE_X           # 24.00, nothing behind the ear inboard of here
SLOT_XC = P.RACK_HOLE_DX             # 8.75
SLOT_YC = P.RACK_HOLE_Y              # (6.35, 82.55)
SLOT_W, SLOT_H = P.RACK_SLOT_W, P.RACK_SLOT_H   # 7 x 9 capsule
TOP_EDGE = P.RACK_H - P.EDGE_CHAMFER  # 88.30, where the top front chamfer starts

# ---------------------------------------------------------------------------
# Stand parameters
# ---------------------------------------------------------------------------
X0 = SLOT_XC - 3.0          # 5.75  outboard face = hook outboard face = print bed
X1 = EAR_FREE_X - 0.5       # 23.50 0.5 mm clear of the bezel's wing band
HOOK_HW = 3.0               # hook is 6.0 wide in a 7.0 slot
HOOK_HH = SLOT_H / 2 - 0.4  # 4.10, 0.4 mm clear of each slot end on the way in
HOOK_CH = (1.9, 0.5)        # octagon corner: (y at the side, x at the end)
FRONT_GAP = 0.20            # hook head to ear front face
REAR_GAP = 0.25             # ear rear face to post
HEAD_T = 2.5                # hook head thickness, in front of the ear
LOW_OVERLAP = 3.0           # lower hook head overlaps the ear above its slot
LIFT = LOW_OVERLAP + 0.4    # 3.40, how far the display lifts to fit / remove

FOOT_H = 10.0               # bezel bottom sits this far above the shelf
FOOT_Z0 = 1.0               # plinth top front edge, set back behind the bezel face
TOE = 22.0                  # low wedge toe reaching this far in front of the face: tipping margin
POST_Z0 = PAD_T + REAR_GAP  # 5.25
POST_T = 8.0
POST_Z1 = POST_Z0 + POST_T  # 13.25
POST_TOP = TOP_EDGE         # hidden behind the ear
BASE_T = 6.0
BASE_L = 62.0               # base reaches 62 mm behind the face (back and front tip margins balanced)
STRUT_W = 6.0
RELIEF = (-12.0, 46.0, 0.8)  # underside relief Z0, Z1, depth: stands on toe + heel pads

Y_SHELF = -FOOT_H

# Hook centres when seated (display resting on the plinths)
HOOK_C = [(SLOT_XC, yc + LIFT) for yc in SLOT_YC]


def octagon(cx, cy, ymax=None):
    """Hook outline seen from the front: the rack slot capsule shrunk by
    0.4 mm, with 45-ish degree corners so it also prints without support."""
    hw, hh = HOOK_HW, HOOK_HH
    ys, xe = HOOK_CH
    pts = [(-xe, -hh), (xe, -hh), (hw, -ys), (hw, ys), (xe, hh), (-xe, hh),
           (-hw, ys), (-hw, -ys)]
    pts = [(cx + x, cy + y) for x, y in pts]
    if ymax is None:
        return pts
    from shapely.geometry import Polygon, box
    poly = Polygon(pts).intersection(box(-1e3, -1e3, 1e3, ymax))
    return list(poly.exterior.coords)[:-1]


def neck_outline(cx, cy):
    """The part of the hook that stays inside the slot when seated: the hook
    outline intersected with itself shifted down by the lift."""
    from shapely.geometry import Polygon
    a = Polygon(octagon(cx, cy))
    b = Polygon(octagon(cx, cy - LIFT))
    return list(a.intersection(b).exterior.coords)[:-1]


def hooks(ear_contact=False):
    out = []
    z_head0 = -FRONT_GAP - HEAD_T
    z_head1 = -FRONT_GAP
    for i, (cx, cy) in enumerate(HOOK_C):
        ymax = TOP_EDGE if i == 1 else None
        out.append(prism(octagon(cx, cy, ymax), "xy", z_head0, z_head1))
        out.append(prism(neck_outline(cx, cy), "xy", z_head1 - 0.01, POST_Z0 + 1.0))
    return out


def profile(base_l=BASE_L, strut=True):
    """Side profile as a shapely polygon in (Z, Y): a right-angled wedge -
    post at the front, base on the shelf, a strut along the hypotenuse - with a
    triangular window whose rounded corners act as gussets."""
    from shapely.geometry import Polygon
    y0, c = Y_SHELF, 0.6
    # front: plinth top chamfer, then the toe's top slopes down to a 3 mm nose
    front = [(FOOT_Z0 + c, 0.0), (FOOT_Z0, -c), (-0.5, -1.0), (-TOE + 1.5, y0 + 4.5),
             (-TOE, y0 + 3.0)]
    if not strut:
        # same post top as the full stand: where its hypotenuse meets the post
        hz0, hy1 = POST_Z1 - 3.0, Y_SHELF + 4.0
        y_at_post = POST_TOP + 3.0 * (hy1 - POST_TOP) / (BASE_L - hz0)
        outer = Polygon([(-TOE, y0), (base_l, y0), (base_l, y0 + BASE_T),
                         (POST_Z1, y0 + BASE_T + 6), (POST_Z1, y_at_post),
                         (POST_Z1 - 3, POST_TOP), (POST_Z0, POST_TOP), (POST_Z0, 0.0)] + front)
        return outer
    top = (POST_Z1 - 3.0, POST_TOP)            # hypotenuse starts at the post-top chamfer
    foot = (base_l, y0 + 4.0)                  # and ends 4 mm above the shelf
    outer = Polygon([(-TOE, y0), (base_l, y0), foot, top,
                     (POST_Z0, POST_TOP), (POST_Z0, 0.0)] + front)
    # window: inside the post (Z > POST_Z1), above the base (Y > y0 + BASE_T),
    # and STRUT_W inside the hypotenuse; corners rounded to R
    import math
    (za, ya), (zb, yb) = top, foot
    dz, dy = zb - za, yb - ya
    n = math.hypot(dz, dy)
    nz, ny = -dy / n, dz / n                   # unit normal of the hypotenuse...
    if nz < 0:
        nz, ny = -nz, -ny                      # ...pointing out of the wedge
    off = STRUT_W
    pa = (za - nz * off, ya - ny * off)
    pb = (zb - nz * off, yb - ny * off)
    def x_line(zc):     # Y on the inner hypotenuse at Z = zc
        return pa[1] + (zc - pa[0]) * (pb[1] - pa[1]) / (pb[0] - pa[0])
    def z_line(yc):
        return pa[0] + (yc - pa[1]) * (pb[0] - pa[0]) / (pb[1] - pa[1])
    yb_in = y0 + BASE_T
    hole = Polygon([(POST_Z1, yb_in), (z_line(yb_in), yb_in), (POST_Z1, x_line(POST_Z1))])
    R = 5.0
    hole = hole.buffer(-R, join_style=1).buffer(R, resolution=6)
    return outer.difference(hole)


def frame(x0=X0, x1=X1, base_l=BASE_L, strut=True):
    """The side profile (Y-Z), extruded across X."""
    poly = profile(base_l, strut)

    def wire(coords):
        return cq.Wire.makePolygon([cq.Vector(x0, y, z) for z, y in list(coords)[:-1]], close=True)

    face = cq.Face.makeFromWires(wire(poly.exterior.coords), [wire(i.coords) for i in poly.interiors])
    body = cq.Solid.extrudeLinear(face, cq.Vector(x1 - x0, 0, 0))
    if base_l > RELIEF[1] + 8:
        body = body.cut(bx(x0 - 1, x1 + 1, Y_SHELF - 1, Y_SHELF + RELIEF[2], RELIEF[0], RELIEF[1]))
    return body.clean()


def stand_right():
    """The stand for the bezel end at X = 0 (on your right as you face the screen)."""
    return fuse_all([frame()] + hooks())


def fit_tester():
    """Full-height post, plinth and both hooks on a short stub base: checks both
    slot fits, their spacing, the plinth height and the front/back play."""
    body = frame(x0=X0, x1=X0 + 12.0, base_l=24.0, strut=False)
    return fuse_all([body] + hooks())


def mirror_to_left(shape):
    return shape.mirror("YZ", basePointVector=(P.SEAM_X, 0, 0))


# print pose: outboard face down, side profile flat on the bed
def print_pose(shape, left=False):
    if left:
        # (x, y, z) -> (Z, Y, -X)
        s = shape.rotate((0, 0, 0), (0, 1, 0), 90)
    else:
        # (x, y, z) -> (-Z, Y, X)
        s = shape.rotate((0, 0, 0), (0, 1, 0), -90)
    bb = s.BoundingBox()
    return s.translate((-bb.xmin, -bb.ymin, -bb.zmin))


PARTS = {
    "shelf-stand-right": (stand_right, False, False),
    "shelf-stand-left": (stand_right, True, True),
    "shelf-stand-fit-test": (fit_tester, False, False),
}


def build():
    shapes = {}
    for name, (fn, mirror, left) in PARTS.items():
        s = fn()
        if mirror:
            s = mirror_to_left(s)
        assert s.isValid(), name
        assert len(s.Solids()) == 1, (name, len(s.Solids()))
        shapes[name] = (s, left)
    return shapes


def export(shapes):
    import trimesh
    for d in ("stl", "step", "3mf", "assembly-stl"):
        (OUT / d).mkdir(parents=True, exist_ok=True)
    meshes = {}
    for name, (s, left) in shapes.items():
        stem = f"rackticker-{name}"
        cq.exporters.export(cq.Workplane().add(s), str(OUT / "step" / f"{stem}.step"))
        cq.exporters.export(cq.Workplane().add(s), str(OUT / "assembly-stl" / f"{stem}-assembly.stl"),
                            tolerance=0.005, angularTolerance=0.05)
        stl = OUT / "stl" / f"{stem}.stl"
        cq.exporters.export(cq.Workplane().add(print_pose(s, left)), str(stl),
                            tolerance=0.005, angularTolerance=0.05)
        m = trimesh.load(stl, process=True, force="mesh")
        m.merge_vertices()
        m.export(OUT / "3mf" / f"{stem}.3mf")
        meshes[name] = m
        print(f"{name:24s} print bbox {m.extents.round(2)} mm  solid {m.volume / 1000:.1f} cm3")
    # both stands on one A1 mini plate, nested along the bed's Y
    r, l = meshes["shelf-stand-right"].copy(), meshes["shelf-stand-left"].copy()
    gap = 6.0
    ey = r.extents[1]
    # lay each part's long side (its height, print Y) along the bed X
    for m in (r, l):
        m.apply_transform(trimesh.transformations.rotation_matrix(-1.5708, (0, 0, 1)))
        m.apply_translation(-m.bounds[0])
    total = r.extents[1] + gap + l.extents[1]
    x_off = (P.BED_X - r.extents[0]) / 2
    y_off = (P.BED_Y - total) / 2
    r.apply_translation((x_off, y_off, 0))
    l.apply_translation(((P.BED_X - l.extents[0]) / 2, y_off + r.extents[1] + gap, 0))
    scene = trimesh.Scene()
    scene.add_geometry(r, node_name="shelf-stand-right", geom_name="shelf-stand-right")
    scene.add_geometry(l, node_name="shelf-stand-left", geom_name="shelf-stand-left")
    scene.export(OUT / "3mf" / "rackticker-shelf-stand-pair-plate.3mf")
    print("pair plate bounds", scene.bounds.round(2).tolist(), "(bed 180 x 180)")
    _ = ey
    return meshes


def main():
    shapes = build()
    export(shapes)


if __name__ == "__main__":
    main()
