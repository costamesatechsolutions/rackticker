# RackTicker shelf stand

Two side stands that let the V10 RackTicker stand upright on a shelf, with no rack.
**Your printed end pieces stay as they are.** The stands hook into the ear holes
that rack screws normally use. No screws, glue, magnets or clips.

![front](render/front.png)

- **Front:** you see four small hook heads where rack screws would go, and a
  low toe under each end. Each toe is as wide as the ear (18 mm), reaches 22 mm
  in front of the screen, and slopes from 9 mm tall at the face down to 3 mm at
  the tip. The toes are what keep it from tipping forward.
- **Behind:** each stand is a triangle: a post behind the ear, a base on the
  shelf and a diagonal strut. It reaches 62 mm behind the screen face. The Pi
  cradle already reaches 140 mm back, so the stands don't make it any deeper.
- **Shelf footprint:** 483 mm (19 in) wide and about 162 mm deep (22 mm of toe in front
  of the screen plus the cradle behind it). Leave some room behind for the power
  cable.
- **Parts:** 2 stands (a left and a right, mirror images) on one A1 mini plate,
  plus one fit-test piece.

![rear](render/rear-iso.png)
![section](render/side-section.png)

## Before printing the stands: print the fit test

`stl/rackticker-shelf-stand-fit-test.stl` is the right-hand stand with its base
cut off. It has the stand's exact hooks, plinth, toe and post, full height.

1. Print it with the settings below. It takes well under an hour.
2. Hold one of your end pieces upright, as it sits in the bezel on the
   **right-hand end as you face the screen**. Your two end pieces are the same
   print, so either one works.
3. Put the end piece on the plinth about 3–4 mm high, slide it back over both
   hooks until the ear touches the post, then lower it onto the plinth.
4. Check:
   - both hooks pass through their slots **without forcing**
   - the ear sits flat on the plinth and both hook heads are in front of the
     ear, not in the holes
   - with the piece seated, it can't be pulled forward off the hooks, and it
     rocks forward/back less than about 0.5 mm
   - lifting about 3.5 mm and pulling forward releases it
5. If a hook binds, check for elephant's foot or a seam blob on the hook's
   flat side (the side that was on the bed) and scrape it off. Don't scale the
   part.

The fit test only tells you the fit is right. It doesn't stand on its own, and
it doesn't tell you anything about strength or stability.

## Print

| File | Qty | Notes |
|---|---:|---|
| `3mf/rackticker-shelf-stand-pair-plate.3mf` | 1 plate | both stands, already laid out |
| `stl/rackticker-shelf-stand-right.stl` / `-left.stl` | 1 each | same parts as separate files |
| `stl/rackticker-shelf-stand-fit-test.stl` | 1 | print this first |

Every file is already lying on its outer side face. **Don't rotate or
auto-orient.** In that orientation the hooks, post, base and strut are all drawn
within each layer, so no load runs across the layer lines, and nothing needs
support.

- **Material:** matte black PLA, to match the bezel. Use PETG if the shelf gets
  warm (right above an amplifier or console).
- 0.4 mm nozzle, 0.20 mm layers
- 4 walls, 5 top / 4 bottom layers, 20 % gyroid infill
- **Supports off.** No brim is needed: each part has about 1,900 mm² on the bed.
- Elephant's-foot compensation on (the default). The hooks' flat sides are on
  the bed, and the slot gives only 0.5 mm of side clearance.
- Seam: rear or aligned

**Estimates, not slicer output:** the Bambu Studio command line crashed on this
setup, so these numbers come from the solid volume (33.4 cm³ per stand, 13.2 cm³
for the fit test), not from a slice. Expect roughly 25–35 g and 2–2.5 h per
stand (about 4–5 h for the plate), and about 10–12 g and 40–60 min for the fit
test. Slice it yourself to get real numbers.

## Fit the stands

1. Build the display exactly as in [BEZEL_V10.md](../BEZEL_V10.md): end pieces,
   centre piece, Pi cradle, panels, the 8 M3 screws. The stand doesn't replace
   any of that.
2. Stand both stands on the shelf, about the display's width apart. Toes go to
   the front and struts to the back.
3. Lift the display a few mm above the plinths, line the four rack slots up with
   the four hooks, slide it straight back until both ears touch the posts, then
   lower it. It drops about 3.4 mm and rests on the plinths.
4. Check from the front that all four hook heads sit in front of the ear and the
   ears sit flat on both plinths.

**To remove or move it:** lift the whole thing by the **stands**, not by the
screen. If you lift the screen by itself 3.4 mm, the stands come off the hooks.
That's what lets it come apart without tools.

## What it does and doesn't do

Checked digitally on the exported files (`validate_shelf_stand.py`,
[VALIDATION.md](VALIDATION.md), 53/53):

- The rack slots, ear thickness and the empty space behind the ear were measured
  on the exported V10b end-piece STL. Every run re-measures them.
- Seated, the stand doesn't intersect either end piece (V10b or the earlier V10),
  the centre piece, the Pi cradle or the panels. Only the plinth touches the
  bezel. Every other gap is at least 0.2 mm.
- The fitting motion (lift, slide back, lower) was stepped through in 67
  positions with zero collision, on both sides.
- Once seated, the display can't come forward, go back, slide sideways or tip
  1° on the stand. It stays hooked if it gets bumped up 1 mm.
- Each STL is one watertight solid and fits the A1 mini. The pair fits on one
  plate. No surface overhangs past 45°, and no layer has a floating island.
  Behind the ear, no wall is thinner than 2.4 mm.

**Tipping (estimate).** All of the display's weight sits right at the screen.
The 22 mm toes in front and the 62 mm base behind are sized so forward and
backward are about equally stable:

| | Result |
|---|---|
| Tilt before it tips forward | about 35–46° (panels 150–250 g each; Robotshop lists 186 g); 34° if they were 350 g |
| Tilt before it tips backward | 35° or more |
| Sideways | 77° |
| Horizontal push at the top edge that tips it | about 3 N in the worst case |

For comparison, the version without toes tipped forward at 15° and about 1 N.
It has to lean about a third of the way to horizontal before it goes over, so a
knock or a cable tug just rocks it and it settles back. The whole unit is light
(roughly 0.55–0.9 kg), though, so a deliberate shove at the top will still push
it over. If it lives somewhere a pet or child could reach, put a pea of museum
putty under each toe and heel. That needs no change to the design.

**Strength (hand calculations, PLA):** a 20 N pull on the top edge while the
base is held gives safety factors of 4.1 for the upper hook neck, 12.5 for the
hook head and 6.7 for the post. That counts the post alone and ignores the strut,
so the real frame is stronger. These are beam calculations, not a test.

**Not verified:** fit on your actual printed end pieces (that's what the fit
test is for), slicer time and weight, and how it behaves on your shelf.

## Regenerate

Run these from `hardware/enclosure/`, in the CAD environment from
`requirements-cad.txt`:

```sh
python build_shelf_stand.py      # STL, 3MF, STEP, assembly STL
python validate_shelf_stand.py   # writes shelf-stand/VALIDATION.md
python render_shelf_stand.py     # renders (needs vtk, which comes with cadquery)
```

To change the shelf height, the head gap or the hook clearance, edit the
parameters at the top of `build_shelf_stand.py` (`FOOT_H`, `FRONT_GAP`,
`REAR_GAP`, `HOOK_HW`, `HOOK_HH`). Then rebuild, re-validate and reprint the fit
test.
