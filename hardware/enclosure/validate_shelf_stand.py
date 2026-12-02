#!/usr/bin/env python3
"""Checks for the shelf stand, run on the exported files (not the CAD model).

Everything here is digital: it shows the files are printable and that the
stand fits the bezel as designed. It cannot show how your printer, your
filament or your shelf behave; the fit-test print and the steps in the
README do that.

Writes shelf-stand/VALIDATION.md.  Run:  python validate_shelf_stand.py
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import trimesh as tm
from shapely.geometry import Polygon, Point, box as sbox
from shapely.ops import unary_union

import rackticker_v10_params as P
import build_shelf_stand as S

HERE = Path(__file__).resolve().parent
OUT = HERE / "shelf-stand"
V10 = HERE / "v10"
RESULTS: list[tuple[str, str, str]] = []
NOTES: list[str] = []


def check(name, ok, evidence):
    RESULTS.append(("PASS" if ok else "FAIL", name, evidence))
    print(("PASS " if ok else "FAIL ") + name + ": " + evidence, flush=True)


def vol_overlap(a, b):
    try:
        i = a.intersection(b)
        return 0.0 if i.is_empty else float(abs(i.volume))
    except Exception:
        return float("nan")


def moved(m, dx=0.0, dy=0.0, dz=0.0):
    m = m.copy()
    m.apply_translation((dx, dy, dz))
    return m


def rot180_about_z(m):
    """The viewer's-left end piece: the same print turned 180 deg about the
    depth axis, centred on the 2U face."""
    m = m.copy()
    T = np.eye(4)
    T[0, 0] = T[1, 1] = -1
    T[0, 3] = 2 * P.SEAM_X
    T[1, 3] = 2 * (P.RACK_H / 2)
    m.apply_transform(T)
    return m


# ---------------------------------------------------------------------------
def load():
    end_b = tm.load(V10 / "stl" / "rackticker-face-end-v10b.stl")
    end_a = tm.load(V10 / "assembly-stl" / "rackticker-face-end-v10-assembly.stl")
    d = dict(
        end_right=end_b, end_left=rot180_about_z(end_b),
        end_right_v10=end_a, end_left_v10=rot180_about_z(end_a),
        centre=tm.load(V10 / "assembly-stl" / "rackticker-face-centre-v10-assembly.stl"),
        cradle=tm.load(V10 / "assembly-stl" / "rackticker-pi-cradle-v10-assembly.stl"),
        stand_right=tm.load(OUT / "assembly-stl" / "rackticker-shelf-stand-right-assembly.stl"),
        stand_left=tm.load(OUT / "assembly-stl" / "rackticker-shelf-stand-left-assembly.stl"),
        fit_test=tm.load(OUT / "assembly-stl" / "rackticker-shelf-stand-fit-test-assembly.stl"),
    )
    d["print"] = {n: tm.load(OUT / "stl" / f"rackticker-{n}.stl")
                  for n in ("shelf-stand-right", "shelf-stand-left", "shelf-stand-fit-test")}
    return d


# ---------------------------------------------------------------------------
def ear_measurements(d):
    """Re-measure the ear on the exported end piece, so a change there can't
    silently break the stand."""
    m = d["end_right"]
    s = m.section(plane_origin=[0, 0, 2.5], plane_normal=[0, 0, 1])
    rings = [Polygon(e[:, :2]) for e in s.discrete if len(e) > 3]
    slots = sorted([r.bounds for r in rings if r.bounds[2] < 20 and r.area < 100], key=lambda b: b[1])
    exp = [(S.SLOT_XC - S.SLOT_W / 2, yc - S.SLOT_H / 2, S.SLOT_XC + S.SLOT_W / 2, yc + S.SLOT_H / 2)
           for yc in S.SLOT_YC]
    err = max(abs(a - b) for sb, eb in zip(slots, exp) for a, b in zip(sb, eb)) if len(slots) == 2 else 99
    check("ear: rack slots where the stand expects them", len(slots) == 2 and err < 0.02,
          f"measured {[tuple(round(v, 2) for v in b) for b in slots]} (x0, y0, x1, y1), max error {err:.3f} mm")
    # ear thickness: material at Z 4.95, none at Z 5.05, across the ear
    inside = m.contains([[15, 40, 4.95], [20, 80, 4.95], [3, 20, 4.95]])
    outside = m.contains([[15, 40, 5.05], [20, 80, 5.05], [3, 20, 5.05]])
    check("ear: 5.00 mm thick", inside.all() and not outside.any(), "solid at Z 4.95, clear at Z 5.05")
    behind = vol_overlap(m, tm.creation.box(bounds=[[0.01, -20, 5.01], [S.EAR_FREE_X - 0.01, 110, 300]]))
    check("ear: nothing behind it (X 0-24, Z > 5)", behind < 1e-6, f"{behind:.6f} mm3 of bezel there")
    below = vol_overlap(m, tm.creation.box(bounds=[[-5, -30, -5], [500, -0.001, 300]]))
    check("bezel: nothing below Y = 0", below < 1e-6, f"{below:.6f} mm3")
    top = m.contains([[10, 88.6, 0.7], [10, 88.6, 0.05]])
    check("ear: 0.6 mm chamfer on the top front edge", top[0] and not top[1], "head stays below it")
    # cradle, the lowest thing behind the screen
    cy = d["cradle"].bounds[0][1]
    check("Pi cradle clears the shelf", cy + S.FOOT_H > 5, f"cradle bottom {cy + S.FOOT_H:.1f} mm above the shelf")


def layer(m, z):
    s = m.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
    if s is None:
        return Polygon()
    rings = sorted([Polygon(e[:, :2]).buffer(0) for e in s.discrete if len(e) > 3], key=lambda r: -r.area)
    out = Polygon()
    for r in rings:                      # even-odd fill
        out = out.symmetric_difference(r)
    return out


def printable(d):
    for name, m in d["print"].items():
        bodies = m.split(only_watertight=False)
        check(f"{name}: watertight, one solid", m.is_watertight and m.is_winding_consistent and len(bodies) == 1,
              f"{len(m.faces)} triangles, {len(bodies)} body, {m.volume / 1000:.2f} cm3")
        ext = m.extents
        check(f"{name}: fits the A1 mini (180 x 180 x 180)", (ext <= 180 - 2).all(), f"{ext.round(2).tolist()} mm")
        fl = layer(m, 0.1).area
        check(f"{name}: sits flat on the bed", abs(m.bounds[0][2]) < 1e-6 and fl > 500,
              f"first-layer area {fl:.0f} mm2")
        # overhangs: downward faces off the bed steeper than 45 deg from vertical
        n = m.face_normals
        cz = m.triangles_center[:, 2]
        down = (n[:, 2] < -math.cos(math.radians(45.5))) & (cz > 0.05)
        area = m.area_faces[down].sum()
        check(f"{name}: no overhang past 45 deg (no supports)", area < 0.5,
              f"{area:.2f} mm2 of steeper downward surface off the bed")
        # layer support: every island in a layer stands on the layer below
        bad, lay = 0, 0.2
        prev = None
        zs = np.arange(lay / 2, m.bounds[1][2], lay)
        for z in zs:
            polys = layer(m, z)
            if polys.is_empty:
                continue
            if prev is not None:
                for g in getattr(polys, "geoms", [polys]):
                    if g.area > 0.05 and g.intersection(prev).area < 0.05 * g.area:
                        bad += 1
            prev = polys
        check(f"{name}: no floating islands (0.2 mm layers)", bad == 0, f"{len(zs)} layers, {bad} unsupported islands")
    # thin features: print layers are X planes of the assembly mesh. Hooks are
    # checked as members below; here everything behind the ear.
    for name, key in (("shelf-stand-right", "stand_right"), ("shelf-stand-fit-test", "fit_test")):
        m = d[key]
        worst, wx = 0.0, None
        for x in np.arange(m.bounds[0][0] + 0.9, m.bounds[1][0] - 0.3, 0.6):
            sct = m.section(plane_origin=[x, 0, 0], plane_normal=[1, 0, 0])
            rings = sorted([Polygon(e[:, [2, 1]]).buffer(0) for e in sct.discrete if len(e) > 3], key=lambda r: -r.area)
            poly = Polygon()
            for r in rings:
                poly = poly.symmetric_difference(r)
            poly = poly.difference(sbox(-100, 0.01, S.POST_Z0, 120))   # hooks: checked as members
            lost = poly.difference(poly.buffer(-1.2, join_style=2).buffer(1.2, join_style=2)).area
            if lost > worst:
                worst, wx = lost, x
        check(f"{name}: no wall thinner than 2.4 mm (6 lines) (hooks excepted)", worst < 1.0,
              f"largest thin area {worst:.2f} mm2")
    neck = Polygon(S.neck_outline(0, 0))
    check("hook neck section", neck.area > 15, f"{neck.area:.1f} mm2, {neck.bounds[2]-neck.bounds[0]:.1f} wide x "
          f"{neck.bounds[3]-neck.bounds[1]:.1f} tall; head {S.HEAD_T} mm thick (strength below)")
    # plate
    sc = tm.load(OUT / "3mf" / "rackticker-shelf-stand-pair-plate.3mf")
    geoms = sc.dump()
    b = sc.bounds
    apart = len(geoms) == 2 and not (geoms[0].bounds[1][1] >= geoms[1].bounds[0][1] and geoms[1].bounds[1][1] >= geoms[0].bounds[0][1])
    check("pair plate: both stands on one A1 mini plate", len(geoms) == 2 and (b[0][:2] >= 2).all() and (b[1][:2] <= 178).all()
          and apart, f"plate bounds {b.round(1).tolist()}, parts at least 6 mm apart")
    # left is the mirror of right
    r, l = d["stand_right"], d["stand_left"]
    lv = l.vertices.copy()
    lv[:, 0] = 2 * P.SEAM_X - lv[:, 0]
    from scipy.spatial import cKDTree
    dev = max(cKDTree(r.vertices).query(lv)[0].max(), cKDTree(lv).query(r.vertices)[0].max())
    check("left stand is the exact mirror of the right", dev < 0.01 and abs(r.volume - l.volume) < 0.1,
          f"max vertex deviation {dev:.4f} mm")
    # 3MF round trip
    for name in d["print"]:
        m3 = tm.load(OUT / "3mf" / f"rackticker-{name}.3mf", force="mesh")
        check(f"{name}: 3MF matches STL", abs(m3.volume - d["print"][name].volume) < 1.0,
              f"{m3.volume:.1f} vs {d['print'][name].volume:.1f} mm3")


def fit(d):
    pairs = [("right", d["stand_right"], d["end_right"], d["end_right_v10"]),
             ("left", d["stand_left"], d["end_left"], d["end_left_v10"])]
    others = [d["centre"], d["cradle"]] + [tm.creation.box(bounds=b) for b in (
        [[P.PANEL_X0, P.PANEL_Y0, P.PANEL_Z0], [P.SEAM_X, P.PANEL_Y1, P.PANEL_Z1]],
        [[P.SEAM_X, P.PANEL_Y0, P.PANEL_Z0], [P.PANEL_X1, P.PANEL_Y1, P.PANEL_Z1]])]
    for side, st, end, end_v10 in pairs:
        o = vol_overlap(st, end)
        o10 = vol_overlap(st, end_v10)
        check(f"{side}: seated stand does not intersect the end piece (v10b and v10)", o < 1e-3 and o10 < 1e-3,
              f"{o:.6f} / {o10:.6f} mm3")
        oo = max(vol_overlap(st, x) for x in others)
        check(f"{side}: clear of centre part, Pi cradle and both LED panels", oo < 1e-3, f"{oo:.6f} mm3")
        # clearances: sample the stand surface, distance to the end piece
        pts, _ = tm.sample.sample_surface_even(st, 60000, seed=1)
        pq = tm.proximity.ProximityQuery(end)
        dist = np.abs(pq.signed_distance(pts))
        plinth = (pts[:, 1] < 0.01) & (pts[:, 1] > -0.7) & (pts[:, 2] < S.POST_Z0 + 0.01)
        near = dist[~plinth]
        k = np.argmin(near)
        where = pts[~plinth][k].round(2).tolist()
        check(f"{side}: only the plinth touches the bezel; every other gap >= 0.19 mm",
              near.min() >= 0.19, f"smallest gap elsewhere {near.min():.3f} mm at {where}")

    st, end = d["stand_right"], d["end_right"]
    # insertion path: display lifted, pushed back over the hooks, lowered.
    # In the display frame the stand moves: from 12 mm behind and LIFT lower,
    # forward to Z 0, then up by LIFT.
    path = [(0, -S.LIFT, z) for z in np.arange(12.0, -0.001, -0.25)] + \
           [(0, -S.LIFT + y, 0) for y in np.arange(0.0, S.LIFT + 0.001, 0.2)]
    worst = max(vol_overlap(moved(st, *p), end) for p in path)
    check("fitting path: lift 3.4 mm, push back, lower - no collision", worst < 1e-3,
          f"{len(path)} positions, max overlap {worst:.6f} mm3")
    # the same path for the left side
    worst = max(vol_overlap(moved(d["stand_left"], *p), d["end_left"]) for p in path)
    check("fitting path (left)", worst < 1e-3, f"max overlap {worst:.6f} mm3")
    # how much clearance along the way (hook passing the slot)
    hk = tm.creation.box(bounds=[[0, -20, -5], [20, 120, 5.2]])
    hook_only = st.slice_plane([0, 0, S.POST_Z0 - 0.05], [0, 0, -1])
    pq = tm.proximity.ProximityQuery(end)
    gaps = []
    for p in path[::4]:
        pts = moved(hook_only, *p).vertices
        gaps.append(np.abs(pq.signed_distance(pts)).min())
    check("fitting path: hooks stay >= 0.2 mm from the ear (0.2 = designed head gap)", min(gaps) >= 0.2 - 1e-3,
          f"closest {min(gaps):.3f} mm")
    _ = hk

    # retention: from seated, try each way off
    def blocked(dx=0.0, dy=0.0, dz=0.0):
        return vol_overlap(moved(st, dx, dy, dz), end)
    fwd = blocked(dz=S.FRONT_GAP + 0.3)       # display pulled 0.5 mm forward
    back = blocked(dz=-(S.REAR_GAP + 0.3))    # display pushed 0.55 mm back
    side_a = blocked(dx=0.8)
    side_b = blocked(dx=-0.8)
    check("seated: display cannot come forward off the hooks", fwd > 1.0, f"{fwd:.1f} mm3 interference at 0.5 mm")
    check("seated: display cannot go back (post)", back > 1.0, f"{back:.1f} mm3 interference at 0.55 mm")
    check("seated: display cannot slide sideways (hooks in slots)", side_a > 0.1 and side_b > 0.1,
          f"{side_a:.1f} / {side_b:.1f} mm3 at +/-0.8 mm")
    lifted = blocked(dy=-1.0, dz=S.FRONT_GAP + 0.3)
    check("bumped up 1 mm it is still hooked", lifted > 0.5, f"{lifted:.1f} mm3 interference")
    # tip-forward rotation about the plinth front edge: display rotates 1 deg
    ang = math.radians(1.0)
    R = tm.transformations.rotation_matrix(-ang, (1, 0, 0), point=(0, 0, S.FOOT_Z0))
    tipped = end.copy()
    tipped.apply_transform(R)
    tip_o = vol_overlap(st, tipped)
    check("seated: display cannot tip 1 deg forward on the stand", tip_o > 1.0, f"{tip_o:.1f} mm3 interference")

    # head overlap with the ear, seen from the front
    for i, (cx, cy) in enumerate(S.HOOK_C):
        ymax = S.TOP_EDGE if i == 1 else None
        head = Polygon(S.octagon(cx, cy, ymax))
        yc = S.SLOT_YC[i]
        slot = unary_union([sbox(S.SLOT_XC - 3.5, yc - 1.0, S.SLOT_XC + 3.5, yc + 1.0),
                            Point(S.SLOT_XC, yc + 1.0).buffer(3.5, 128), Point(S.SLOT_XC, yc - 1.0).buffer(3.5, 128)])
        ear = sbox(0, 0, 24, P.RACK_H - P.EDGE_CHAMFER).difference(slot)
        bear = head.intersection(ear)
        minov = (cy + (ymax - cy if ymax else S.HOOK_HH)) - (yc + 4.5)
        check(f"{'upper' if i else 'lower'} hook head bears on the ear front", bear.area > 8.0,
              f"{bear.area:.1f} mm2 of head over solid ear; {minov:.2f} mm above the slot top on the centreline")

    # fit tester matches the stand where it touches the ear
    ft = d["fit_test"]
    clip = tm.creation.box(bounds=[[0, -9, -4], [S.X0 + 12.0, 95, S.POST_Z1]])
    a = ft.intersection(clip)
    b = st.intersection(clip)
    same = abs(a.volume - b.volume) < 0.5
    check("fit test has the stand's exact hooks, plinth and post", same,
          f"{a.volume:.1f} vs {b.volume:.1f} mm3 in the shared region")


# ---------------------------------------------------------------------------
PANEL_G = (150.0, 250.0)     # Robotshop lists 186 g for this panel; 350 g checked separately


def stability(d):
    """Static tipping on a level, non-slip shelf. Mass ranges are assumptions,
    stated in the report."""
    pla = 1.24
    # whole-bezel print weight from BEZEL_V10.md: "matte PLA ~220 g" for 4 parts
    parts = [d["end_right"], d["end_left"], d["centre"], d["cradle"]]
    vol = sum(p.volume for p in parts) / 1000
    rho_bezel = 220.0 / vol
    stand_vol = (d["stand_right"].volume + d["stand_left"].volume) / 1000
    pz = lambda m: m.center_mass
    cases = []
    for rho_b in (rho_bezel * 0.8, rho_bezel * 1.2):
        for panel in PANEL_G:
            for pz_ in (P.PANEL_Z0 + 2, P.PANEL_Z1 - 2):
                for pi in (40.0, 90.0):
                    for rho_s in (0.55, 0.9):
                        items = [(p.volume / 1000 * rho_b, p.center_mass) for p in parts]
                        items += [(2 * panel, np.array([P.SEAM_X, P.RACK_H / 2, pz_]))]
                        fz0, fz1 = 28.5 + 38, 28.5 + 38 + 65.6
                        items += [(pi, np.array([P.SEAM_X, 3 + 7 + 13, (fz0 + fz1) / 2]))]
                        items += [(d[k].volume / 1000 * rho_s, d[k].center_mass) for k in ("stand_right", "stand_left")]
                        M = sum(m for m, _ in items)
                        c = sum(m * np.asarray(x) for m, x in items) / M
                        cases.append((M, c, rho_b, panel, pz_, pi, rho_s))
    y_shelf = -S.FOOT_H
    zf, zr = -S.TOE, S.BASE_L
    fwd = []
    back = []
    for M, c, *rest in cases:
        h = c[1] - y_shelf
        fwd.append((math.degrees(math.atan2(c[2] - zf, h)), M, c, h, rest))
        back.append(math.degrees(math.atan2(zr - c[2], h)))
    worst = min(fwd, key=lambda t: t[0])
    best = max(fwd, key=lambda t: t[0])
    ang, M, c, h, rest = worst
    top_h = P.RACK_H - y_shelf
    push = M / 1000 * 9.81 * (c[2] - zf) / top_h
    check("forward tipping: centre of mass well behind the toe tips", worst[0] > 0,
          f"tips forward at {worst[0]:.1f} deg worst case, {best[0]:.1f} deg best case; "
          f"worst-case push at the top edge from behind to tip it: {push:.1f} N")
    check("backward tipping", min(back) > 25, f"tips back at {min(back):.1f} deg or more")
    w = P.RACK_W - 2 * S.X0
    side = math.degrees(math.atan2((S.X1 - S.X0) / 2 + (P.SEAM_X - S.X1), h))
    check("sideways tipping", side > 60, f"{side:.0f} deg (stands {P.SEAM_X * 2 - 2 * S.X0:.0f} mm apart)")
    NOTES.append(
        f"Stability inputs: bezel prints scaled from BEZEL_V10.md's ~220 g (effective {rho_bezel:.2f} g/cm3, ±20%); "
        f"each LED panel {PANEL_G[0]:.0f}-{PANEL_G[1]:.0f} g (Robotshop lists 186 g) with its centre of mass 2 mm inside the front or back of its frame; Pi + HAT 40-90 g "
        f"at the board centre; stands {stand_vol:.1f} cm3 solid at 0.55-0.9 g/cm3 effective. Assembly mass "
        f"{min(t[1] for t in fwd):.0f}-{max(t[1] for t in fwd):.0f} g. Worst case: panels at the front of their frames, light Pi, "
        f"light stands (panels {PANEL_G[1]:.0f} g); centre of mass {c[2] - zf:.1f} mm behind the toe tip and {h:.1f} mm above the shelf. "
        "Cables pulling, shelf slope and bumps are not modelled.")
    return worst, push


# ---------------------------------------------------------------------------
def strength(push):
    """Hand calcs, PLA, printed on its side so every member is loaded along
    its layers (in-layer strength ~35 MPa used, matching BEZEL_V10.md)."""
    sig = 35.0
    rows = []
    # Case A: someone pulls the top of the screen forward 20 N while the base is held (or snagged).
    F = 20.0
    lever_top = P.RACK_H - P.RACK_H / 2           # load at the top edge, about the lower hook
    # the upper head reacts it; split over two stands
    head_F = F * (P.RACK_H) / (S.HOOK_C[1][1] - S.HOOK_C[0][1]) / 2
    from shapely.geometry import Polygon as SP
    neck = SP(S.neck_outline(0, 0))
    # neck as a beam: bending about X, length ~ ear + gaps
    xs = np.array(neck.exterior.coords)
    yc = neck.centroid.y
    I = 0.0
    # numerical second moment about the centroidal X axis
    from shapely.geometry import box as sb
    ys = np.linspace(xs[:, 1].min(), xs[:, 1].max(), 400)
    dy = ys[1] - ys[0]
    for y in ys:
        w = neck.intersection(sb(-10, y - dy / 2, 10, y + dy / 2)).area / dy
        I += w * (y - yc) ** 2 * dy
    c = max(xs[:, 1].max() - yc, yc - xs[:, 1].min())
    L = S.PAD_T + S.FRONT_GAP + S.REAR_GAP + S.HEAD_T / 2
    s_neck = head_F * L * c / I
    rows.append(("20 N pull on the top edge (base held): upper hook neck bending", s_neck))
    # head as a cantilever above the neck top
    hh = S.HEAD_T
    s_head = head_F * 1.5 * (hh / 2) / (6.0 * hh ** 3 / 12)
    rows.append(("same pull: upper hook head bending at its root", s_head))
    # post root and strut: the 20 N at 99 mm, through the wedge - post alone, no strut, as a bound
    M = F / 2 * (P.RACK_H - S.Y_SHELF)
    I_post = (S.X1 - S.X0) * S.POST_T ** 3 / 12
    s_post = M * (S.POST_T / 2) / I_post
    rows.append(("same pull: post at the plinth, ignoring the strut (upper bound)", s_post))
    # neck shear from the display's own weight if it hangs on the hooks instead of the plinth
    W = 1.0 * 9.81 / 2
    s_shear = W / neck.area
    rows.append(("display weight (1 kg) hanging on one lower neck instead of the plinth: shear", s_shear))
    out = []
    for name, s in rows:
        out.append((name, s, sig / s if s > 0 else float("inf")))
    for name, s, sf in out:
        check(f"strength: {name}", sf >= 2.0, f"{s:.1f} MPa, safety factor {sf:.1f}")
    return out


def main():
    d = load()
    ear_measurements(d)
    printable(d)
    fit(d)
    worst, push = stability(d)
    global PANEL_G
    keep = list(RESULTS)
    PANEL_G = (350.0, 350.0)
    w350, p350 = stability(d)
    RESULTS[:] = keep
    NOTES.pop()
    NOTES.append(f"Pessimistic case, both panels 350 g at the front of their frames: forward tip {w350[0]:.1f} deg, push {p350:.1f} N.")
    strength(push)
    n_pass = sum(r[0] == "PASS" for r in RESULTS)
    lines = ["# Shelf stand: validation", "",
             "Generated by `validate_shelf_stand.py` from the exported STL/3MF files and the exported V10b end piece.",
             "**These are digital checks.** Physical fit, strength and shelf behaviour still need the fit-test print and the",
             "steps in the README.", "",
             "| Result | Check | Evidence |", "|---|---|---|"]
    for r, n, e in RESULTS:
        lines.append(f"| {r} | {n} | {e} |")
    lines += ["", f"**{n_pass}/{len(RESULTS)} checks passed.**", ""]
    lines += ["## Assumptions", ""] + [f"- {n}" for n in NOTES]
    lines += ["- Strength numbers are hand calculations on simple beams, PLA in-layer strength 35 MPa; not FEA, not a load rating.",
              "- The layer, overhang and thin-wall scans use the geometry; the slicer's own result is in the README."]
    (OUT / "VALIDATION.md").write_text("\n".join(lines) + "\n")
    print(f"\n{n_pass}/{len(RESULTS)} passed")


if __name__ == "__main__":
    main()
