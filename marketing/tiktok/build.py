"""Compose the RackTicker TikTok (1080x1920, 30 fps) from captured panel frames.

    python -m marketing.tiktok.capture FRAMES_DIR       # real panel frames, 128x32
    python -m marketing.tiktok.build FRAMES_DIR OUT_DIR  # rackticker-tiktok.mp4, cover.png

Everything else is drawn here with Pillow: the cartoon rack, the cable spaghetti, the
2 a.m. face, captions. The soundtrack is synthesised (square-wave chiptune and
blips), so there is no licensed music in it. ffmpeg does the encoding.
"""
import math
import random
import subprocess
import sys
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
FONT_PATHS = ("/System/Library/Fonts/Supplemental/Arial Black.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
INK = (8, 10, 16)
WHITE, YELLOW, CYAN = (255, 255, 255), (255, 214, 0), (0, 205, 255)
GREEN, RED, ORANGE, BLUE = (40, 232, 110), (255, 58, 46), (255, 140, 20), (40, 120, 255)
CABLES = (RED, YELLOW, BLUE, GREEN, ORANGE, CYAN)
FRAMES = None   # set in main(): folder of captured clips


# --- helpers ------------------------------------------------------------------------------

@lru_cache(maxsize=None)
def font(size):
    for path in FONT_PATHS:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def ease_out(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def back_out(x):
    x = min(1.0, max(0.0, x))
    c = 1.9
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def noise(*keys):
    return random.Random(hash(keys)).random()


@lru_cache(maxsize=4096)
def clip_frame(name, index):
    files = sorted((FRAMES / name).glob("*.png"))
    return Image.open(files[max(0, min(index, len(files) - 1))]).convert("RGB")


def clip(name, t):
    return clip_frame(name, int(t * FPS))


@lru_cache(maxsize=8)
def led_mask(scale, tight=False):
    """Round LEDs with a dark gap, so an enlargement reads as a matrix, not pixel art."""
    cell = Image.new("L", (scale, scale), 0)
    pad = 0 if tight else max(1, scale // 6)
    ImageDraw.Draw(cell).ellipse((pad, pad, scale - pad - 1, scale - pad - 1), fill=255)
    mask = Image.new("L", (128 * scale, 32 * scale))
    for y in range(0, 32 * scale, scale):
        for x in range(0, 128 * scale, scale):
            mask.paste(cell, (x, y))
    return Image.merge("RGB", (mask, mask, mask))


def led(frame, scale, tight=False):
    """A 128x32 frame as a lit LED matrix: dots plus a soft glow. `tight` dots fill
    their cell, for a panel that is shrunk afterwards and would otherwise go dim."""
    big = frame.resize((128 * scale, 32 * scale), Image.Resampling.NEAREST)
    dots = ImageChops.multiply(big, led_mask(scale, tight))
    small = frame.resize((128 * 2, 32 * 2), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(1.6))
    glow = small.resize(big.size, Image.Resampling.BILINEAR)
    glow = Image.eval(glow, lambda v: int(v * .55))
    return ImageChops.add(dots, glow)


def panel_unit(frame, scale, ears=True, tight=False):
    """The panel as a rack-mount unit: matrix, bezel, rack ears with screws."""
    face = led(frame, scale, tight)
    if tight:
        face = ImageEnhance.Brightness(face).enhance(1.25)
    pad = max(6, scale * 2)
    ear = (scale * 9) if ears else 0
    w, h = face.width + pad * 2 + ear * 2, face.height + pad * 2
    unit = Image.new("RGBA", (w + 12, h + 12), (0, 0, 0, 0))
    d = ImageDraw.Draw(unit)
    r = max(6, scale * 2)
    d.rounded_rectangle((6, 6, w + 5, h + 5), r, fill=(30, 34, 44), outline=INK, width=max(4, scale))
    if ears:
        for x0 in (6, w + 5 - ear):
            d.rounded_rectangle((x0, 6, x0 + ear, h + 5), r, fill=(52, 58, 72), outline=INK, width=max(4, scale))
            cx = x0 + ear // 2
            for cy in (6 + h // 4, 6 + 3 * h // 4):
                s = max(4, scale + 2)
                d.ellipse((cx - s, cy - s, cx + s, cy + s), fill=(150, 160, 175), outline=INK, width=2)
                d.line((cx - s + 2, cy, cx + s - 2, cy), fill=INK, width=2)
    d.rectangle((6 + ear + pad - 2, 6 + pad - 2, 6 + ear + pad + face.width + 1, 6 + pad + face.height + 1), fill=INK)
    unit.paste(face, (6 + ear + pad, 6 + pad))
    return unit


def paste_center(img, layer, cx, cy):
    x, y = int(cx - layer.width / 2), int(cy - layer.height / 2)
    if layer.mode == "RGBA":
        img.paste(layer, (x, y), layer)
    else:
        img.paste(layer, (x, y))


# --- captions -------------------------------------------------------------------------------

def caption_layer(text, size, color=WHITE, accent=YELLOW, max_width=940, stroke=None):
    """Bold white words with a heavy outline; words in [brackets] in the accent colour."""
    f = font(size)
    stroke = stroke if stroke is not None else max(5, size // 9)
    words = []
    for raw in text.replace("\n", " \\n ").split(" "):
        if not raw:
            continue
        hot = raw.startswith("[") or raw.endswith("]")
        words.append((raw.strip("[]"), accent if hot else color))
    lines, current, width = [], [], 0
    space = f.getlength(" ")
    for word, c in words:
        if word == "\\n":
            lines.append(current)
            current, width = [], 0
            continue
        wl = f.getlength(word)
        if current and width + space + wl > max_width:
            lines.append(current)
            current, width = [], 0
        current.append((word, c, wl))
        width += (space if width else 0) + wl
    if current:
        lines.append(current)
    asc, desc = f.getmetrics()
    line_h = int((asc + desc) * 1.02)
    total_w = int(max(sum(w for _, _, w in line) + space * (len(line) - 1) for line in lines)) + stroke * 2 + 8
    layer = Image.new("RGBA", (total_w, line_h * len(lines) + stroke * 2 + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for row, line in enumerate(lines):
        lw = sum(w for _, _, w in line) + space * (len(line) - 1)
        x = (total_w - lw) / 2
        y = stroke + 4 + row * line_h
        for word, c, wl in line:
            d.text((x, y), word, font=f, fill=c, stroke_width=stroke, stroke_fill=INK)
            x += wl + space
    return layer


_captions = {}


def caption(img, text, cy, t_local, size=78, **kw):
    """A caption that pops in (0.18 s overshoot) centred on cy."""
    if t_local < 0:
        return
    key = (text, size, tuple(sorted(kw.items())))
    if key not in _captions:
        _captions[key] = caption_layer(text, size, **kw)
    layer = _captions[key]
    k = back_out(t_local / .22) if t_local < .22 else 1.0
    k = .6 + .4 * k
    if abs(k - 1) > .01:
        layer = layer.resize((max(1, int(layer.width * k)), max(1, int(layer.height * k))), Image.Resampling.BILINEAR)
    paste_center(img, layer, W / 2, cy)


# --- scenery --------------------------------------------------------------------------------

@lru_cache(maxsize=4)
def background(kind):
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    top, bottom = {"night": ((6, 10, 26), (18, 32, 58)), "alarm": ((50, 6, 4), (90, 14, 8)),
                   "feature": ((8, 14, 30), (10, 40, 60))}[kind]
    for y in range(H):
        k = y / H
        d.line((0, y, W, y), fill=tuple(int(a + (b - a) * k) for a, b in zip(top, bottom)))
    rng = random.Random(7)
    if kind != "alarm":
        for _ in range(70):     # dust in the LED light / stars through the window
            x, y = rng.randrange(W), rng.randrange(H)
            s = rng.choice((1, 1, 2, 3))
            c = rng.choice(((60, 90, 140), (40, 70, 110), (90, 120, 170)))
            d.ellipse((x - s, y - s, x + s, y + s), fill=c)
    if kind == "feature":       # a faint LED grid
        for x in range(0, W, 36):
            for y in range(0, H, 36):
                d.point((x, y), fill=(30, 60, 90))
    return img


def blink(i, t, rate=3.0):
    phase = noise("p", i) * 10
    speed = rate * (.4 + noise("r", i) * 1.6)
    return noise("b", i, int(t * speed + phase)) > .35


def bezier(p0, p1, p2, p3, steps=20):
    return [tuple((1 - s) ** 3 * a + 3 * (1 - s) ** 2 * s * b + 3 * (1 - s) * s * s * e + s ** 3 * f
                  for a, b, e, f in zip(p0, p1, p2, p3)) for s in (k / steps for k in range(steps + 1))]


def draw_cables(d, ports, t, bottom, width_px, u, edges):
    """Cable spaghetti: every switch port runs along under the switch, spills over the
    side of the rack and droops to the floor in loops. Never across the 2U slot."""
    for i, (x, y) in enumerate(ports):
        c = CABLES[i % len(CABLES)]
        side = -1 if x < (edges[0] + edges[1]) / 2 else 1
        edge = edges[0] if side < 0 else edges[1]
        sway = math.sin(t * 1.3 + i) * 8
        lane = y + u * (.32 + .05 * (i % 4))
        out_x = edge + side * (14 + 9 * (i % 5))
        top = bezier((x, y), (x, lane), (x + side * u * .4, lane), (out_x, lane + u * .05))
        floor_x = out_x + side * (30 + 120 * noise("fx", i)) + sway
        loop = u * (1 + 3 * noise("lp", i))
        drop = bezier((out_x, lane + u * .05), (out_x + side * loop, lane + u * 2),
                      (out_x - side * loop * .6 + sway, bottom - u * 2 * noise("d", i)), (floor_x, bottom + u * 3))
        pts = top + drop[1:]
        lw = max(4, int(width_px / 100))
        d.line(pts, fill=INK, width=lw + 6, joint="curve")
        d.line(pts, fill=c, width=lw, joint="curve")


def draw_rack(img, cx, top, width, t, panel=None, slot="empty", slide=1.0, cables=True):
    """A cartoon 10U rack. Units from the top: patch panel, switch, the 2U slot,
    two servers, a 2U NAS, a 2U UPS. Returns the 2U slot's box."""
    d = ImageDraw.Draw(img)
    u = width * 1.75 / 19
    rail = width * .07
    frame = width * .06
    x0, x1 = cx - width / 2 - frame, cx + width / 2 + frame
    bottom = top + frame * 2 + u * 10
    ow = max(5, int(width / 110))
    d.rounded_rectangle((x0, top, x1, bottom), int(frame * .7), fill=(26, 32, 48), outline=INK, width=ow)
    d.rectangle((cx - width / 2, top + frame, cx + width / 2, bottom - frame), fill=(12, 14, 22))
    for side in (-1, 1):                       # rails with square holes
        rx = cx + side * (width / 2 - rail / 2)
        d.rectangle((rx - rail / 2, top + frame, rx + rail / 2, bottom - frame), fill=(70, 78, 96), outline=INK,
                    width=max(2, ow // 2))
        for k in range(30):
            hy = top + frame + (k + .5) * u / 3
            s = rail * .14
            d.rectangle((rx - s, hy - s, rx + s, hy + s), fill=INK)
    ix0, ix1 = cx - width / 2 + rail * .4, cx + width / 2 - rail * .4
    ports, slot_box = [], None

    def unit_box(n, size=1):
        y = top + frame + n * u
        return ix0, y + u * .06, ix1, y + u * size - u * .06

    def face(box, color=(56, 62, 78)):
        d.rounded_rectangle(box, int(u * .12), fill=color, outline=INK, width=max(3, ow - 1))

    # 0: patch panel
    b = unit_box(0)
    face(b, (44, 48, 60))
    for k in range(16):
        px = b[0] + (b[2] - b[0]) * (.08 + .84 * k / 15)
        d.rectangle((px - u * .1, b[1] + u * .3, px + u * .1, b[3] - u * .3), fill=INK)
    # 1: switch with blinking port lights; cables come out of it
    b = unit_box(1)
    face(b, (36, 70, 120))
    for k in range(12):
        px = b[0] + (b[2] - b[0]) * (.12 + .76 * k / 11)
        py = (b[1] + b[3]) / 2 + u * .08
        d.rectangle((px - u * .12, py - u * .12, px + u * .12, py + u * .14), fill=INK)
        on = blink(k, t, 6)
        d.rectangle((px - u * .1, b[1] + u * .12, px - u * .02, b[1] + u * .2), fill=GREEN if on else (20, 60, 30))
        d.rectangle((px + u * .02, b[1] + u * .12, px + u * .1, b[1] + u * .2),
                    fill=ORANGE if blink(k + 50, t, 4) else (70, 40, 10))
        ports.append((px, py))
    # 2-3: the 2U slot
    b = unit_box(2, 2)
    slot_box = b
    if slot == "empty" or slot == "highlight":
        d.rectangle(b, fill=(6, 7, 12))
        if slot == "highlight" and int(t * 6) % 2 == 0:
            dash = max(10, int(u / 4))
            for k in range(int(b[0]), int(b[2]), dash * 2):
                d.line((k, b[1], min(k + dash, b[2]), b[1]), fill=YELLOW, width=ow)
                d.line((k, b[3], min(k + dash, b[2]), b[3]), fill=YELLOW, width=ow)
            for k in range(int(b[1]), int(b[3]), dash * 2):
                d.line((b[0], k, b[0], min(k + dash, b[3])), fill=YELLOW, width=ow)
                d.line((b[2], k, b[2], min(k + dash, b[3])), fill=YELLOW, width=ow)
            label = caption_layer("2U", int(u * .9), color=YELLOW, stroke=max(3, int(u / 16)))
            paste_center(img, label, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    # 4-5: servers
    for n in (4, 5):
        b = unit_box(n)
        face(b, (64, 70, 86))
        for k in range(8):
            px = b[0] + (b[2] - b[0]) * (.05 + .55 * k / 7)
            d.rectangle((px, b[1] + u * .18, px + (b[2] - b[0]) * .055, b[3] - u * .18), fill=(34, 38, 48),
                        outline=INK, width=2)
            on = blink(n * 20 + k, t, 8)
            d.ellipse((px + u * .06, b[1] + u * .24, px + u * .18, b[1] + u * .36), fill=GREEN if on else (20, 50, 26))
        for k, c in enumerate((BLUE, GREEN, RED if blink(n, t, 1.5) and n == 5 else (60, 20, 18))):
            px = b[2] - (b[2] - b[0]) * (.08 + .07 * k)
            d.ellipse((px - u * .1, (b[1] + b[3]) / 2 - u * .1, px + u * .1, (b[1] + b[3]) / 2 + u * .1), fill=c)
    # 6-7: NAS
    b = unit_box(6, 2)
    face(b, (48, 52, 66))
    for k in range(6):
        px = b[0] + (b[2] - b[0]) * (.06 + .7 * k / 5)
        bw = (b[2] - b[0]) * .1
        d.rounded_rectangle((px, b[1] + u * .2, px + bw, b[3] - u * .2), int(u * .08), fill=(30, 33, 42),
                            outline=INK, width=2)
        d.ellipse((px + bw * .35, b[3] - u * .55, px + bw * .65, b[3] - u * .55 + bw * .3),
                  fill=CYAN if blink(100 + k, t, 10) else (10, 50, 70))
    # 8-9: UPS
    b = unit_box(8, 2)
    face(b, (40, 44, 54))
    lx = b[0] + (b[2] - b[0]) * .66
    d.rounded_rectangle((lx, b[1] + u * .35, b[2] - (b[2] - b[0]) * .08, b[3] - u * .35), int(u * .1),
                        fill=(10, 40, 20), outline=INK, width=2)
    bars = 5 if int(t * 2) % 2 else 4
    for k in range(bars):
        bx = lx + u * .2 + k * u * .32
        d.rectangle((bx, b[1] + u * .6, bx + u * .2, b[3] - u * .6), fill=GREEN)
    for k in range(10):    # vents
        vx = b[0] + (b[2] - b[0]) * (.06 + .5 * k / 9)
        d.line((vx, b[1] + u * .4, vx, b[3] - u * .4), fill=INK, width=max(3, int(u / 18)))
    if panel is not None:
        scale = 5      # drawn crisp, then fitted to the slot
        unit = panel_unit(panel, scale, ears=True, tight=True)
        target_w = (slot_box[2] - slot_box[0]) + rail * .8
        unit = unit.resize((int(target_w), int(unit.height * target_w / unit.width)), Image.Resampling.LANCZOS)
        if unit.height > (slot_box[3] - slot_box[1]) * 1.05:
            k = (slot_box[3] - slot_box[1]) * 1.05 / unit.height
            unit = unit.resize((int(unit.width * k), int(unit.height * k)), Image.Resampling.LANCZOS)
        sx = (slot_box[0] + slot_box[2]) / 2 + (1 - slide) * W * 1.1
        paste_center(img, unit, sx, (slot_box[1] + slot_box[3]) / 2)
    if cables:
        draw_cables(d, ports, t, bottom, width, u, (x0, x1))
    return slot_box


def draw_face(img, cx, cy, r, look=(0.0, 0.0), t=0.0, tired=True, glow=CYAN):
    """The homelabber at 2 a.m., lit by the rack: big eyes, bags under them."""
    d = ImageDraw.Draw(img)
    ow = max(6, int(r / 22))
    d.ellipse((cx - r * 1.5, cy + r * .75, cx + r * 1.5, cy + r * 3.2), fill=(30, 70, 150), outline=INK, width=ow)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(214, 154, 96), outline=INK, width=ow)
    hair = [(cx - r * 1.02, cy - r * .1)]
    for k in range(9):
        a = math.pi + k * math.pi / 8
        rr = r * (1.18 if k % 2 else 1.0)
        hair.append((cx + math.cos(a) * rr, cy - r * .25 + math.sin(a) * rr * .95))
    hair.append((cx + r * 1.02, cy - r * .1))
    hair.append((cx + r * .7, cy - r * .45))
    hair.append((cx - r * .7, cy - r * .45))
    d.polygon(hair, fill=(60, 34, 16), outline=INK, width=ow)
    for side in (-1, 1):
        ex, ey, er = cx + side * r * .38, cy + r * .02, r * .3
        d.ellipse((ex - er, ey - er, ex + er, ey + er), fill=WHITE, outline=INK, width=ow)
        px, py = ex + look[0] * er * .45, ey + look[1] * er * .45
        pr = er * .5
        d.ellipse((px - pr, py - pr, px + pr, py + pr), fill=INK)
        gr = pr * .35      # the LEDs reflected in the eyes
        c = CABLES[int(t * 5 + side) % len(CABLES)]
        d.ellipse((px - pr * .5, py - pr * .55, px - pr * .5 + gr * 2, py - pr * .55 + gr * 2), fill=c)
        if tired:
            d.arc((ex - er * .9, ey + er * .6, ex + er * .9, ey + er * 1.5), 10, 170, fill=(120, 70, 40), width=ow)
            d.chord((ex - er * 1.05, ey - er * 1.05, ex + er * 1.05, ey + er * 1.05), 200, 340, fill=(190, 130, 80),
                    outline=INK, width=ow)       # heavy lids
    d.line((cx - r * .18, cy + r * .55, cx + r * .18, cy + r * .55), fill=INK, width=ow)


@lru_cache(maxsize=4)
def clock_face(text):
    from app.core.fonts import draw_text
    small = Image.new("RGB", (40, 9))
    draw_text(small, text, 0, 1, RED)
    big = small.resize((40 * 7, 9 * 7), Image.Resampling.NEAREST)
    mask = Image.new("L", (7, 7), 0)
    ImageDraw.Draw(mask).ellipse((1, 1, 5, 5), fill=255)
    tile = Image.new("L", big.size)
    for y in range(0, big.height, 7):
        for x in range(0, big.width, 7):
            tile.paste(mask, (x, y))
    return ImageChops.multiply(big, Image.merge("RGB", (tile, tile, tile)))


def bedside_clock(img, x, y, t):
    d = ImageDraw.Draw(img)
    face = clock_face("2:07" if int(t * 1.2) % 2 == 0 else "2 07")
    d.rounded_rectangle((x, y, x + face.width + 40, y + face.height + 40), 22, fill=(24, 26, 34), outline=INK, width=6)
    img.paste(face, (x + 20, y + 20))
    tag = caption_layer("AM", 30, color=RED, stroke=3)
    img.paste(tag, (x + face.width - 30, y + face.height + 6), tag)


def feature(img, clip_name, t_clip, cy=820, scale=7, shake=0.0, t=0.0, mood="tired"):
    """A screen up close, with our homelabber watching from the bottom of the frame."""
    look = (math.sin(t * 9) * .9, -.4) if mood == "panic" else (0, -.9)
    draw_face(img, W / 2, 1760 + (math.sin(t * 40) * 8 if mood == "panic" else 0), 230, look=look, t=t,
              tired=mood != "panic")
    unit = panel_unit(clip(clip_name, t_clip), scale, ears=False)
    dx = math.sin(shake * 90) * 14 * shake if shake else 0
    paste_center(img, unit, W / 2 + dx, cy)


# --- the timeline ---------------------------------------------------------------------------

SCENES = []


def scene(start, end):
    def wrap(fn):
        SCENES.append((start, end, fn))
        return fn
    return wrap


RACK_TOP, RACK_W = 600, 720


@scene(0.0, 3.2)
def cold_open(t, img):
    zoom = 1 + .04 * t
    draw_rack(img, W / 2, RACK_TOP - 20 * t, RACK_W * zoom, t)
    draw_face(img, W / 2, 1720, 230, look=(0, -.9), t=t)
    bedside_clock(img, 46, 1370, t)
    caption(img, "POV: it's [2 A.M.]", 250, t - .1, size=92)
    caption(img, "and you're staring at your rack again", 400, t - .7, size=66)


@scene(3.2, 5.9)
def blinking(t, img):
    z = 1 + 1.3 * ease_out(t / .7)
    w = RACK_W * z
    u = w * 1.75 / 19
    top = 760 - (w * .06 + u * 4.6)     # keep the servers about mid-screen as it zooms
    draw_rack(img, W / 2, top, w, t * 2.2 + 3)
    caption(img, "blink.", 230, t - .15, size=96)
    caption(img, "blink blink.", 360, t - .85, size=96)
    caption(img, "what does it [MEAN]", 1500, t - 1.6, size=96)


@scene(5.9, 8.4)
def question(t, img):
    draw_rack(img, W / 2, RACK_TOP, RACK_W, t + 5)
    rise = ease_out(t / .35)
    look = (math.sin(t * 7) * .9, -.5)
    draw_face(img, W / 2, 2100 - 520 * rise, 330, look=look, t=t)
    caption(img, "Do you spend too much time looking at your [rack?]", 330, t - .05, size=84)


@scene(8.4, 11.4)
def install(t, img):
    landed = 9.2 - 8.4
    shake = max(0.0, 1 - (t - landed) / .35) if t >= landed else 0
    dy = math.sin(t * 80) * 16 * shake
    slide = back_out((t - .45) / (landed - .45)) if t < landed else 1.0
    if t < .45:
        draw_rack(img, W / 2, RACK_TOP + dy, RACK_W, t + 8, slot="highlight")
    else:
        draw_rack(img, W / 2, RACK_TOP + dy, RACK_W, t + 8, panel=clip("message", max(0.0, t - landed + .4)),
                  slot="panel", slide=slide)
    if t < landed + .1:
        caption(img, "Give it something to [say.]", 330, t - .05, size=92)
    else:
        caption(img, "RackTicker", 280, t - landed - .1, size=124, color=YELLOW)
        caption(img, "(it will fit in 2U)", 430, t - landed - .45, size=62)


@scene(11.4, 14.6)
def stocks(t, img):
    feature(img, "finance", t + .2, t=t)
    caption(img, "A live [stock tape]", 470, t - .05, size=84)
    caption(img, "SLEEP is down 98%.\nRelatable.", 1170, t - .9, size=64)


@scene(14.6, 18.2)
def sportsbook(t, img):
    feature(img, "sportsbook", 4.1 + t, t=t)
    caption(img, "A Vegas [sportsbook]", 470, t - .05, size=84)
    caption(img, "It's always DNS (-9.5)", 1170, t - .9, size=64)


@scene(18.2, 20.6)
def network(t, img):
    feature(img, "network", t + .1, t=t)
    caption(img, "Your [network] at a glance", 470, t - .05, size=80)
    caption(img, "Ping, router, DNS, uptime.\nNo router login.", 1170, t - .6, size=60)


@scene(20.6, 24.2)
def outage(t, img):
    shake = max(0.0, 1 - t / .5)
    feature(img, "network_down", t, shake=shake, t=t, mood="panic")
    if t < 1.5:
        caption(img, "And when the internet [dies...]", 470, t - .05, size=84, accent=RED)
    else:
        caption(img, "...it tells you who to [blame.]", 470, t - 1.5, size=84, accent=RED)
    caption(img, "Win every \"is it the Wi-Fi?\" argument", 1180, t - 1.9, size=60)


@scene(24.2, 26.6)
def montage(t, img):
    shots = (("weather", "Weather."), ("flight", "Planes overhead."), ("town", "A tiny pixel town."))
    k = min(2, int(t / .8))
    name, words = shots[k]
    feature(img, name, t - k * .8 + (1.2 if name == "town" else .6), t=t)
    caption(img, words, 470, t - k * .8, size=88)


@scene(26.6, 30.0)
def end_card(t, img):
    draw_rack(img, W / 2, 640, 640, t + 20, panel=clip("message_end", t + .6), slot="panel", cables=True)
    caption(img, "Keep staring.", 250, t - .05, size=92)
    caption(img, "Now there's something to [see.]", 390, t - .45, size=60, max_width=1010)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 1330, W, H), fill=(6, 8, 16))
    caption(img, "RackTicker", 1440, t - .9, size=118, color=YELLOW)
    caption(img, "Rack enhancement that fits in [2U.]", 1560, t - 1.2, size=44, stroke=5, max_width=1000)
    caption(img, "Open source · Raspberry Pi · 128×32 LEDs", 1640, t - 1.4, size=36, stroke=4)
    caption(img, "github.com/costamesatechsolutions/rackticker", 1700, t - 1.5, size=36, color=CYAN, stroke=4)
    caption(img, "By Pine Heights Ventures LLC dba Costa Mesa Tech Solutions", 1770, t - 1.6, size=26, stroke=3,
            color=(180, 190, 205))


DURATION = SCENES[-1][1]


def cover():
    """The thumbnail: the question, the rack with the panel in it, the 2 a.m. face."""
    img = background("night").copy()
    draw_rack(img, W / 2, 560, 720, 2.0, panel=clip("message", 3.6), slot="panel")
    draw_face(img, W / 2, 1700, 260, look=(0, -.9), t=1.0)
    caption(img, "Do you spend too much time looking at your [rack?]", 300, 1.0, size=86)
    return img


def render(time_s):
    for start, end, fn in SCENES:
        if start <= time_s < end or (fn is SCENES[-1][2] and time_s >= start):
            kind = {"outage": "alarm"}.get(fn.__name__, "feature" if fn.__name__ in
                                           ("stocks", "sportsbook", "network", "montage") else "night")
            img = background(kind).copy()
            if fn.__name__ == "outage" and int((time_s - start) * 4) % 2 == 1:
                img = background("night").copy()
            fn(time_s - start, img)
            return img
    raise ValueError(time_s)


# --- sound ----------------------------------------------------------------------------------

RATE = 44100


def tone(freq, seconds, volume=.2, shape="square", decay=6.0):
    n = int(RATE * seconds)
    t = np.arange(n) / RATE
    if shape == "square":
        wave_ = np.sign(np.sin(2 * np.pi * freq * t))
    elif shape == "noise":
        wave_ = np.random.default_rng(int(freq)).uniform(-1, 1, n)
    else:
        wave_ = np.sin(2 * np.pi * freq * t)
    return wave_ * volume * np.exp(-t * decay)


def soundtrack(path):
    """An original chiptune loop with blips on the beats that matter."""
    out = np.zeros(int(RATE * (DURATION + .5)))

    def put(sample, at):
        i = int(at * RATE)
        out[i:i + len(sample)] += sample[:max(0, len(out) - i)]
    bpm = 120
    beat = 60 / bpm
    bass = [55, 55, 65.4, 49]       # A, A, C, G: a little sneaky at night
    arp = [440, 523.3, 659.3, 523.3]
    for k in range(int(DURATION / beat)):
        at = k * beat
        quiet = at < 8.4            # the 2 a.m. part is hushed; the band kicks in with the panel
        put(tone(60, .18, .5 if not quiet else .25, "sine", 18), at)                        # kick
        put(tone(bass[(k // 4) % 4], beat * .9, .06 if quiet else .1, "square", 3), at)
        if not quiet:
            for s in range(2):
                put(tone(arp[(k * 2 + s) % 4] * (2 if k % 8 >= 4 else 1), beat * .45, .035, "square", 9),
                    at + s * beat / 2)
            if k % 2 == 1:
                put(tone(1, .08, .12, "noise", 40), at)                                     # hat
    for at in (3.35, 4.05, 4.15):                                                            # blinks
        put(tone(1760, .07, .12, "square", 30), at)
    put(tone(80, .5, .5, "sine", 7), 9.2)                                                    # clunk in 2U
    put(tone(1, .2, .25, "noise", 18), 9.2)
    for k in range(8):                                                                       # outage alarm
        put(tone(880 if k % 2 == 0 else 660, .22, .14, "square", 2), 20.6 + k * .25)
    out = np.clip(out, -1, 1)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((out * 32000).astype(np.int16).tobytes())


# --- main -----------------------------------------------------------------------------------

def main():
    global FRAMES
    FRAMES, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    audio = out / "soundtrack.wav"
    soundtrack(audio)
    video = out / "rackticker-tiktok.mp4"
    encoder = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-i", str(audio), "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(video)],
        stdin=subprocess.PIPE)
    total = int(DURATION * FPS)
    for i in range(total):
        img = render(i / FPS)
        encoder.stdin.write(img.tobytes())
        if i % 150 == 0:
            print(f"frame {i}/{total}")
    encoder.stdin.close()
    encoder.wait()
    cover().save(out / "cover.png")
    print(f"{video} · {DURATION:.1f}s")


if __name__ == "__main__":
    main()
