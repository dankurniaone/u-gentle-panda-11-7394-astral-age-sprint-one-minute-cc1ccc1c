#!/usr/bin/env python3
"""Astral Age Sprint: One Minute of Star Magic.

Builds video.mp4 (60 s, 1080x1920, H.264 + original synth-pad audio) and
keyframes.jpg (the 8-still sheet the judge sees) from fully procedural,
original art. No borrowed footage, art, music or characters: every pixel
and every note is generated here by this program.

Run:  python3 make_video.py
Needs: ffmpeg + ffprobe on PATH, PIL, numpy (render machine only).
"""
import math
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 720, 1280            # render size; ffmpeg upscales to 1080x1920
FPS = 24
SCENE_LEN = 7.5             # seconds per scene
N_SCENES = 8
DUR = SCENE_LEN * N_SCENES  # 60 seconds
OW, OH = int(W * 1.2), int(H * 1.2)   # overscan room for push-in / pan


# ---------------------------------------------------------------- helpers
def value_noise(h, w, rng, octaves=4):
    """Smooth multi-octave value noise in [0, 1]."""
    base = np.zeros((h, w), dtype=np.float32)
    amp, total = 1.0, 0.0
    for o in range(octaves):
        gh, gw = max(2, h // (6 * 2 ** o)), max(2, w // (6 * 2 ** o))
        g = rng.random((gh, gw)).astype(np.float32)
        im = Image.fromarray((g * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
        base += (np.asarray(im, dtype=np.float32) / 255.0) * amp
        total += amp
        amp *= 0.5
    return base / total


def palette_map(v, stops):
    """Map a [0,1] float array through a colour gradient. stops: [(pos, rgb)]."""
    pos = np.array([s[0] for s in stops], dtype=np.float32)
    out = np.zeros(v.shape + (3,), dtype=np.float32)
    for c in range(3):
        ch = np.array([s[1][c] for s in stops], dtype=np.float32)
        out[..., c] = np.interp(v, pos, ch)
    return np.clip(out, 0, 255).astype(np.uint8)


def radial_glow(shape, cx, cy, rx, ry, color, peak=1.0):
    """Soft elliptical glow, returns an RGB float array."""
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2)
    g = np.clip(1.0 - d, 0.0, 1.0) ** 2 * peak
    return g[..., None] * np.array(color, dtype=np.float32)


def screen(a, b):
    """Screen blend of two uint8 RGB arrays."""
    return (255 - (255 - a.astype(np.float32)) * (255 - b.astype(np.float32)) / 255.0)


def add_glow(img, radius=6, strength=1.0):
    """Add a blurred copy of the image onto itself (bloom)."""
    glow = img.filter(ImageFilter.GaussianBlur(radius))
    arr = np.asarray(img).astype(np.float32)
    g = np.asarray(glow).astype(np.float32)
    out = np.clip(arr + g * 0.35 * strength, 0, 255).astype(np.uint8)
    return Image.fromarray(out)


def nebula(seed, stops, glow_xy, glow_color, glow_peak=0.9, dark=0.55):
    """A nebula sky, overscan size, as a PIL RGB image."""
    rng = np.random.default_rng(seed)
    n1 = value_noise(OH, OW, rng, octaves=3)
    n2 = value_noise(OH, OW, rng, octaves=2)
    v = np.clip(0.65 * n1 + 0.35 * np.abs(n2 - 0.5) * 2.0, 0, 1)
    v = np.clip(v * 1.15 - 0.05, 0, 1)
    arr = palette_map(v, stops).astype(np.float32)
    cx, cy = glow_xy[0] * OW, glow_xy[1] * OH
    arr += radial_glow((OH, OW), cx, cy, OW * 0.55, OH * 0.42, glow_color, glow_peak)
    arr *= dark + 0.45 * np.clip(v[..., None], 0, 1)
    # vignette: darken the corners so the centre reads
    yy, xx = np.mgrid[0:OH, 0:OW].astype(np.float32)
    d = np.sqrt(((xx - OW / 2) / (OW * 0.62)) ** 2 + ((yy - OH / 2) / (OH * 0.62)) ** 2)
    arr *= np.clip(1.15 - 0.45 * d, 0.55, 1.0)[..., None]
    # soft airbrush finish: blur away the gritty high-frequency noise
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(3))


def star_layers(seed, count=260):
    """Three transparent star layers with different brightnesses (twinkle)."""
    rng = np.random.default_rng(seed)
    layers = []
    for li in range(3):
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dr = ImageDraw.Draw(lay)
        n = count // (li + 1)
        for _ in range(n):
            x = rng.uniform(0, W)
            y = rng.uniform(0, H * 0.92)
            r = rng.uniform(0.6, 2.2 - li * 0.4)
            b = int(rng.uniform(140, 255))
            tint = tuple(int(v) for v in rng.choice(
                [(255, 255, 255), (200, 230, 255), (255, 220, 240)]))
            dr.ellipse([x - r, y - r, x + r, y + r], fill=tint + (b,))
            if r > 1.6:  # cross sparkle on the bright ones
                dr.line([x - r * 3, y, x + r * 3, y], fill=tint + (b // 2,), width=1)
                dr.line([x, y - r * 3, x, y + r * 3], fill=tint + (b // 2,), width=1)
        layers.append(lay)
    return layers


def traveller_sprite(scale=1.0):
    """Lyra, the hooded traveller: a dark violet cloak silhouette with a
    cyan rim light on one side, pink on the other, and a glowing gold
    crescent circlet above the hood. Returns an RGBA image."""
    sw, sh = int(300 * scale), int(620 * scale)
    spr = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    dr = ImageDraw.Draw(spr)
    u = sw / 300.0
    cloak = [(136 * u, 26 * u), (164 * u, 26 * u), (180 * u, 66 * u),
             (198 * u, 118 * u), (218 * u, 168 * u), (230 * u, 260 * u),
             (242 * u, 420 * u), (260 * u, 560 * u), (272 * u, 600 * u),
             (28 * u, 600 * u), (40 * u, 560 * u), (58 * u, 420 * u),
             (70 * u, 260 * u), (82 * u, 168 * u), (102 * u, 118 * u),
             (120 * u, 66 * u)]
    dr.polygon(cloak, fill=(16, 7, 34, 255))
    # face shadow inside the hood
    dr.ellipse([126 * u, 48 * u, 174 * u, 106 * u], fill=(4, 2, 10, 255))
    # hood fold lines, faint
    dr.line([(150 * u, 34 * u), (138 * u, 150 * u)], fill=(52, 26, 84, 255), width=max(2, int(3 * u)))
    dr.line([(150 * u, 34 * u), (164 * u, 150 * u)], fill=(52, 26, 84, 255), width=max(2, int(3 * u)))
    # rim light: left cyan, right pink, drawn as offset blurred copies
    rim = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    rd.line(cloak + [cloak[0]], fill=(120, 235, 255, 255), width=max(2, int(4 * u)))
    rim = rim.filter(ImageFilter.GaussianBlur(2))
    spr = Image.alpha_composite(spr, rim)
    rim2 = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    rd2 = ImageDraw.Draw(rim2)
    rd2.line([(198 * u, 118 * u), (218 * u, 168 * u), (230 * u, 260 * u),
              (242 * u, 420 * u), (260 * u, 560 * u)], fill=(255, 140, 220, 220), width=max(2, int(4 * u)))
    rim2 = rim2.filter(ImageFilter.GaussianBlur(2))
    spr = Image.alpha_composite(spr, rim2)
    # gold crescent circlet above the hood, bigger and brighter
    cr = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cr)
    cd.arc([110 * u, -2 * u, 190 * u, 54 * u], start=200, end=340,
           fill=(255, 214, 130, 255), width=max(3, int(8 * u)))
    glow = cr.filter(ImageFilter.GaussianBlur(4))
    spr = Image.alpha_composite(spr, glow)
    spr = Image.alpha_composite(spr, cr)
    return spr


def sigil_ring(size=420, color=(255, 205, 110)):
    """A glowing ring with tick marks and rune blocks, on transparency."""
    lay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    dr = ImageDraw.Draw(lay)
    c = size // 2
    dr.ellipse([14, 14, size - 14, size - 14], outline=color + (255,), width=7)
    dr.ellipse([52, 52, size - 52, size - 52], outline=color + (200,), width=3)
    for k in range(12):
        a = math.radians(k * 30)
        x0 = c + int(math.cos(a) * (c - 16))
        y0 = c + int(math.sin(a) * (c - 16))
        x1 = c + int(math.cos(a) * (c - 44))
        y1 = c + int(math.sin(a) * (c - 44))
        dr.line([x0, y0, x1, y1], fill=color + (230,), width=5)
    for k in range(8):  # rune blocks
        a = math.radians(k * 45 + 22)
        x = c + int(math.cos(a) * (c - 78))
        y = c + int(math.sin(a) * (c - 78))
        dr.rectangle([x - 9, y - 9, x + 9, y + 9], outline=color + (220,), width=3)
    glow = lay.filter(ImageFilter.GaussianBlur(6))
    return Image.alpha_composite(glow, lay)


def chrome_triangle(size, wfrac=0.9):
    """A chrome pyramid face: vertical silver gradient inside a triangle."""
    lay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    t = np.linspace(0, 1, size, dtype=np.float32)[:, None, None]
    top = np.array([235, 240, 250], dtype=np.float32)[None, None, :]
    mid = np.array([120, 130, 155], dtype=np.float32)[None, None, :]
    bot = np.array([40, 42, 66], dtype=np.float32)[None, None, :]
    top_half = top + (mid - top) * np.clip(t * 2, 0, 1)
    bot_half = mid + (bot - mid) * np.clip(t * 2 - 1, 0, 1)
    col = np.where(t < 0.5, top_half, bot_half)
    grad = np.repeat(col, size, axis=1).astype(np.uint8)
    tri = Image.new("L", (size, size), 0)
    ImageDraw.Draw(tri).polygon(
        [(size // 2, int(size * 0.04)),
         (int(size * wfrac), size - 4),
         (int(size * (1 - wfrac)), size - 4)], fill=255)
    rgba = Image.fromarray(grad, "RGB").convert("RGBA")
    rgba.putalpha(tri)
    lay = Image.alpha_composite(lay, rgba)
    dr = ImageDraw.Draw(lay)
    dr.line([(size // 2, int(size * 0.04)), (int(size * wfrac), size - 4)],
            fill=(255, 255, 255, 230), width=3)
    return lay


def crystal(size, c1, c2):
    """A glowing crystal shard: gradient triangle with a bright edge."""
    lay = Image.new("RGBA", (size, int(size * 1.6)), (0, 0, 0, 0))
    h = int(size * 1.6)
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    c1a = np.array(c1, dtype=np.float32)[None, None, :]
    c2a = np.array(c2, dtype=np.float32)[None, None, :]
    col = c1a * (1 - t) + c2a * t
    grad = np.repeat(col, size, axis=1).astype(np.uint8)
    mask = Image.new("L", (size, h), 0)
    ImageDraw.Draw(mask).polygon(
        [(size // 2, 4), (size - 4, h - 4), (4, h - 4)], fill=255)
    rgba = Image.fromarray(grad, "RGB").convert("RGBA")
    rgba.putalpha(mask)
    lay = Image.alpha_composite(lay, rgba)
    dr = ImageDraw.Draw(lay)
    dr.line([(size // 2, 4), (size - 4, h - 4)], fill=(255, 255, 255, 220), width=3)
    glow = lay.filter(ImageFilter.GaussianBlur(5))
    return Image.alpha_composite(glow, lay)


def moon(size, color):
    """A glowing disc."""
    lay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    dr = ImageDraw.Draw(lay)
    dr.ellipse([size * 0.18, size * 0.18, size * 0.82, size * 0.82],
               fill=color + (255,))
    glow = lay.filter(ImageFilter.GaussianBlur(size // 8))
    return Image.alpha_composite(glow, lay)


# ---------------------------------------------------------------- scenes
# Each scene returns (background_image_overscan, overlays) where overlays is a
# list of (layer_image, x, y, anim_kind) drawn per frame on top of the
# cropped background. anim kinds: 'twinkle' (star layer), 'sigil' (rotate),
# 'pulse' (brightness pulse), 'bob' (vertical bob), 'rise' (drift upward).
SPRITE = traveller_sprite(1.0)
SIGIL = sigil_ring(420)
SIGIL_SMALL = sigil_ring(260)


def ground(base, y0, color=(10, 6, 24)):
    """Dark ground plane from y0 down, with a soft light spill from the horizon."""
    base = base.convert("RGBA")
    h = OH - y0
    grad = np.zeros((h, OW, 4), dtype=np.uint8)
    grad[..., 0], grad[..., 1], grad[..., 2] = color
    grad[..., 3] = 255
    spill = np.zeros((h, OW, 4), dtype=np.uint8)
    yy = np.linspace(0, 1, h, dtype=np.float32)
    spill[..., 0], spill[..., 1], spill[..., 2] = 170, 110, 220
    spill[..., 3] = (70 * np.exp(-yy * 6)).astype(np.uint8)[:, None]
    layer = Image.fromarray(grad, "RGBA")
    layer = Image.alpha_composite(layer, Image.fromarray(spill, "RGBA"))
    base.paste(layer, (0, y0), layer)
    ImageDraw.Draw(base).line([0, y0, OW, y0], fill=(200, 140, 240, 110), width=2)
    return base.convert("RGB")


def scene_1():
    """Opening: Lyra before the great chrome portal ring."""
    bg = nebula(11, [(0.0, (8, 4, 26)), (0.45, (58, 16, 96)),
                     (0.75, (150, 40, 130)), (1.0, (255, 120, 180))],
                (0.5, 0.38), (255, 110, 190), 0.95)
    lay = Image.new("RGBA", (OW, OH), (0, 0, 0, 0))
    dr = ImageDraw.Draw(lay)
    cx, cy, r = OW // 2, int(OH * 0.40), 300
    for rr, alpha, wd in [(r + 46, 90, 10), (r + 18, 150, 16), (r, 255, 26),
                          (r - 26, 120, 8)]:
        dr.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                   outline=(235, 240, 255, alpha), width=wd)
    ring = lay.filter(ImageFilter.GaussianBlur(3))
    bg = Image.alpha_composite(bg.convert("RGBA"), ring).convert("RGB")
    bg = add_glow(bg, radius=8, strength=0.7)
    spr = SPRITE.resize((150, 310))
    ov = [(spr, (OW - 150) // 2, int(OH * 0.62), "bob")]
    return bg, ov


def scene_2():
    """Crystal desert under twin moons, sigils etched in the sand."""
    bg = nebula(22, [(0.0, (6, 6, 30)), (0.5, (40, 20, 100)),
                     (0.8, (110, 60, 170)), (1.0, (90, 200, 230))],
                (0.72, 0.22), (140, 210, 255), 0.8)
    bg = ground(bg, int(OH * 0.72))
    m1 = moon(120, (255, 236, 190))
    m2 = moon(80, (180, 225, 255))
    bg.paste(m1, (int(OW * 0.62), int(OH * 0.10)), m1)
    bg.paste(m2, (int(OW * 0.80), int(OH * 0.20)), m2)
    for (x, y, s, c1, c2) in [
            (60, 1152, 130, (150, 90, 220), (60, 220, 230)),
            (250, 1200, 100, (120, 80, 200), (80, 200, 220)),
            (560, 1104, 160, (170, 100, 230), (70, 230, 240)),
            (700, 1184, 110, (130, 90, 210), (90, 210, 230))]:
        cr = crystal(s, c1, c2)
        bg.paste(cr, (x, y), cr)
    sig = SIGIL_SMALL.resize((240, 240))
    bg.paste(sig, (int(OW * 0.30), int(OH * 0.72)), sig)
    spr = SPRITE.resize((130, 269))
    ov = [(spr, int(OW * 0.46), int(OH * 0.68), "walk")]
    return bg, ov


def scene_3():
    """Floating chrome pyramids and light beams."""
    bg = nebula(33, [(0.0, (10, 4, 28)), (0.45, (70, 18, 100)),
                     (0.75, (170, 50, 140)), (1.0, (255, 140, 90))],
                (0.5, 0.30), (255, 120, 160), 0.9)
    for (x, y, s) in [(90, 300, 260), (480, 180, 330), (330, 620, 210),
                      (620, 780, 170)]:
        py = chrome_triangle(s)
        bg.paste(py, (x, y), py)
    # glowing platform under the central pyramid + a bright doorway
    plat = Image.new("RGBA", (OW, OH), (0, 0, 0, 0))
    pd = ImageDraw.Draw(plat)
    pd.ellipse([330, 800, 630, 860], fill=(255, 150, 220, 90))
    pd.ellipse([615, 430, 675, 510], fill=(255, 240, 200, 220))
    plat = plat.filter(ImageFilter.GaussianBlur(10))
    bg = Image.alpha_composite(bg.convert("RGBA"), plat).convert("RGB")
    # diagonal light beams, drawn as polygons so they survive the blur
    beams = Image.new("RGBA", (OW, OH), (0, 0, 0, 0))
    bd = ImageDraw.Draw(beams)
    bd.polygon([(150, 0), (190, 0), (430, OH), (390, OH)], fill=(255, 160, 220, 110))
    bd.polygon([(700, 0), (740, 0), (980, OH), (940, OH)], fill=(140, 220, 255, 100))
    beams = beams.filter(ImageFilter.GaussianBlur(8))
    bg = Image.alpha_composite(bg.convert("RGBA"), beams).convert("RGB")
    # chrome step for Lyra to stand on
    step = Image.new("RGBA", (OW, OH), (0, 0, 0, 0))
    sd = ImageDraw.Draw(step)
    sd.rounded_rectangle([300, 1190, 560, 1214], radius=10,
                         fill=(170, 175, 200, 255), outline=(255, 255, 255, 230), width=3)
    bg = Image.alpha_composite(bg.convert("RGBA"), step).convert("RGB")
    spr = SPRITE.resize((130, 269))
    ov = [(spr, int(OW * 0.42), int(OH * 0.60), "bob")]
    return bg, ov


def scene_4():
    """Lyra casts the sigil: a great golden ring spins around her."""
    bg = nebula(44, [(0.0, (12, 4, 30)), (0.5, (80, 20, 110)),
                     (0.8, (180, 60, 150)), (1.0, (255, 190, 110))],
                (0.5, 0.45), (255, 190, 110), 0.85)
    bg = ground(bg, int(OH * 0.78))
    spr = SPRITE.resize((190, 393))
    ov = [(spr, (OW - 190) // 2, int(OH * 0.52), "bob"),
          (SIGIL, (OW - 420) // 2, int(OH * 0.30), "sigil")]
    return bg, ov


def scene_5():
    """A chrome boat on the nebula sea."""
    bg = nebula(55, [(0.0, (4, 8, 34)), (0.5, (24, 40, 120)),
                     (0.8, (60, 130, 190)), (1.0, (140, 220, 255))],
                (0.5, 0.42), (110, 200, 255), 0.85)
    hsea = int(OH * 0.42)
    yy = np.linspace(0, 1, hsea, dtype=np.float32)[:, None, None]
    top = np.array([16, 30, 70], dtype=np.float32)
    bot = np.array([90, 170, 210], dtype=np.float32)
    col = top * (1 - yy) + bot * yy
    sea_arr = np.repeat(col, OW, axis=1)
    sea = Image.fromarray(np.clip(sea_arr, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    dr = ImageDraw.Draw(sea)
    for k in range(8):
        y = int(k * sea.height / 8 + 10)
        a = 26 + (k % 3) * 14
        dr.line([0, y, OW, y], fill=(150, 220, 255, a), width=2)
    bg.paste(sea, (0, int(OH * 0.58)), sea)
    boat = Image.new("RGBA", (340, 90), (0, 0, 0, 0))
    bd = ImageDraw.Draw(boat)
    bd.polygon([(10, 20), (330, 20), (290, 80), (50, 80)], fill=(118, 124, 152, 255))
    bd.line([(10, 20), (330, 20)], fill=(255, 255, 255, 240), width=3)
    bd.line([(50, 80), (290, 80)], fill=(200, 210, 235, 160), width=2)
    bg.paste(boat, ((OW - 340) // 2, int(OH * 0.60)), boat)
    # faint reflection under the boat
    refl = boat.transpose(Image.FLIP_TOP_BOTTOM).filter(ImageFilter.GaussianBlur(4))
    ra = refl.split()[3].point(lambda v: int(v * 0.28))
    refl.putalpha(ra)
    bg.paste(refl, ((OW - 340) // 2, int(OH * 0.60) + 88), refl)
    spr = SPRITE.resize((110, 227))
    ov = [(spr, (OW - 110) // 2, int(OH * 0.46), "bob")]
    return bg, ov


def scene_6():
    """The crystal garden: Lyra reaches for the floating orb."""
    bg = nebula(66, [(0.0, (8, 4, 28)), (0.5, (60, 20, 110)),
                     (0.8, (150, 60, 170)), (1.0, (120, 220, 230))],
                (0.62, 0.30), (255, 200, 120), 0.9)
    bg = ground(bg, int(OH * 0.72))
    for (x, y, s, c1, c2) in [
            (40, 950, 170, (160, 90, 230), (70, 230, 240)),
            (230, 1080, 120, (130, 80, 210), (90, 210, 230)),
            (620, 1000, 200, (180, 100, 240), (80, 240, 250)),
            (740, 1180, 110, (140, 90, 220), (90, 220, 240))]:
        cr = crystal(s, c1, c2)
        bg.paste(cr, (x, y), cr)
    orb = moon(170, (255, 176, 60))
    core = Image.new("RGBA", (170, 170), (0, 0, 0, 0))
    ImageDraw.Draw(core).ellipse([62, 62, 108, 108], fill=(255, 240, 180, 255))
    ImageDraw.Draw(core).ellipse([52, 52, 118, 118], outline=(255, 220, 120, 220), width=4)
    orb = Image.alpha_composite(orb, core)
    ov = [(orb, int(OW * 0.55), int(OH * 0.28), "pulse"),
          (SPRITE.resize((140, 290)), int(OW * 0.30), int(OH * 0.58), "bob")]
    return bg, ov


def scene_7():
    """Ignition: the orb bursts into aurora."""
    bg = nebula(77, [(0.0, (10, 4, 30)), (0.5, (90, 30, 130)),
                     (0.8, (220, 90, 180)), (1.0, (255, 230, 200))],
                (0.5, 0.35), (255, 240, 210), 0.8)
    bg = ground(bg, int(OH * 0.80))
    for band_y, col, alpha in [(400, (110, 255, 190), 135),
                               (510, (110, 215, 255), 125),
                               (620, (255, 140, 220), 115)]:
        band = Image.new("RGBA", (OW, 150), (0, 0, 0, 0))
        bd = ImageDraw.Draw(band)
        pts = []
        for x in range(0, OW + 20, 20):
            pts.append((x, 75 + int(38 * math.sin(x / 130.0 + band_y))))
        bd.line(pts, fill=col + (alpha,), width=42)
        band = band.filter(ImageFilter.GaussianBlur(12))
        bg.paste(band, (0, band_y), band)
    spr = SPRITE.resize((170, 352))
    ov = [(spr, (OW - 170) // 2, int(OH * 0.55), "bob"),
          (moon(160, (255, 228, 150)), (OW - 160) // 2, int(OH * 0.26), "pulse")]
    return bg, ov


def scene_8():
    """Return: Lyra back at the portal, circlet blazing, facing us."""
    bg = nebula(88, [(0.0, (10, 4, 28)), (0.45, (70, 18, 110)),
                     (0.75, (180, 60, 150)), (1.0, (255, 170, 120))],
                (0.5, 0.38), (255, 170, 120), 1.0)
    lay = Image.new("RGBA", (OW, OH), (0, 0, 0, 0))
    dr = ImageDraw.Draw(lay)
    cx, cy, r = OW // 2, int(OH * 0.40), 300
    for rr, alpha, wd in [(r + 46, 110, 10), (r + 18, 180, 16), (r, 255, 26),
                          (r - 26, 140, 8)]:
        dr.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                   outline=(255, 236, 190, alpha), width=wd)
    ring = lay.filter(ImageFilter.GaussianBlur(3))
    bg = Image.alpha_composite(bg.convert("RGBA"), ring).convert("RGB")
    bg = add_glow(bg, radius=8, strength=0.9)
    bg = ground(bg, int(OH * 0.82))
    spr = SPRITE.resize((210, 434))
    ov = [(spr, (OW - 210) // 2, int(OH * 0.50), "bob")]
    return bg, ov


SCENES = [scene_1, scene_2, scene_3, scene_4,
          scene_5, scene_6, scene_7, scene_8]


# ---------------------------------------------------------------- renderer
STAR_LAYERS = star_layers(99)


def render_frame(bg, overlays, lt, gt):
    """One frame: crop a zooming window out of the overscan background,
    then composite the time-varying overlays. lt = time in scene, gt = global."""
    # slow push-in: zoom 1.00 -> 1.07 across the scene
    z = 1.0 + 0.07 * (lt / SCENE_LEN)
    cw, ch = int(W / z), int(H / z)
    x0 = (OW - cw) // 2
    y0 = (OH - ch) // 2
    # gentle horizontal drift, alternating direction per scene
    drift = int(18 * math.sin(math.pi * lt / SCENE_LEN))
    x0 = max(0, min(OW - cw, x0 + drift))
    frame = bg.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.BICUBIC)
    frame = frame.convert("RGBA")
    # overlays live in overscan coordinates: composite them onto an
    # overscan layer first, then crop/resize it exactly like the background
    ovl = Image.new("RGBA", (OW, OH), (0, 0, 0, 0))
    for layer, x, y, kind in overlays:
        lx, ly = x, y
        use = layer
        if kind == "bob":
            ly = y + int(7 * math.sin(lt * 2.4))
        elif kind == "walk":
            lx = x + int(46 * lt / SCENE_LEN)
            ly = y + int(5 * math.sin(lt * 5.0))
        elif kind == "sigil":
            use = layer.rotate(-18 * lt, resample=Image.BICUBIC, center=(210, 210))
        elif kind == "pulse":
            f = 0.82 + 0.18 * math.sin(lt * 3.0)
            alpha = layer.split()[3].point(lambda v, f=f: int(v * f))
            use = layer.copy()
            use.putalpha(alpha)
        tmp = Image.new("RGBA", (OW, OH), (0, 0, 0, 0))
        tmp.paste(use, (lx, ly), use)
        ovl = Image.alpha_composite(ovl, tmp)
    ovl = ovl.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.BICUBIC)
    frame = Image.alpha_composite(frame, ovl)
    # twinkling stars, fixed in frame
    a0 = 0.55 + 0.35 * math.sin(gt * 1.7)
    a1 = 0.55 + 0.35 * math.sin(gt * 1.7 + 2.1)
    a2 = 0.55 + 0.35 * math.sin(gt * 1.7 + 4.2)
    for lay, a in zip(STAR_LAYERS, (a0, a1, a2)):
        alpha = lay.split()[3].point(lambda v, f=a: int(v * max(0.15, f)))
        l2 = lay.copy()
        l2.putalpha(alpha)
        frame = Image.alpha_composite(frame, l2)
    return frame.convert("RGB")


# ---------------------------------------------------------------- audio
def synth_pad(path, dur=DUR, sr=44100):
    """Original 60 s synth pad: slow chord pads + pentatonic plucks + sub."""
    t = np.arange(int(dur * sr), dtype=np.float32) / sr
    chords = [  # (start, seconds, [freqs])
        (0.0, 15.0, [130.81, 164.81, 196.00, 246.94, 293.66]),   # Cmaj9
        (15.0, 15.0, [110.00, 130.81, 164.81, 196.00, 246.94]),  # Am9
        (30.0, 15.0, [87.31, 130.81, 174.61, 220.00, 261.63]),   # Fmaj9
        (45.0, 15.0, [98.00, 146.83, 196.00, 246.94, 293.66]),   # Gadd9
    ]
    sig = np.zeros_like(t)
    for start, length, freqs in chords:
        m = (t >= start) & (t < start + length)
        tt = t[m] - start
        env = np.minimum(tt / 3.0, 1.0) * np.minimum((length - tt) / 3.0, 1.0)
        env = np.clip(env, 0, 1) ** 1.5
        for f in freqs:
            sig[m] += (np.sin(2 * np.pi * f * tt)
                       + 0.4 * np.sin(2 * np.pi * f * 1.005 * tt)
                       + 0.25 * np.sin(2 * np.pi * (f * 2) * tt)) * env
    # pentatonic plucks, one every 0.75 s
    scale = [523.25, 587.33, 659.25, 783.99, 880.00, 1046.50]
    rng = np.random.default_rng(7)
    for k in range(int(dur / 0.75)):
        st = k * 0.75 + rng.uniform(0, 0.2)
        f = scale[rng.integers(0, len(scale))]
        m = t >= st
        dt = t[m] - st
        sig[m] += 0.35 * np.sin(2 * np.pi * f * dt) * np.exp(-dt * 2.2)
    # warm sub sine
    sig += 0.22 * np.sin(2 * np.pi * 55.0 * t)
    sig *= 0.9 / max(1e-6, np.max(np.abs(sig)))
    stereo = np.stack([sig, sig], axis=1)
    pcm = (stereo * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


# ---------------------------------------------------------------- build
def build_video():
    print("building scenes ...", flush=True)
    built = [fn() for fn in SCENES]
    audio = os.path.join(HERE, "_audio.wav")
    synth_pad(audio)
    print("rendering 60 s of frames ...", flush=True)
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "pipe:0",
           "-i", audio,
           "-vf", "scale=1080:1920",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20",
           "-pix_fmt", "yuv420p", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "128k", "-shortest",
           os.path.join(HERE, "video.mp4")]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    total = int(DUR * FPS)
    for fi in range(total):
        gt = fi / FPS
        si = min(N_SCENES - 1, int(gt // SCENE_LEN))
        lt = gt - si * SCENE_LEN
        bg, ov = built[si]
        frame = render_frame(bg, ov, lt, gt)
        try:
            proc.stdin.write(np.asarray(frame, dtype=np.uint8).tobytes())
        except BrokenPipeError:
            break
        if fi % 240 == 0:
            print(f"  frame {fi}/{total}", flush=True)
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed with code {proc.returncode}")
    os.remove(audio)
    print("video.mp4 written", flush=True)


def build_keyframes():
    """The sheet, with exactly the commands RULES.txt prescribes."""
    os.chdir(HERE)
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", "video.mp4"],
        capture_output=True, text=True, check=True).stdout.strip()
    dur = float(out)
    print(f"video duration: {dur:.3f} s", flush=True)
    for i in range(8):
        t = (i + 0.5) * dur / 8
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", "video.mp4",
             "-frames:v", "1", "-vf",
             "scale=248:441:force_original_aspect_ratio=decrease,"
             "pad=248:441:(ow-iw)/2:(oh-ih)/2:black", f"still-{i}.png"],
            check=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", "still-%d.png",
         "-vf", "tile=4x2:padding=4:color=black", "-frames:v", "1",
         "-q:v", "3", "keyframes.jpg"], check=True)
    for i in range(8):
        os.remove(f"still-{i}.png")
    im = Image.open(os.path.join(HERE, "keyframes.jpg"))
    size = os.path.getsize(os.path.join(HERE, "keyframes.jpg"))
    print(f"keyframes.jpg: {im.size} px, {size} bytes", flush=True)
    if size > 1_048_576:
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", "still-%d.png",
             "-vf", "tile=4x2:padding=4:color=black", "-frames:v", "1",
             "-q:v", "8", "keyframes.jpg"], check=True)
        size = os.path.getsize(os.path.join(HERE, "keyframes.jpg"))
        print(f"re-encoded at q:v 8: {size} bytes", flush=True)


if __name__ == "__main__":
    build_video()
    build_keyframes()
    print("done: video.mp4 + keyframes.jpg", flush=True)
