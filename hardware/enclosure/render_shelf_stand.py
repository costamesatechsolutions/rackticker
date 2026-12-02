#!/usr/bin/env python3
"""Renders for the shelf stand, from the exported meshes (not the CAD model).

  shelf-stand/render/side-section.png   cut through the hooks
  shelf-stand/render/front.png          what you see from the sofa
  shelf-stand/render/rear-iso.png       how it goes together
  shelf-stand/render/print-plate.png    both stands on the A1 mini bed
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import trimesh as tm
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from shapely.geometry import Polygon

import rackticker_v10_params as P

HERE = Path(__file__).resolve().parent
OUT = HERE / "shelf-stand"
V10 = HERE / "v10"
FOOT_H = 10.0

BEZEL = "#2f3640"
STAND = "#1f6fb2"
PANEL = "#0b1a1f"


def load_assembly():
    right_end = tm.load(V10 / "stl" / "rackticker-face-end-v10b.stl")   # print pose == assembly frame
    left_end = right_end.copy()
    left_end.apply_transform(tm.transformations.reflection_matrix((P.SEAM_X, 0, 0), (1, 0, 0)))
    left_end.invert()
    centre = tm.load(V10 / "assembly-stl" / "rackticker-face-centre-v10-assembly.stl")
    cradle = tm.load(V10 / "assembly-stl" / "rackticker-pi-cradle-v10-assembly.stl")
    sr = tm.load(OUT / "assembly-stl" / "rackticker-shelf-stand-right-assembly.stl")
    sl = tm.load(OUT / "assembly-stl" / "rackticker-shelf-stand-left-assembly.stl")
    panels = [tm.creation.box(bounds=[[P.PANEL_X0, P.PANEL_Y0, P.PANEL_Z0], [P.SEAM_X - 0.1, P.PANEL_Y1, P.PANEL_Z1]]),
              tm.creation.box(bounds=[[P.SEAM_X + 0.1, P.PANEL_Y0, P.PANEL_Z0], [P.PANEL_X1, P.PANEL_Y1, P.PANEL_Z1]])]
    return dict(right_end=right_end, left_end=left_end, centre=centre, cradle=cradle,
                stand_r=sr, stand_l=sl, panels=panels)


def section(mesh, x):
    """Cross-section at X = x as shapely polygons in (Z, Y), holes kept."""
    s = mesh.section(plane_origin=[x, 0, 0], plane_normal=[1, 0, 0])
    if s is None:
        return []
    # project onto (Z, Y) by hand so the axes are known
    from shapely.geometry import Polygon as SP
    from shapely.ops import unary_union
    rings = [SP(ent[:, [2, 1]]) for ent in s.discrete if len(ent) > 3]
    rings = [r.buffer(0) for r in rings if r.area > 1e-6]
    rings.sort(key=lambda r: -r.area)
    out = []
    for r in rings:                       # even-odd: a ring inside another is a hole
        depth = sum(1 for o in rings if o is not r and o.area > r.area and o.contains(r.representative_point()))
        if depth % 2 == 0:
            holes = [h for h in rings if h is not r and h.area < r.area and r.contains(h.representative_point())
                     and sum(1 for o in rings if o is not h and o.area > h.area and o.contains(h.representative_point())) == depth + 1]
            poly = r
            for h in holes:
                poly = poly.difference(h)
            out.append(poly)
    return out


def fill(ax, poly, dy, **kw):
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as MPath
    geoms = getattr(poly, "geoms", [poly])
    for g in geoms:
        verts, codes = [], []
        for ring in [g.exterior] + list(g.interiors):
            c = np.asarray(ring.coords)
            verts += [(z, y + dy) for z, y in c]
            codes += [MPath.MOVETO] + [MPath.LINETO] * (len(c) - 2) + [MPath.CLOSEPOLY]
        ax.add_patch(PathPatch(MPath(verts, codes), **kw))
        kw.pop("label", None)


def side_section(a):
    fig, ax = plt.subplots(figsize=(11, 8.5), dpi=150)
    x = P.RACK_HOLE_DX
    for mesh, col, lab in ((a["right_end"], BEZEL, "your printed end piece (unchanged)"),
                           (a["stand_r"], STAND, "shelf stand")):
        first = True
        for poly in section(mesh, x):
            fill(ax, poly, FOOT_H, fc=col, alpha=0.9, lw=0.6, ec="k", label=lab if first else None)
            first = False
    # cradle silhouette (it's at the centre of the bezel, shown for depth)
    cb = a["cradle"].bounds
    ax.add_patch(plt.Rectangle((cb[0][2], cb[0][1] + FOOT_H), cb[1][2] - cb[0][2], cb[1][1] - cb[0][1],
                               fc="none", ec="#888", ls=":", lw=1.2, label="Pi cradle at the centre (depth only)"))
    ax.axhline(0, color="#555", lw=1.5)
    ax.text(150, -4, "shelf", color="#555", fontsize=9, ha="right")
    ax.axvline(0, color="#999", lw=0.8, ls="--")
    ax.annotate("hook heads sit in the rack-screw\nslots, 2.7 mm proud of the face",
                xy=(-2.7, 98), xytext=(22, 104), fontsize=9,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.annotate("lower hook head", xy=(-2.7, 21), xytext=(25, 36), fontsize=9,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.annotate("low toe: 22 mm in front,\n9 mm tall at the face, 3 mm at the tip", xy=(-12, 4), xytext=(-28, -7),
                fontsize=9, arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.annotate("plinth carries the weight", xy=(3, 7), xytext=(25, 22),
                fontsize=9, arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.annotate("post behind the ear", xy=(9, 60), xytext=(40, 70), fontsize=9,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.annotate("diagonal strut", xy=(52, 40), xytext=(85, 75), fontsize=9,
                arrowprops=dict(arrowstyle="->", lw=0.8))
    ax.set_aspect("equal")
    ax.set_xlim(-30, 150)
    ax.set_ylim(-12, 112)
    ax.set_xlabel("depth behind the screen face (mm)")
    ax.set_ylabel("height above the shelf (mm)")
    ax.set_title("Section through the rack slots (X = 8.75 mm)")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(OUT / "render" / "side-section.png")
    plt.close(fig)


def _polydata(mesh):
    import vtk
    from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
    pts = vtk.vtkPoints()
    pts.SetData(numpy_to_vtk(np.ascontiguousarray(mesh.vertices, dtype=np.float64), deep=True))
    f = np.hstack([np.full((len(mesh.faces), 1), 3), mesh.faces]).astype(np.int64).ravel()
    cells = vtk.vtkCellArray()
    cells.SetCells(len(mesh.faces), numpy_to_vtkIdTypeArray(f, deep=True))
    pd = vtk.vtkPolyData()
    pd.SetPoints(pts)
    pd.SetPolys(cells)
    return pd


def view(a, fname, pos, focal, title, size=(1800, 900), parallel=None, extra=()):
    """Offscreen VTK render. Assembly coordinates, shelf at Y = -FOOT_H."""
    import vtk
    ren = vtk.vtkRenderer()
    ren.SetBackground(0.965, 0.97, 0.98)
    items = [(a["right_end"], BEZEL), (a["left_end"], BEZEL), (a["centre"], BEZEL),
             (a["cradle"], "#3c6e5a"), (a["stand_r"], STAND), (a["stand_l"], STAND)]
    items += [(p, PANEL) for p in a["panels"]] + list(extra)
    shelf = tm.creation.box(bounds=[[-60, -FOOT_H - 18, -40], [545, -FOOT_H, 200]])
    items.append((shelf, "#d8c7aa"))
    for mesh, col in items:
        m = mesh.copy()
        if m is not shelf:
            m.apply_translation((0, 0, 0))
        pd = _polydata(m)
        normals = vtk.vtkPolyDataNormals()
        normals.SetInputData(pd)
        normals.SetFeatureAngle(35)
        normals.SplittingOn()
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(normals.GetOutputPort())
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        actor.GetProperty().SetColor(*matplotlib.colors.to_rgb(col))
        actor.GetProperty().SetSpecular(0.15)
        actor.GetProperty().SetDiffuse(0.85)
        actor.GetProperty().SetAmbient(0.18)
        ren.AddActor(actor)
    cam = ren.GetActiveCamera()
    cam.SetPosition(*pos)
    cam.SetFocalPoint(*focal)
    cam.SetViewUp(0, 1, 0)
    if parallel:
        cam.ParallelProjectionOn()
        cam.SetParallelScale(parallel)
    else:
        cam.SetViewAngle(24)
    ren.ResetCameraClippingRange()
    light = vtk.vtkLight()
    light.SetLightTypeToCameraLight()
    light.SetPosition(0.4, 1.0, 1.0)
    light.SetIntensity(0.55)
    ren.AddLight(light)
    head = vtk.vtkLight()
    head.SetPosition(150, 600, -500)
    head.SetFocalPoint(241, 0, 60)
    head.SetIntensity(0.6)
    ren.AddLight(head)
    txt = vtk.vtkTextActor()
    txt.SetInput(title)
    txt.GetTextProperty().SetFontSize(30)
    txt.GetTextProperty().SetColor(0.1, 0.15, 0.25)
    txt.SetPosition(30, size[1] - 55)
    ren.AddActor2D(txt)
    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetMultiSamples(8)
    win.AddRenderer(ren)
    win.SetSize(*size)
    win.Render()
    w2i = vtk.vtkWindowToImageFilter()
    w2i.SetInput(win)
    w2i.Update()
    wr = vtk.vtkPNGWriter()
    wr.SetFileName(str(OUT / "render" / fname))
    wr.SetInputConnection(w2i.GetOutputPort())
    wr.Write()


def plate():
    import zipfile, io
    scene = tm.load(OUT / "3mf" / "rackticker-shelf-stand-pair-plate.3mf")
    fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
    ax.add_patch(plt.Rectangle((0, 0), P.BED_X, P.BED_Y, fc="#eee", ec="k"))
    for name, g in scene.dump(concatenate=False) if False else [(n, scene.geometry[n]) for n in scene.geometry]:
        g2 = g.copy()
        tr = scene.graph.get(name)[0] if name in scene.graph.nodes else np.eye(4)
        g2.apply_transform(tr)
        sec = g2.section(plane_origin=[0, 0, 0.1], plane_normal=[0, 0, 1])
        for ent in sec.discrete:
            ax.fill(ent[:, 0], ent[:, 1], color=STAND, alpha=0.85)
        c = g2.bounds.mean(axis=0)
        ax.text(c[0], c[1], name.replace("shelf-stand-", ""), ha="center", va="center", color="w", fontsize=9)
    ax.set_xlim(-5, 185)
    ax.set_ylim(-5, 185)
    ax.set_aspect("equal")
    ax.set_title("Both stands, one A1 mini plate (first layer)")
    fig.tight_layout()
    fig.savefig(OUT / "render" / "print-plate.png")
    plt.close(fig)


def main():
    (OUT / "render").mkdir(parents=True, exist_ok=True)
    a = load_assembly()
    side_section(a)
    c = (241.3, 40, 40)
    view(a, "front.png", pos=(241.3, 70, -1400), focal=(241.3, 40, 0),
         title="From the front: four hook heads in the rack slots and a low toe under each end",
         parallel=140)
    view(a, "front-low-angle.png", pos=(-180, 160, -900), focal=c,
         title="Front three-quarter view")
    view(a, "rear-iso.png", pos=(760, 420, 900), focal=c,
         title="From behind: plinth, post and strut on each rack ear")
    view(a, "end-closeup.png", pos=(-170, 140, 260), focal=(15, 35, 30),
         title="End close-up from behind", size=(1400, 1100))
    view(a, "front-closeup.png", pos=(-120, 90, -260), focal=(20, 35, 0),
         title="End close-up from the front", size=(1400, 1100))
    plate()
    print("renders written to", OUT / "render")


if __name__ == "__main__":
    main()
