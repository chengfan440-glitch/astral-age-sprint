#!/usr/bin/env python3
"""Astral Age Sprint — procedural pilot generator.

Builds a 60-second vertical (1080x1920) MP4 from scratch: every frame is
rendered procedurally with numpy + PIL (nebula skies, chrome geometry,
glowing sigils, a hooded traveller), and the audio is synthesized with
numpy (synth-pad chords, bell arpeggio, drone, wind). No external assets,
no borrowed footage/music/art. Deterministic: fixed seeds everywhere.

Usage: python3 make_video.py   (writes video.mp4 + keyframes.jpg next to
this file and prints the video path)
"""
import math
import os
import random
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1080, 1920
DURATION = 60.0
N_SHOTS = 8
SHOT_LEN = DURATION / N_SHOTS  # 7.5 s
FPS = 30
SEED = 20261207
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

# ---------------------------------------------------------------- helpers

def hex2rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def vgrad(size, stops):
    """Vertical gradient. stops: list of (pos 0..1, hex color)."""
    w, h = size
    ys = np.linspace(0, 1, h)
    cols = np.array([hex2rgb(c) for _, c in stops], dtype=float)
    pos = np.array([p for p, _ in stops], dtype=float)
    chans = [np.interp(ys, pos, cols[:, k]) for k in range(3)]
    arr = np.stack(chans, axis=1).astype(np.uint8)  # (h, 3)
    arr = np.repeat(arr[:, None, :], w, axis=1)
    return Image.fromarray(arr, "RGB")


def screen(base, layer):
    """Screen-blend an RGB layer onto an RGB base image."""
    a = np.asarray(base).astype(np.float32)
    b = np.asarray(layer).astype(np.float32)
    out = 255.0 - (255.0 - a) * (255.0 - b) / 255.0
    return Image.fromarray(out.astype(np.uint8), "RGB")


def soft_noise(rng, w, h, scale=6):
    """Low-res random field upscaled + blurred -> cloudy value noise."""
    small = rng.random((max(2, h // scale), max(2, w // scale))).astype(np.float32)
    img = Image.fromarray((small * 255).astype(np.uint8), "L").resize(
        (w, h), Image.BICUBIC)
    return img.filter(ImageFilter.GaussianBlur(scale * 1.2))


def nebula(size, seed, sky_stops, cloud_colors, star_n=420):
    """Airbrushed 80s nebula sky: gradient + cloudy color washes + stars."""
    w, h = size
    rng = np.random.RandomState(seed)
    base = vgrad(size, sky_stops).convert("RGB")
    for i, col in enumerate(cloud_colors):
        n = soft_noise(rng, w, h, scale=5 + i * 3)
        tint = Image.new("RGB", size, hex2rgb(col))
        # cloud layer: tint where noise is bright
        arr = np.asarray(n).astype(np.float32) / 255.0
        arr = np.clip((arr - 0.35) * 1.6, 0, 1) ** 1.5
        mask = Image.fromarray((arr * 255).astype(np.uint8), "L")
        wash = Image.composite(tint, Image.new("RGB", size, (0, 0, 0)), mask)
        base = screen(base, wash)
    # stars
    d = ImageDraw.Draw(base)
    for _ in range(star_n):
        x = rng.randint(0, w - 1)
        y = rng.randint(0, h - 1)
        r = rng.choice([1, 1, 1, 2, 2, 3])
        b = int(rng.randint(150, 255))
        col = (b, b, min(255, b + 15))
        if rng.random() < 0.12:  # warm star
            col = (255, 225, 180)
        elif rng.random() < 0.12:  # cyan star
            col = (170, 235, 255)
        d.ellipse([x - r, y - r, x + r, y + r], fill=col)
        if r >= 3 and rng.random() < 0.5:  # cross flare
            L = 9
            d.line([x - L, y, x + L, y], fill=col, width=1)
            d.line([x, y - L, x, y + L], fill=col, width=1)
    # vignette
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = w / 2, h / 2
    dist = np.sqrt(((xx - cx) / (w * 0.62)) ** 2 + ((yy - cy) / (h * 0.62)) ** 2)
    vig = np.clip(1.0 - 0.32 * np.clip(dist - 0.55, 0, 1) ** 1.5, 0, 1)
    arr = np.asarray(base).astype(np.float32) * vig[:, :, None]
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def glow_draw(base, draw_fn, blur=18, strength=1.0):
    """Draw glowing shapes: draw_fn(draw) on a layer, blur, screen in."""
    layer = Image.new("RGB", base.size, (0, 0, 0))
    d = ImageDraw.Draw(layer)
    draw_fn(d)
    if blur:
        layer = layer.filter(ImageFilter.GaussianBlur(blur))
    if strength != 1.0:
        arr = np.asarray(layer).astype(np.float32) * strength
        layer = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    return screen(base, layer)


def chrome_poly(base, pts, top="#f4f8ff", mid="#9fb4d8", bot="#3a2a66",
                edge="#aef4ff"):
    """A faceted chrome polygon: vertical gradient fill + bright edge."""
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    mask = Image.new("L", base.size, 0)
    md = ImageDraw.Draw(mask)
    md.polygon(pts, fill=255)
    # gradient local to the polygon's own bounding box (a full-image
    # gradient would sample one narrow band and look flat white)
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    bx0, by0, bx1, by1 = int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))
    bh = max(2, by1 - by0)
    grad = vgrad((1, bh), [(0.0, top), (0.5, mid), (1.0, bot)]).convert("RGBA")
    grad = grad.resize((max(2, bx1 - bx0), bh))
    full = Image.new("RGBA", base.size, (0, 0, 0, 0))
    full.paste(grad, (bx0, by0))
    full.putalpha(mask)
    layer = Image.alpha_composite(layer, full)
    d = ImageDraw.Draw(layer)
    d.line(pts + [pts[0]], fill=edge + "", width=3)
    # diagonal sheen
    sheen = Image.new("RGBA", base.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(sheen)
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    sd.polygon([(min(xs) + 60, min(ys)), (min(xs) + 180, min(ys)),
                (min(xs) + 60, max(ys)), (min(xs) - 60, max(ys))],
               fill=(255, 255, 255, 48))
    smask = Image.new("L", base.size, 0)
    ImageDraw.Draw(smask).polygon(pts, fill=255)
    sheen.putalpha(Image.composite(sheen.split()[3], Image.new("L", base.size, 0), smask))
    layer = Image.alpha_composite(layer, sheen)
    out = base.convert("RGBA")
    out = Image.alpha_composite(out, layer)
    return out.convert("RGB")


def traveller(base, x, y, s, rim="#7df3ff", staff=False, orb=False):
    """Original hooded-traveller silhouette (back view), s = cloak height px.

    Drawn on its own layer: rim-light glow behind, near-black cloak + hood,
    thin bright edge on the light side. (x, y) = ground point under the hem.
    """
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    u = s / 100.0  # unit
    # cloak: shoulders -> wavy hem
    cloak = [(x - 16 * u, y - 78 * u), (x - 13 * u, y - 52 * u),
             (x - 20 * u, y - 18 * u), (x - 24 * u, y),
             (x - 12 * u, y - 2 * u), (x - 4 * u, y + 2 * u),
             (x + 5 * u, y - 3 * u), (x + 14 * u, y + 1 * u),
             (x + 24 * u, y), (x + 20 * u, y - 20 * u),
             (x + 13 * u, y - 54 * u), (x + 16 * u, y - 78 * u),
             (x + 8 * u, y - 86 * u), (x - 8 * u, y - 86 * u)]
    # hood: circle + peak
    hood_c = (x, y - 96 * u)
    hood_r = 15 * u
    # rim glow: same shapes in rim colour, blurred
    glow = Image.new("RGBA", base.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.polygon(cloak, fill=hex2rgb(rim) + (255,))
    gd.ellipse([hood_c[0] - hood_r, hood_c[1] - hood_r,
                hood_c[0] + hood_r, hood_c[1] + hood_r],
               fill=hex2rgb(rim) + (255,))
    glow = glow.filter(ImageFilter.GaussianBlur(int(6 * u) + 2))
    layer = Image.alpha_composite(layer, glow)
    # body
    d.polygon(cloak, fill=(10, 7, 22, 255))
    d.ellipse([hood_c[0] - hood_r, hood_c[1] - hood_r,
               hood_c[0] + hood_r, hood_c[1] + hood_r],
              fill=(10, 7, 22, 255))
    d.polygon([(x - 10 * u, y - 106 * u), (x + 2 * u, y - 116 * u),
               (x + 12 * u, y - 104 * u)], fill=(10, 7, 22, 255))
    # face shadow: deeper hood hollow
    d.ellipse([hood_c[0] - 8 * u, hood_c[1] - 6 * u,
               hood_c[0] + 8 * u, hood_c[1] + 7 * u], fill=(4, 2, 10, 255))
    # rim edge line on the light side
    d.line([(x + 16 * u, y - 78 * u), (x + 13 * u, y - 54 * u),
            (x + 20 * u, y - 20 * u), (x + 24 * u, y)],
           fill=hex2rgb(rim) + (255,), width=max(2, int(2 * u)))
    d.arc([hood_c[0] - hood_r, hood_c[1] - hood_r,
           hood_c[0] + hood_r, hood_c[1] + hood_r],
          start=-60, end=80, fill=hex2rgb(rim) + (255,), width=max(2, int(2 * u)))
    if staff:
        sx = x + 30 * u
        d.line([sx, y - 6 * u, sx + 6 * u, y - 118 * u],
               fill=(14, 10, 26, 255), width=max(3, int(3 * u)))
    out = base.convert("RGBA")
    out = Image.alpha_composite(out, layer)
    base = out.convert("RGB")
    if orb and staff:
        ox, oy = x + 36 * u, y - 122 * u
        base = glow_draw(base, lambda dd: dd.ellipse(
            [ox - 12 * u, oy - 12 * u, ox + 12 * u, oy + 12 * u],
            fill=(255, 240, 200)), blur=int(14 * u) + 4)
        dd = ImageDraw.Draw(base)
        dd.ellipse([ox - 10 * u, oy - 10 * u, ox + 10 * u, oy + 10 * u],
                   fill=(255, 244, 214))
    return base


def sigil(base, cx, cy, r, color="#8ef6ff", lw=5, runes=True):
    """Glowing circular sigil: rings, radial ticks, abstract rune glyphs."""
    def draw(dd):
        dd.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=lw)
        dd.ellipse([cx - r * 0.82, cy - r * 0.82, cx + r * 0.82, cy + r * 0.82],
                   outline=color, width=max(2, lw - 2))
        for k in range(24):
            a = 2 * math.pi * k / 24
            x1 = cx + r * 0.94 * math.cos(a); y1 = cy + r * 0.94 * math.sin(a)
            x2 = cx + r * 1.06 * math.cos(a); y2 = cy + r * 1.06 * math.sin(a)
            dd.line([x1, y1, x2, y2], fill=color, width=max(2, lw - 2))
        if runes:
            for k in range(8):
                a = 2 * math.pi * k / 8 + 0.35
                gx = cx + r * 0.60 * math.cos(a)
                gy = cy + r * 0.60 * math.sin(a)
                s = r * 0.13
                # abstract glyph: zig-zag + bar
                pts = [(gx - s, gy + s * 0.7), (gx - s * 0.2, gy - s * 0.6),
                       (gx + s * 0.4, gy + s * 0.4), (gx + s, gy - s * 0.7)]
                dd.line(pts, fill=color, width=max(2, lw - 1), joint="curve")
                dd.line([gx - s, gy - s, gx + s, gy - s], fill=color,
                        width=max(2, lw - 2))
        dd.ellipse([cx - r * 0.30, cy - r * 0.30, cx + r * 0.30, cy + r * 0.30],
                   outline=color, width=lw)
        dd.polygon([(cx, cy - r * 0.30), (cx + r * 0.26, cy + r * 0.15),
                    (cx - r * 0.26, cy + r * 0.15)], outline=color,
                   width=max(2, lw - 1))
    base = glow_draw(base, draw, blur=16)
    d = ImageDraw.Draw(base)
    draw(d)
    return base


def title_text(base, text, y, size=64, color=(235, 240, 255), tracking=18):
    """Letterspaced title, centred, with a soft glow underneath."""
    font = ImageFont.truetype(FONT_BOLD, size)
    widths = [font.getbbox(ch)[2] for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    x = (W - total) / 2
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx = x
    for ch, wd in zip(text, widths):
        d.text((cx, y), ch, font=font, fill=color + (255,))
        cx += wd + tracking
    glow = layer.filter(ImageFilter.GaussianBlur(10))
    base = Image.alpha_composite(base.convert("RGBA"), glow).convert("RGB")
    d = ImageDraw.Draw(base)
    cx = x
    for ch, wd in zip(text, widths):
        d.text((cx, y), ch, font=font, fill=color)
        cx += wd + tracking
    return base

# ---------------------------------------------------------------- shots

def ridge(base, y, peak=(540, 1500), color="#120a24"):
    """Dark chrome ridge silhouette along the bottom."""
    d = ImageDraw.Draw(base)
    pts = [(0, H), (0, y + 120), (180, y + 40), (380, y + 90),
           (peak[0] - 160, peak[1] - 160), (peak[0], peak[1]),
           (peak[0] + 180, peak[1] - 120), (760, y + 70),
           (940, y + 110), (W, y + 30), (W, H)]
    d.polygon(pts, fill=color)
    # chrome rim along the ridge top
    rim = [(0, y + 120), (180, y + 40), (380, y + 90),
           (peak[0] - 160, peak[1] - 160), (peak[0], peak[1]),
           (peak[0] + 180, peak[1] - 120), (760, y + 70),
           (940, y + 110), (W, y + 30)]
    base = glow_draw(base, lambda dd: dd.line(rim, fill=(140, 220, 255),
                                              width=3, joint="curve"),
                     blur=6)
    d = ImageDraw.Draw(base)
    d.line(rim, fill=(190, 235, 255), width=2, joint="curve")
    return base


def shot1():
    """Opening: traveller on the ridge under a ringed planet + nebula."""
    img = nebula((W, H), SEED + 1,
                 [(0.0, "#0b0620"), (0.45, "#2a1050"), (0.75, "#6b2060"),
                  (1.0, "#120a24")],
                 ["#c94b9e", "#5a3fd4", "#2a7fa8"], star_n=520)
    # ringed planet, top right
    px, py, pr = 800, 330, 150
    img = glow_draw(img, lambda dd: dd.ellipse(
        [px - pr, py - pr, px + pr, py + pr], fill=(232, 190, 220)), blur=26)
    d = ImageDraw.Draw(img)
    d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(236, 205, 226))
    d.ellipse([px - pr, py - pr, px + pr * 0.55, py + pr * 0.55],
              fill=(248, 228, 240))
    # rings
    ring = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    rd.ellipse([px - pr * 1.9, py - pr * 0.42, px + pr * 1.9, py + pr * 0.42],
               outline=(255, 220, 240, 200), width=10)
    rd.ellipse([px - pr * 1.55, py - pr * 0.30, px + pr * 1.55, py + pr * 0.30],
               outline=(190, 200, 255, 160), width=6)
    img = Image.alpha_composite(img.convert("RGBA"), ring).convert("RGB")
    # floating sigil above the traveller's hand
    img = sigil(img, 540, 1080, 150, color="#8ef6ff", lw=5)
    img = ridge(img, 1560)
    img = traveller(img, 540, 1560, 340, rim="#7df3ff", staff=True, orb=True)
    img = title_text(img, "ASTRAL AGE", 1700, size=72)
    return img


def shot2():
    """Chrome monolith: floating chrome octahedron, neon grid floor."""
    img = nebula((W, H), SEED + 2,
                 [(0.0, "#050818"), (0.5, "#12204d"), (1.0, "#1a0b33")],
                 ["#274b9e", "#7a2fa8"], star_n=480)
    # neon grid floor (perspective lines)
    img = glow_draw(img, lambda dd: [
        dd.line([540 + k * 90, 1920, 540 + k * 26, 1180],
                fill=(80, 200, 255), width=3) for k in range(-6, 7)] +
        [dd.line([0, 1180 + j * j * 14, 1080, 1180 + j * j * 14],
                 fill=(80, 200, 255), width=3) for j in range(0, 9)],
        blur=5)
    # chrome octahedron
    cx, cy = 540, 780
    img = chrome_poly(img, [(cx, cy - 330), (cx + 260, cy - 60),
                            (cx, cy + 210), (cx - 260, cy - 60)],
                      top="#ffffff", mid="#a8c4e8", bot="#4a2a8a",
                      edge="#cfefff")
    d = ImageDraw.Draw(img)
    d.polygon([(cx, cy - 330), (cx + 260, cy - 60), (cx, cy + 210)],
              outline=(230, 245, 255), width=3)
    d.line([(cx - 260, cy - 60), (cx + 260, cy - 60)], fill=(230, 245, 255),
           width=3)
    d.line([(cx, cy - 330), (cx, cy + 210)], fill=(200, 220, 255), width=2)
    # glow beneath
    img = glow_draw(img, lambda dd: dd.ellipse(
        [cx - 300, cy + 260, cx + 300, cy + 380], fill=(90, 180, 255)),
        blur=30)
    img = traveller(img, 540, 1800, 360, rim="#8ef6ff")
    return img


def shot3():
    """Sigil close-up: huge glowing rune circle, reaching hand."""
    img = nebula((W, H), SEED + 3,
                 [(0.0, "#0a0626"), (0.5, "#1c0f4d"), (1.0, "#3d0f4d")],
                 ["#a83fd4", "#2a7fa8"], star_n=260)
    img = sigil(img, 540, 800, 430, color="#ff9df0", lw=8)
    img = sigil(img, 540, 800, 300, color="#8ef6ff", lw=5)
    # reaching hand: simple stylised arm from bottom-left
    d = ImageDraw.Draw(img)
    d.polygon([(120, 1920), (300, 1500), (360, 1520), (330, 1920)],
              fill=(10, 7, 22))
    d.ellipse([255, 1410, 375, 1530], fill=(10, 7, 22))
    img = glow_draw(img, lambda dd: dd.line(
        [(300, 1500), (360, 1520)], fill=(255, 157, 240), width=4), blur=6)
    img = glow_draw(img, lambda dd: dd.ellipse(
        [300, 1450, 420, 1570], fill=(255, 190, 245)), blur=18)
    return img


def shot4():
    """Crystal garden: floating faceted crystals, traveller walking."""
    img = nebula((W, H), SEED + 4,
                 [(0.0, "#071a26"), (0.5, "#123a5e"), (0.8, "#2a1a5e"),
                  (1.0, "#0b0620")],
                 ["#2fa8a0", "#7a5fd4"], star_n=430)
    rng = random.Random(SEED + 4)
    crystals = [(200, 700, 150, "#9fe8ff"), (830, 560, 190, "#c9a8ff"),
                (540, 420, 120, "#8ef6ff"), (120, 1150, 170, "#7df3d4"),
                (930, 1250, 150, "#e8a8ff"), (420, 1050, 110, "#a8d8ff")]
    for (cx, cy, s, col) in crystals:
        pts = [(cx, cy - s), (cx + s * 0.55, cy - s * 0.25),
               (cx + s * 0.4, cy + s * 0.7), (cx, cy + s),
               (cx - s * 0.4, cy + s * 0.7), (cx - s * 0.55, cy - s * 0.25)]
        img = chrome_poly(img, pts, top="#ffffff", mid=col, bot="#2a1a5e",
                          edge="#e8f8ff")
        img = glow_draw(img, lambda dd, cx=cx, cy=cy, s=s: dd.ellipse(
            [cx - s * 0.4, cy - s * 0.4, cx + s * 0.4, cy + s * 0.4],
            fill=(160, 220, 255)), blur=12)
    img = ridge(img, 1620)
    img = traveller(img, 620, 1640, 350, rim="#7df3d4")
    return img


def shot5():
    """Star gate: elliptical portal, traveller stepping through."""
    img = nebula((W, H), SEED + 5,
                 [(0.0, "#0b0620"), (0.5, "#33105e"), (1.0, "#120a24")],
                 ["#c94b9e", "#3f7fd4"], star_n=500)
    cx, cy = 540, 900
    # portal interior: bright gradient ellipse
    portal = Image.new("RGB", (W, H), (0, 0, 0))
    pd = ImageDraw.Draw(portal)
    pd.ellipse([cx - 330, cy - 520, cx + 330, cy + 520],
               fill=(255, 240, 255))
    pd.ellipse([cx - 260, cy - 430, cx + 260, cy + 430],
               fill=(190, 220, 255))
    pd.ellipse([cx - 180, cy - 300, cx + 180, cy + 300],
               fill=(255, 255, 255))
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).ellipse([cx - 330, cy - 520, cx + 330, cy + 520],
                                 fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(4))
    img = Image.composite(portal, img, mask)
    # portal ring
    img = glow_draw(img, lambda dd: dd.ellipse(
        [cx - 360, cy - 550, cx + 360, cy + 550], outline=(140, 240, 255),
        width=14), blur=18)
    d = ImageDraw.Draw(img)
    d.ellipse([cx - 360, cy - 550, cx + 360, cy + 550],
              outline=(200, 245, 255), width=6)
    # light spill on the floor
    img = glow_draw(img, lambda dd: dd.ellipse(
        [cx - 420, 1500, cx + 420, 1780], fill=(160, 210, 255)), blur=28)
    img = ridge(img, 1640)
    img = traveller(img, 540, 1660, 350, rim="#aef4ff")
    return img


def shot6():
    """Synthwave horizon: striped retro sun, chrome grid, walking traveller."""
    img = vgrad((W, H), [(0.0, "#160b33"), (0.45, "#5e1a5e"),
                         (0.62, "#c94b6e"), (0.75, "#ff9e5e"),
                         (1.0, "#1a0b33")]).convert("RGB")
    rng = np.random.RandomState(SEED + 6)
    d = ImageDraw.Draw(img)
    for _ in range(260):
        x = rng.randint(0, W - 1); y = rng.randint(0, 900)
        d.ellipse([x - 1, y - 1, x + 1, y + 1], fill=(255, 255, 255))
    # striped sun
    sx, sy, sr = 540, 1080, 330
    sun = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sun)
    sd.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 190, 90, 255))
    sd.ellipse([sx - sr, sy - sr, sx + sr * 0.6, sy + sr * 0.6],
               fill=(255, 230, 160, 255))
    # cut stripes across the lower half
    for j, yy in enumerate(range(sy + 40, sy + sr, 34)):
        sd.rectangle([sx - sr, yy, sx + sr, yy + 10 + j * 3],
                     fill=(0, 0, 0, 0))
        sd.rectangle([sx - sr, yy, sx + sr, yy + 10 + j * 3],
                     fill=(94, 26, 94, 255))
    smask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(smask).ellipse([sx - sr, sy - sr, sx + sr, sy + sr],
                                  fill=255)
    sun.putalpha(Image.composite(sun.split()[3], Image.new("L", (W, H), 0),
                                 smask))
    img = Image.alpha_composite(img.convert("RGBA"), sun).convert("RGB")
    img = glow_draw(img, lambda dd: dd.ellipse(
        [sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 150, 80)), blur=40)
    # grid floor
    img = glow_draw(img, lambda dd: [
        dd.line([540 + k * 90, 1920, 540 + k * 26, 1300],
                fill=(255, 120, 200), width=3) for k in range(-6, 7)] +
        [dd.line([0, 1300 + j * j * 16, 1080, 1300 + j * j * 16],
                 fill=(255, 120, 200), width=3) for j in range(0, 9)],
        blur=5)
    img = traveller(img, 540, 1800, 350, rim="#ffb36e")
    return img


def shot7():
    """The casting: traveller arms raised, sigil burst, orbiting shards."""
    img = nebula((W, H), SEED + 7,
                 [(0.0, "#0b0620"), (0.5, "#2a1050"), (1.0, "#4d0f4d")],
                 ["#c94b9e", "#5a3fd4", "#2a7fa8"], star_n=520)
    # orbiting chrome shards
    rng = random.Random(SEED + 7)
    for k in range(9):
        a = 2 * math.pi * k / 9 + 0.4
        cx = 540 + int(430 * math.cos(a)); cy = 830 + int(300 * math.sin(a))
        s = rng.randint(26, 60)
        img = chrome_poly(img, [(cx, cy - s), (cx + s, cy),
                                (cx, cy + s), (cx - s, cy)],
                          top="#ffffff", mid="#a8c4e8", bot="#4a2a8a",
                          edge="#cfefff")
    # sigil burst above the traveller
    img = sigil(img, 540, 700, 210, color="#ffe9a8", lw=6)
    # light rays
    img = glow_draw(img, lambda dd: [
        dd.line([540, 700, 540 + int(620 * math.cos(a)),
                 700 + int(620 * math.sin(a))], fill=(255, 233, 168), width=5)
        for a in [math.pi * k / 6 for k in range(12)]], blur=10)
    img = ridge(img, 1560)
    img = traveller(img, 540, 1580, 360, rim="#ffe9a8", staff=True, orb=True)
    return img


def shot8():
    """Remembered: back on the ridge at dawn, orb in hand — the bookend."""
    img = nebula((W, H), SEED + 8,
                 [(0.0, "#12082a"), (0.45, "#3d1a5e"), (0.75, "#8a2a5e"),
                  (1.0, "#1a0b2e")],
                 ["#e86aa8", "#5a3fd4", "#ff9e5e"], star_n=520)
    px, py, pr = 800, 330, 150
    img = glow_draw(img, lambda dd: dd.ellipse(
        [px - pr, py - pr, px + pr, py + pr], fill=(255, 200, 170)), blur=26)
    d = ImageDraw.Draw(img)
    d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(250, 215, 200))
    d.ellipse([px - pr, py - pr, px + pr * 0.55, py + pr * 0.55],
              fill=(255, 240, 225))
    ring = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    rd.ellipse([px - pr * 1.9, py - pr * 0.42, px + pr * 1.9, py + pr * 0.42],
               outline=(255, 230, 210, 200), width=10)
    img = Image.alpha_composite(img.convert("RGBA"), ring).convert("RGB")
    # dawn glow on the horizon + sigil ring around the orb
    img = glow_draw(img, lambda dd: dd.ellipse(
        [140, 1380, 940, 1620], fill=(255, 170, 110)), blur=30)
    img = sigil(img, 540, 1120, 170, color="#ffd9a8", lw=5)
    img = ridge(img, 1560)
    img = traveller(img, 540, 1560, 340, rim="#ffd9a8", staff=True, orb=True)
    img = title_text(img, "ASTRAL AGE", 1700, size=72)
    font = ImageFont.truetype(FONT_REG, 34)
    d = ImageDraw.Draw(img)
    txt = "P I L O T"
    tw = d.textbbox((0, 0), txt, font=font)[2]
    d.text(((W - tw) / 2, 1795), txt, font=font, fill=(220, 210, 255))
    return img


SHOTS = [shot1, shot2, shot3, shot4, shot5, shot6, shot7, shot8]

# ---------------------------------------------------------------- audio

# 8 pad chords, one per shot (Hz). Am9 - Fmaj7 - Cmaj7 - G6 - Dm9 - Em7 - Fmaj7 - Am9
CHORDS = [
    [110.00, 130.81, 164.81, 196.00, 246.94],
    [87.31, 110.00, 130.81, 164.81, 196.00],
    [130.81, 164.81, 196.00, 246.94, 293.66],
    [98.00, 123.47, 146.83, 196.00, 246.94],
    [73.42, 110.00, 146.83, 164.81, 220.00],
    [82.41, 123.47, 146.83, 196.00, 246.94],
    [87.31, 110.00, 130.81, 164.81, 196.00],
    [110.00, 130.81, 164.81, 196.00, 246.94],
]
# pentatonic bell notes (A C D E G across octaves)
BELLS = [440.00, 523.25, 587.33, 659.25, 783.99, 880.00, 1046.50, 1174.66]


def synth_audio(path):
    sr = 44100
    n = int(DURATION * sr)
    t = np.arange(n) / sr
    mix = np.zeros(n, dtype=np.float64)
    # pad: one chord per shot, slow attack / release, detuned shimmer
    for i, chord in enumerate(CHORDS):
        start = int(i * SHOT_LEN * sr)
        end = int((i + 1) * SHOT_LEN * sr)
        tt = t[start:end] - i * SHOT_LEN
        env = np.minimum(tt / 1.5, 1.0) * np.minimum(
            (SHOT_LEN - tt) / 1.5, 1.0)
        env = np.clip(env, 0, 1) ** 1.5
        chord_sig = np.zeros(end - start)
        for f in chord:
            for mult, amp in ((1, 0.5), (2, 0.18), (3, 0.07)):
                chord_sig += amp * np.sin(2 * np.pi * f * mult * tt)
            # slow beating shimmer
            chord_sig += 0.06 * np.sin(2 * np.pi * (f * 1.003) * tt)
        mix[start:end] += 0.30 * env * chord_sig
    # low drone (A1 + fifth)
    mix += 0.10 * np.sin(2 * np.pi * 55.0 * t)
    mix += 0.05 * np.sin(2 * np.pi * 82.41 * t)
    # bell arpeggio: seeded pentatonic notes, exponential decay
    rng = np.random.RandomState(SEED + 99)
    note_times = np.arange(0.6, DURATION - 1.0, 1.875)
    for nt in note_times:
        f = BELLS[rng.randint(0, len(BELLS))]
        s0 = int(nt * sr)
        ln = int(2.4 * sr)
        e = min(ln, n - s0)
        tt = np.arange(e) / sr
        bell = np.exp(-tt * 2.2) * (
            np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(2 * np.pi * f * 2.76 * tt))
        mix[s0:s0 + e] += 0.16 * bell
    # soft wind: smoothed noise, slow swell
    rng2 = np.random.RandomState(SEED + 7)
    noise = rng2.standard_normal(n)
    k = np.ones(4000) / 4000.0
    wind = np.convolve(noise, k, mode="same")
    swell = 0.5 + 0.5 * np.sin(2 * np.pi * t / DURATION * 2)
    mix += 0.05 * swell * wind / (np.max(np.abs(wind)) + 1e-9)
    # gentle stereo widening: second channel is a 12 ms delayed copy
    delay = int(0.012 * sr)
    right = np.concatenate([np.zeros(delay), mix[:-delay]])
    stereo = np.stack([mix, right], axis=1)
    peak = np.max(np.abs(stereo))
    stereo = stereo / peak * 0.85
    pcm = (stereo * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


# ---------------------------------------------------------------- assembly

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("FAILED:", " ".join(cmd), file=sys.stderr)
        print(r.stderr[-3000:], file=sys.stderr)
        sys.exit(1)


def build_video():
    os.makedirs(os.path.join(HERE, "frames"), exist_ok=True)
    stills = []
    for i, fn in enumerate(SHOTS):
        p = os.path.join(HERE, "frames", "still-%d.png" % i)
        if not os.path.exists(p):
            fn().save(p)
        stills.append(p)
    audio = os.path.join(HERE, "audio.wav")
    if not os.path.exists(audio):
        synth_audio(audio)
    # one clip per shot: slow crop-drift + fade in/out, 30 fps
    clips = []
    for i, p in enumerate(stills):
        clip = os.path.join(HERE, "frames", "clip-%d.mp4" % i)
        if os.path.exists(clip):
            clips.append(clip)
            continue
        # scale to 120% then crop a drifting 1080x1920 window
        if i % 2 == 0:
            xexpr = "216*t/7.5"
        else:
            xexpr = "216*(1-t/7.5)"
        vf = ("scale=1296:2304,"
              "crop=1080:1920:x='%s':y=192,"
              "fade=t=in:st=0:d=0.4,fade=t=out:st=7.1:d=0.4,"
              "fps=30,format=yuv420p" % xexpr)
        run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", "7.5",
             "-i", p, "-vf", vf, "-c:v", "libx264", "-preset", "medium",
             "-crf", "18", "-threads", "1", "-an", clip])
        clips.append(clip)
    concat_list = os.path.join(HERE, "frames", "concat.txt")
    with open(concat_list, "w") as f:
        for c in clips:
            f.write("file '%s'\n" % c)
    video = os.path.join(HERE, "video.mp4")
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
         "-i", concat_list, "-i", audio,
         "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
         "-b:a", "160k", "-shortest", "-movflags", "+faststart", video])
    return video


def build_keyframes(video):
    """Exactly the commands from the kit's RULES.txt."""
    os.chdir(HERE)
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", video], capture_output=True, text=True)
    d = out.stdout.strip()
    for i in range(8):
        t = (i + 0.5) * float(d) / 8
        run(["ffmpeg", "-v", "error", "-y", "-ss", "%.3f" % t, "-i", video,
             "-frames:v", "1", "-vf",
             "scale=248:441:force_original_aspect_ratio=decrease,"
             "pad=248:441:(ow-iw)/2:(oh-ih)/2:black",
             "still-%d.png" % i])
    run(["ffmpeg", "-v", "error", "-y", "-i", "still-%d.png",
         "-vf", "tile=4x2:padding=4:color=black", "-frames:v", "1",
         "-q:v", "3", "keyframes.jpg"])
    return os.path.join(HERE, "keyframes.jpg")


def main():
    video = build_video()
    kf = build_keyframes(video)
    print(video)
    print("keyframes:", kf)


if __name__ == "__main__":
    main()
