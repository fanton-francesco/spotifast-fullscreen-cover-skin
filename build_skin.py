#!/usr/bin/env python3
"""
Generator for the 'Spotify Fullscreen' Windows Media Player skin (.wmz)
for Spotifast — cover-only fullscreen mode without lyrics, with a built-in
background color picker (presets + any custom hex/CSS color + flat/gradient
toggle + automatic dark/light text & icon contrast).

Usage:
  python3 build_skin.py                             # Builds 1920x1080
  python3 build_skin.py --width 2560 --height 1440
  python3 build_skin.py --all                       # Builds all common presets into dist/
  python3 build_skin.py --install                   # Also installs into Spotifast's skins folder
"""

from __future__ import annotations

import argparse
import math
import platform
import tempfile
import zipfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

# Common monitor presets (WMP views in Spotifast support up to 4096x4096)
PRESETS: list[tuple[str, int, int]] = [
    ("1920x1080", 1920, 1080),
    ("1920x1200", 1920, 1200),
    ("2560x1440", 2560, 1440),
    ("3440x1440", 3440, 1440),
    ("3840x2160", 3840, 2160),
]

# 10 curated 1-click background presets: (id, label, hex, rgb, default_gradient)
COLOR_SWATCHES: list[tuple[str, str, str, tuple[int, int, int], bool]] = [
    ("sw0", "Charcoal (Default)", "#141418", (20, 20, 24), True),
    ("sw1", "Pure Black (OLED)", "#000000", (0, 0, 0), False),
    ("sw2", "Midnight Blue", "#0f1d3a", (15, 29, 58), True),
    ("sw3", "Deep Purple", "#1d1530", (29, 21, 48), True),
    ("sw4", "Forest", "#0d2419", (13, 36, 25), True),
    ("sw5", "Nord", "#2e3440", (46, 52, 64), False),
    ("sw6", "Crimson", "#33111c", (51, 17, 28), True),
    ("sw7", "Pastel Pink", "#f7c8dc", (247, 200, 220), False),
    ("sw8", "Sky Blue", "#c8e1f7", (200, 225, 247), False),
    ("sw9", "Pure White", "#ffffff", (255, 255, 255), False),
]

# Palette tokens (Dark background -> light ink; Light background -> dark ink)
SPOTIFY_GREEN = (29, 185, 84)
SPOTIFY_GREEN_HOVER = (30, 215, 96)
SPOTIFY_GREEN_DEEP = (22, 156, 70)

WHITE = (255, 255, 255)
MUTED_LIGHT = (179, 179, 179)     # #B3B3B3 on dark bg
DIM_LIGHT = (112, 112, 116)
INK_DARK = (17, 17, 20)           # #111114 on light bg
MUTED_DARK = (84, 84, 92)         # #54545C on light bg
DIM_DARK = (146, 146, 154)


def sc(value: float, factor: float, minimum: int = 1) -> int:
    return max(minimum, int(round(value * factor)))


def make_vignette(width: int, height: int, light_mode: bool) -> Image.Image:
    """
    Create a translucent ambient radial spotlight + edge vignette overlay
    that gives subtle depth to ANY solid background color.
    """
    div = 4 if max(width, height) >= 2560 else 2
    sw, sh = max(64, width // div), max(64, height // div)
    img = Image.new("RGBA", (sw, sh))
    px = img.load()

    cx, cy = sw * 0.5, sh * 0.36
    rx, ry = sw * 0.64, sh * 0.64

    for y in range(sh):
        ny = y / sh
        deck_t = max(0.0, (ny - 0.74) / 0.26)
        deck_a = deck_t * deck_t * (14.0 if light_mode else 46.0)
        dy = (y - cy) / ry
        dy2 = dy * dy
        for x in range(sw):
            dx = (x - cx) / rx
            d = min(1.0, math.sqrt(dx * dx + dy2))
            smooth = d * d * (3.0 - 2.0 * d)
            if light_mode:
                # Subtle paper-soft edge darkening on light themes (max ~8% black)
                alpha = int(round(smooth * 18.0 + deck_a))
                px[x, y] = (0, 0, 0, max(0, min(255, alpha)))
            else:
                # Soft light lift in center spotlight, smooth darkening toward edges & deck
                if d < 0.45:
                    lift = (1.0 - d / 0.45)
                    lift = lift * lift * 20.0
                    px[x, y] = (255, 255, 255, max(0, min(255, int(round(lift)))))
                else:
                    edge = (d - 0.45) / 0.55
                    alpha = edge * edge * 78.0 + deck_a
                    px[x, y] = (0, 0, 0, max(0, min(255, int(round(alpha)))))

    return img.resize((width, height), Image.Resampling.BICUBIC)


def make_cover_shadow(size: int, pad: int, offset_y: int, blur: int) -> Image.Image:
    """Soft deep floating drop shadow behind square album art (fades to 0 inside pad)."""
    total = size + pad * 2
    img = Image.new("RGBA", (total, total), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    inset = max(4, pad // 12)
    rect = (pad + inset, pad + offset_y, pad + size - inset, pad + size + offset_y)
    draw.rectangle(rect, fill=(0, 0, 0, 120))
    return img.filter(ImageFilter.GaussianBlur(radius=blur))


def make_cover_rim(size: int, color: tuple[int, int, int, int]) -> Image.Image:
    """Crisp 1px translucent inner border so album art never vanishes on matching backgrounds."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, size - 1, size - 1), outline=color, width=1)
    return img


def supersample(width: int, height: int, draw_fn, scale: int = 4) -> Image.Image:
    img = Image.new("RGBA", (width * scale, height * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw_fn(draw, width * scale, height * scale, scale)
    return img.resize((width, height), Image.Resampling.LANCZOS)


def make_slider_bar(width: int, height: int, bar_h: int, color: tuple[int, int, int, int]) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        bh = bar_h * s
        top = (h - bh) // 2
        d.rounded_rectangle((0, top, w - 1, top + bh - 1), radius=bh // 2, fill=color)
    return supersample(width, height, draw_fn, scale=2 if width > 1800 else 4)


def make_thumb(size: int, diameter: int, color: tuple[int, int, int, int]) -> Image.Image:
    if diameter <= 0:
        return Image.new("RGBA", (size, size), (0, 0, 0, 0))

    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        r = (diameter * s) / 2.0
        cx, cy = w / 2.0, h / 2.0
        d.ellipse((cx - r, cy - r + 1 * s, cx + r, cy + r + 1 * s), fill=(0, 0, 0, 75))
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)
    return supersample(size, size, draw_fn)


def make_play_button(size: int, circle_d: int, bg_col, icon_col) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        cx, cy = w / 2.0, h / 2.0
        r = (circle_d * s) / 2.0
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=bg_col)
        tri_h = circle_d * 0.40 * s
        tri_w = tri_h * 0.86
        ox = cx + circle_d * 0.03 * s
        pts = [
            (ox - tri_w / 2.0, cy - tri_h / 2.0),
            (ox - tri_w / 2.0, cy + tri_h / 2.0),
            (ox + tri_w / 2.0, cy),
        ]
        d.polygon(pts, fill=icon_col)
    return supersample(size, size, draw_fn)


def make_pause_button(size: int, circle_d: int, bg_col, icon_col) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        cx, cy = w / 2.0, h / 2.0
        r = (circle_d * s) / 2.0
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=bg_col)
        bar_h = circle_d * 0.38 * s
        bar_w = circle_d * 0.115 * s
        gap = circle_d * 0.11 * s
        rad = bar_w * 0.28
        d.rounded_rectangle(
            (cx - gap / 2 - bar_w, cy - bar_h / 2, cx - gap / 2, cy + bar_h / 2),
            radius=rad,
            fill=icon_col,
        )
        d.rounded_rectangle(
            (cx + gap / 2, cy - bar_h / 2, cx + gap / 2 + bar_w, cy + bar_h / 2),
            radius=rad,
            fill=icon_col,
        )
    return supersample(size, size, draw_fn)


def make_skip_button(size: int, direction: int, color, u: float) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        cx, cy = w / 2.0, h / 2.0
        ih = 22 * u * s
        tw = 17 * u * s
        bw = 3.6 * u * s
        total_w = tw + bw
        if direction < 0:
            bx0 = cx - total_w / 2.0
            d.rounded_rectangle((bx0, cy - ih / 2, bx0 + bw, cy + ih / 2), radius=bw * 0.35, fill=color)
            tx_tip = bx0 + bw
            tx_base = tx_tip + tw
            d.polygon([(tx_tip, cy), (tx_base, cy - ih / 2), (tx_base, cy + ih / 2)], fill=color)
        else:
            tx_base = cx - total_w / 2.0
            tx_tip = tx_base + tw
            d.polygon([(tx_base, cy - ih / 2), (tx_base, cy + ih / 2), (tx_tip, cy)], fill=color)
            d.rounded_rectangle((tx_tip, cy - ih / 2, tx_tip + bw, cy + ih / 2), radius=bw * 0.35, fill=color)
    return supersample(size, size, draw_fn)


def draw_thick_polyline(d: ImageDraw.ImageDraw, pts: list[tuple[float, float]], width: float, color):
    for i in range(len(pts) - 1):
        d.line([pts[i], pts[i + 1]], fill=color, width=max(1, int(round(width))))
    r = width / 2.0
    for x, y in pts:
        d.ellipse((x - r, y - r, x + r, y + r), fill=color)


def make_shuffle_button(size: int, color, u: float, active_dot: bool = False) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        cx, cy = w / 2.0, h / 2.0 - (2.5 * u * s if active_dot else 0)
        lw = 2.4 * u * s
        x0, x1 = cx - 10 * u * s, cx + 8.5 * u * s
        y_top, y_bot = cy - 6.5 * u * s, cy + 6.5 * u * s
        top_to_bot, bot_to_top = [], []
        steps = 20
        for i in range(steps + 1):
            t = i / steps
            x = x0 + (x1 - x0) * t
            uu = max(0.0, min(1.0, (t - 0.15) / 0.70))
            sm = uu * uu * (3.0 - 2.0 * uu)
            top_to_bot.append((x, y_top + (y_bot - y_top) * sm))
            bot_to_top.append((x, y_bot + (y_top - y_bot) * sm))

        draw_thick_polyline(d, top_to_bot, lw, color)
        draw_thick_polyline(d, bot_to_top, lw, color)

        ah = 4.2 * u * s
        aw = 4.8 * u * s
        for ay in (y_top, y_bot):
            d.polygon([
                (x1 + aw * 0.65, ay),
                (x1 - aw * 0.35, ay - ah),
                (x1 - aw * 0.35, ay + ah),
            ], fill=color)

        if active_dot:
            dr = 2.2 * u * s
            dy = h - 4.5 * u * s
            d.ellipse((cx - dr, dy - dr, cx + dr, dy + dr), fill=color)
    return supersample(size, size, draw_fn)


def make_repeat_button(size: int, color, u: float, active_dot: bool = False) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        cx, cy = w / 2.0, h / 2.0 - (2.5 * u * s if active_dot else 0)
        lw = 2.4 * u * s
        rx = 10 * u * s
        ry = 6.5 * u * s
        d.rounded_rectangle(
            (cx - rx, cy - ry, cx + rx, cy + ry),
            radius=4.5 * u * s,
            outline=color,
            width=max(1, int(round(lw))),
        )
        ah = 4.0 * u * s
        aw = 4.8 * u * s
        ax1, ay1 = cx + 4.5 * u * s, cy - ry + lw * 0.5
        d.polygon([
            (ax1 + aw * 0.7, ay1),
            (ax1 - aw * 0.4, ay1 - ah),
            (ax1 - aw * 0.4, ay1 + ah),
        ], fill=color)
        ax2, ay2 = cx - 4.5 * u * s, cy + ry - lw * 0.5
        d.polygon([
            (ax2 - aw * 0.7, ay2),
            (ax2 + aw * 0.4, ay2 - ah),
            (ax2 + aw * 0.4, ay2 + ah),
        ], fill=color)

        if active_dot:
            dr = 2.2 * u * s
            dy = h - 4.5 * u * s
            d.ellipse((cx - dr, dy - dr, cx + dr, dy + dr), fill=color)
    return supersample(size, size, draw_fn)


def make_speaker_button(size: int, color, u: float, muted: bool = False) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        cx, cy = w / 2.0 - 2 * u * s, h / 2.0
        d.polygon([
            (cx - 8 * u * s, cy - 3.5 * u * s),
            (cx - 3.5 * u * s, cy - 3.5 * u * s),
            (cx + 2 * u * s, cy - 8 * u * s),
            (cx + 2 * u * s, cy + 8 * u * s),
            (cx - 3.5 * u * s, cy + 3.5 * u * s),
            (cx - 8 * u * s, cy + 3.5 * u * s),
        ], fill=color)
        lw = max(1, int(round(2.1 * u * s)))
        if muted:
            x0, x1 = cx + 5.5 * u * s, cx + 11.5 * u * s
            y0, y1 = cy - 3.2 * u * s, cy + 3.2 * u * s
            d.line([(x0, y0), (x1, y1)], fill=color, width=lw)
            d.line([(x0, y1), (x1, y0)], fill=color, width=lw)
        else:
            for rad in (5.0 * u * s, 8.8 * u * s):
                d.arc(
                    (cx + 1.0 * u * s - rad, cy - rad, cx + 1.0 * u * s + rad, cy + rad),
                    start=-48,
                    end=48,
                    fill=color,
                    width=lw,
                )
    return supersample(size, size, draw_fn)


def make_exit_fullscreen_button(size: int, color, u: float) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        cx, cy = w / 2.0, h / 2.0
        lw = 2.3 * u * s
        p1 = (cx + 9 * u * s, cy - 9 * u * s)
        p2 = (cx + 2.5 * u * s, cy - 2.5 * u * s)
        draw_thick_polyline(d, [p1, p2], lw, color)
        draw_thick_polyline(d, [(cx + 2.5 * u * s, cy - 8 * u * s), p2, (cx + 8 * u * s, cy - 2.5 * u * s)], lw, color)

        p3 = (cx - 9 * u * s, cy + 9 * u * s)
        p4 = (cx - 2.5 * u * s, cy + 2.5 * u * s)
        draw_thick_polyline(d, [p3, p4], lw, color)
        draw_thick_polyline(d, [(cx - 8 * u * s, cy + 2.5 * u * s), p4, (cx - 2.5 * u * s, cy + 8 * u * s)], lw, color)
    return supersample(size, size, draw_fn)


def make_layout_button(size: int, color, u: float, wide_mode: bool) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        cx, cy = w / 2.0, h / 2.0
        lw = max(1, int(round(1.9 * u * s)))
        d.rounded_rectangle(
            (cx - 10.5 * u * s, cy - 8 * u * s, cx + 10.5 * u * s, cy + 8 * u * s),
            radius=2.5 * u * s,
            outline=color,
            width=lw,
        )
        if wide_mode:
            d.rounded_rectangle(
                (cx - 7.5 * u * s, cy - 4.5 * u * s, cx - 1 * u * s, cy + 2 * u * s),
                radius=1.2 * u * s,
                fill=color,
            )
            d.line([(cx + 1.5 * u * s, cy - 2 * u * s), (cx + 7.5 * u * s, cy - 2 * u * s)], fill=color, width=lw)
            d.line([(cx + 1.5 * u * s, cy + 1.5 * u * s), (cx + 6 * u * s, cy + 1.5 * u * s)], fill=color, width=lw)
        else:
            d.rounded_rectangle(
                (cx - 3.5 * u * s, cy - 5.5 * u * s, cx + 3.5 * u * s, cy + 1.5 * u * s),
                radius=1.2 * u * s,
                fill=color,
            )
            d.line([(cx - 5 * u * s, cy + 4.5 * u * s), (cx + 5 * u * s, cy + 4.5 * u * s)], fill=color, width=lw)
    return supersample(size, size, draw_fn)


def make_palette_button(size: int, color, u: float) -> Image.Image:
    """Clean minimal palette / color-swatch icon for background color picker."""
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        cx, cy = w / 2.0, h / 2.0
        lw = max(1, int(round(1.9 * u * s)))
        r = 9.2 * u * s
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=color, width=lw)
        # Three crisp paint dots inside the circle
        dr = 1.9 * u * s
        for dx, dy in ((-3.5, -2.8), (3.5, -2.8), (0.0, 3.6)):
            px, py = cx + dx * u * s, cy + dy * u * s
            d.ellipse((px - dr, py - dr, px + dr, py + dr), fill=color)
    return supersample(size, size, draw_fn)


def make_close_x_button(size: int, color, u: float) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        cx, cy = w / 2.0, h / 2.0
        d0 = 5.2 * u * s
        lw = 2.0 * u * s
        draw_thick_polyline(d, [(cx - d0, cy - d0), (cx + d0, cy + d0)], lw, color)
        draw_thick_polyline(d, [(cx + d0, cy - d0), (cx - d0, cy + d0)], lw, color)
    return supersample(size, size, draw_fn)


def make_spotify_dot(size: int, u: float) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        cx, cy = w / 2.0, h / 2.0
        d.ellipse((cx - 5 * u * s, cy - 5 * u * s, cx + 5 * u * s, cy + 5 * u * s), fill=(*SPOTIFY_GREEN, 55))
        d.ellipse((cx - 3 * u * s, cy - 3 * u * s, cx + 3 * u * s, cy + 3 * u * s), fill=(*SPOTIFY_GREEN, 255))
    return supersample(size, size, draw_fn)


def make_panel_bg(width: int, height: int, u: float) -> Image.Image:
    """Floating dark translucent card for the background color picker popover."""
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        rad = 14 * u * s
        d.rounded_rectangle(
            (0, 0, w - 1, h - 1),
            radius=rad,
            fill=(24, 24, 30, 246),
            outline=(255, 255, 255, 36),
            width=max(1, int(round(1.2 * u * s))),
        )
    return supersample(width, height, draw_fn, scale=2)


def make_swatch(width: int, height: int, rgb: tuple[int, int, int], u: float, hovered: bool) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        rad = 7 * u * s
        inset = int(round(2 * u * s))
        lum = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
        if hovered:
            outline = (*WHITE, 240)
            ow = max(2, int(round(2.2 * u * s)))
        else:
            outline = (0, 0, 0, 70) if lum > 170 else (255, 255, 255, 58)
            ow = max(1, int(round(1.2 * u * s)))
        d.rounded_rectangle(
            (inset, inset, w - 1 - inset, h - 1 - inset),
            radius=rad,
            fill=(*rgb, 255),
            outline=outline,
            width=ow,
        )
    return supersample(width, height, draw_fn)


def make_pill_button(width: int, height: int, fill, outline, u: float) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        rad = 8 * u * s
        d.rounded_rectangle(
            (0, 0, w - 1, h - 1),
            radius=rad,
            fill=fill,
            outline=outline,
            width=max(1, int(round(1.0 * u * s))) if outline else 0,
        )
    return supersample(width, height, draw_fn, scale=2)


JS_SOURCE = """// Spotify Fullscreen skin controller for Spotifast (v1.1.0).
// Strict ES3/WMP JScript compatible.

var PLAYING = 3, BUFFERING = 6, WAITING = 7, TRANSITIONING = 9;
var DEFAULT_BG = "__DEFAULT_BG__";
var DEFAULT_GRAD = __DEFAULT_GRAD__;

var wideMode = false;
var currentBg = DEFAULT_BG;
var useGradient = DEFAULT_GRAD;
var isLightTheme = false;

var NAMED_RGB = {
    "black": [0, 0, 0],
    "white": [255, 255, 255],
    "pink": [255, 192, 203],
    "lightpink": [255, 182, 193],
    "hotpink": [255, 105, 180],
    "deeppink": [255, 20, 147],
    "palevioletred": [219, 112, 147],
    "blue": [0, 0, 255],
    "navy": [0, 0, 128],
    "darkblue": [0, 0, 139],
    "midnightblue": [25, 25, 112],
    "royalblue": [65, 105, 225],
    "dodgerblue": [30, 144, 255],
    "cornflowerblue": [100, 149, 237],
    "steelblue": [70, 130, 180],
    "skyblue": [135, 206, 235],
    "lightskyblue": [135, 206, 250],
    "lightblue": [173, 216, 230],
    "powderblue": [176, 224, 230],
    "purple": [128, 0, 128],
    "indigo": [75, 0, 130],
    "violet": [238, 130, 238],
    "plum": [221, 160, 221],
    "orchid": [218, 112, 214],
    "lavender": [230, 230, 250],
    "thistle": [216, 191, 216],
    "red": [255, 0, 0],
    "darkred": [139, 0, 0],
    "crimson": [220, 20, 60],
    "maroon": [128, 0, 0],
    "coral": [255, 127, 80],
    "salmon": [250, 128, 114],
    "tomato": [255, 99, 71],
    "orange": [255, 165, 0],
    "gold": [255, 215, 0],
    "yellow": [255, 255, 0],
    "lightyellow": [255, 255, 224],
    "green": [0, 128, 0],
    "darkgreen": [0, 100, 0],
    "forestgreen": [34, 139, 34],
    "seagreen": [46, 139, 87],
    "limegreen": [50, 205, 50],
    "lightgreen": [144, 238, 144],
    "mintcream": [245, 255, 250],
    "teal": [0, 128, 128],
    "cyan": [0, 255, 255],
    "aqua": [0, 255, 255],
    "turquoise": [64, 224, 208],
    "aquamarine": [127, 255, 212],
    "magenta": [255, 0, 255],
    "fuchsia": [255, 0, 255],
    "gray": [128, 128, 128],
    "grey": [128, 128, 128],
    "darkgray": [169, 169, 169],
    "dimgray": [105, 105, 105],
    "slategray": [112, 128, 144],
    "darkslategray": [47, 79, 79],
    "lightgray": [211, 211, 211],
    "lightgrey": [211, 211, 211],
    "silver": [192, 192, 192],
    "whitesmoke": [245, 245, 245],
    "snow": [255, 250, 250],
    "ivory": [255, 255, 240],
    "beige": [245, 245, 220],
    "wheat": [245, 222, 179],
    "linen": [250, 240, 230],
    "seashell": [255, 245, 238],
    "honeydew": [240, 255, 240],
    "azure": [240, 255, 255],
    "aliceblue": [240, 248, 255],
    "ghostwhite": [248, 248, 255],
    "lavenderblush": [255, 240, 245],
    "mistyrose": [255, 228, 225],
    "peachpuff": [255, 218, 185],
    "olive": [128, 128, 0],
    "brown": [165, 42, 42],
    "chocolate": [210, 105, 30],
    "tan": [210, 180, 140]
};

function stripSpaces(str) {
    if (!str) return "";
    var s = "" + str;
    var start = 0;
    var end = s.length;
    while (start < end && s.charAt(start) <= " ") start++;
    while (end > start && s.charAt(end - 1) <= " ") end--;
    return s.substring(start, end);
}

function isHexString(s) {
    if (s.length != 3 && s.length != 6) return false;
    for (var i = 0; i < s.length; i++) {
        var c = s.charCodeAt(i);
        var ok = (c >= 48 && c <= 57) || (c >= 97 && c <= 102);
        if (!ok) return false;
    }
    return true;
}

function isAlphaString(s) {
    if (s.length < 3 || s.length > 24) return false;
    for (var i = 0; i < s.length; i++) {
        var c = s.charCodeAt(i);
        if (c < 97 || c > 122) return false;
    }
    return true;
}

// Returns { value: normalizedColorString, light: boolean } or null if invalid.
function parseUserColor(raw) {
    var s = stripSpaces(raw).toLowerCase();
    if (s == "") return null;

    var hex = s;
    if (hex.charAt(0) == "#") {
        hex = hex.substring(1, hex.length);
    } else if (hex.length > 2 && hex.substring(0, 2) == "0x") {
        hex = hex.substring(2, hex.length);
    }

    if (isHexString(hex)) {
        var r, g, b;
        if (hex.length == 3) {
            r = parseInt(hex.charAt(0), 16) * 17;
            g = parseInt(hex.charAt(1), 16) * 17;
            b = parseInt(hex.charAt(2), 16) * 17;
            hex = hex.charAt(0) + hex.charAt(0) + hex.charAt(1) + hex.charAt(1) + hex.charAt(2) + hex.charAt(2);
        } else {
            r = parseInt(hex.substring(0, 2), 16);
            g = parseInt(hex.substring(2, 4), 16);
            b = parseInt(hex.substring(4, 6), 16);
        }
        var lum = 0.299 * r + 0.587 * g + 0.114 * b;
        return { value: "#" + hex, light: lum > 150 };
    }

    var named = NAMED_RGB[s];
    if (named) {
        var nlum = 0.299 * named[0] + 0.587 * named[1] + 0.114 * named[2];
        return { value: s, light: nlum > 150 };
    }

    return null;
}

function boot() {
    wideMode = theme.loadPreference("layout") == "wide";
    var savedBg = theme.loadPreference("bgColor");
    if (savedBg != "" && savedBg != "--" && parseUserColor(savedBg) != null) {
        currentBg = savedBg;
    }
    var savedGrad = theme.loadPreference("bgGradient");
    if (savedGrad == "flat") {
        useGradient = false;
    } else if (savedGrad == "grad") {
        useGradient = true;
    }
    applyTheme(currentBg, useGradient, false);
    applyLayout();
    followPlayer();
}

function isSounding() {
    var st = player.playState;
    return st == PLAYING || st == BUFFERING || st == WAITING || st == TRANSITIONING;
}

function suffix() {
    return isLightTheme ? "_dark" : "";
}

function applyIconsForTone() {
    var s = suffix();
    playButton.image = "play" + s + ".png";
    playButton.hoverImage = "play_hover" + s + ".png";
    playButton.downImage = "play_down" + s + ".png";
    playButton.disabledImage = "play_off" + s + ".png";

    pauseButton.image = "pause" + s + ".png";
    pauseButton.hoverImage = "pause_hover" + s + ".png";
    pauseButton.downImage = "pause_down" + s + ".png";
    pauseButton.disabledImage = "pause_off" + s + ".png";

    prevButton.image = "prev" + s + ".png";
    prevButton.hoverImage = "prev_hover" + s + ".png";
    prevButton.downImage = "prev_down" + s + ".png";
    prevButton.disabledImage = "prev_off" + s + ".png";

    nextButton.image = "next" + s + ".png";
    nextButton.hoverImage = "next_hover" + s + ".png";
    nextButton.downImage = "next_down" + s + ".png";
    nextButton.disabledImage = "next_off" + s + ".png";

    shuffleButton.image = "shuffle" + s + ".png";
    shuffleButton.hoverImage = "shuffle_hover" + s + ".png";
    shuffleButton.downImage = "shuffle_on" + s + ".png";
    shuffleButton.hoverDownImage = "shuffle_on_hover" + s + ".png";

    repeatButton.image = "repeat" + s + ".png";
    repeatButton.hoverImage = "repeat_hover" + s + ".png";
    repeatButton.downImage = "repeat_on" + s + ".png";
    repeatButton.hoverDownImage = "repeat_on_hover" + s + ".png";

    muteButton.image = "speaker" + s + ".png";
    muteButton.hoverImage = "speaker_hover" + s + ".png";
    muteButton.downImage = "speaker_muted" + s + ".png";
    muteButton.hoverDownImage = "speaker_muted_hover" + s + ".png";
    muteButton.disabledImage = "speaker_off" + s + ".png";

    returnButton.image = "exit_fs" + s + ".png";
    returnButton.hoverImage = "exit_fs_hover" + s + ".png";
    returnButton.downImage = "exit_fs_down" + s + ".png";

    themeButton.image = "palette" + s + ".png";
    themeButton.hoverImage = "palette_hover" + s + ".png";
    themeButton.downImage = "palette_hover" + s + ".png";

    seekBar.backgroundImage = "seek_back" + s + ".png";
    seekBar.foregroundImage = "seek_fill" + s + ".png";
    seekBar.foregroundHoverImage = "seek_fill_hover" + s + ".png";
    seekBar.thumbHoverImage = "thumb_hover" + s + ".png";
    seekBar.thumbDownImage = "thumb_hover" + s + ".png";

    volumeBar.backgroundImage = "vol_back" + s + ".png";
    volumeBar.foregroundImage = "vol_fill" + s + ".png";
    volumeBar.foregroundHoverImage = "vol_fill_hover" + s + ".png";
    volumeBar.disabledImage = "vol_off" + s + ".png";
    volumeBar.thumbHoverImage = "thumb_hover" + s + ".png";
    volumeBar.thumbDownImage = "thumb_hover" + s + ".png";

    rimCenter.backgroundImage = "cover_rim_center" + s + ".png";
    rimWide.backgroundImage = "cover_rim_wide" + s + ".png";
    artBackCenter.backgroundColor = isLightTheme ? "#e2e2e8" : "#1c1c20";
    artBackWide.backgroundColor = isLightTheme ? "#e2e2e8" : "#1c1c20";

    var fgPrimary = isLightTheme ? "#111114" : "#ffffff";
    var fgSecondary = isLightTheme ? "#4a4a52" : "#b3b3b3";
    var fgMuted = isLightTheme ? "#6c6c75" : "#808088";

    titleCenter.foregroundColor = fgPrimary;
    artistCenter.foregroundColor = fgSecondary;
    albumCenter.foregroundColor = fgMuted;

    titleWide.foregroundColor = fgPrimary;
    artistWide.foregroundColor = fgSecondary;
    albumWide.foregroundColor = fgMuted;

    topHeader.foregroundColor = fgSecondary;
    elapsedTime.foregroundColor = fgSecondary;
    totalTime.foregroundColor = fgSecondary;
}

function applyLayout() {
    layoutCenter.visible = !wideMode;
    layoutWide.visible = wideMode;
    var s = suffix();
    if (wideMode) {
        layoutButton.image = "layout_center" + s + ".png";
        layoutButton.hoverImage = "layout_center_hover" + s + ".png";
        layoutButton.downImage = "layout_center_hover" + s + ".png";
    } else {
        layoutButton.image = "layout_wide" + s + ".png";
        layoutButton.hoverImage = "layout_wide_hover" + s + ".png";
        layoutButton.downImage = "layout_wide_hover" + s + ".png";
    }
}

function applyTheme(colorStr, grad, persist) {
    var parsed = parseUserColor(colorStr);
    if (!parsed) {
        colorHint.foregroundColor = "#ff7b7b";
        colorHint.value = "Invalid color - try #RRGGBB or a color name";
        return false;
    }
    currentBg = parsed.value;
    isLightTheme = parsed.light;
    useGradient = grad;

    view.backgroundColor = currentBg;
    bgVignette.backgroundImage = isLightTheme ? "bg_vignette_light.png" : "bg_vignette_dark.png";
    bgVignette.visible = useGradient;

    hexInput.value = currentBg;
    styleToggleLabel.value = useGradient ? "Gradient" : "Flat";
    colorHint.foregroundColor = "#8a8a94";
    colorHint.value = "Type any hex (#ff85b3) or name (pink, blue, white)";

    applyIconsForTone();
    applyLayout();

    if (persist) {
        theme.savePreference("bgColor", currentBg);
        theme.savePreference("bgGradient", useGradient ? "grad" : "flat");
    }
    return true;
}

function pickPreset(hexColor, grad) {
    applyTheme(hexColor, grad, true);
}

function toggleColorPanel() {
    colorPanel.visible = !colorPanel.visible;
    if (colorPanel.visible) {
        hexInput.value = currentBg;
        colorHint.foregroundColor = "#8a8a94";
        colorHint.value = "Type any hex (#ff85b3) or name (pink, blue, white)";
    }
}

function closeColorPanel() {
    colorPanel.visible = false;
}

function applyCustomColor() {
    applyTheme(hexInput.value, useGradient, true);
}

function toggleGradient() {
    applyTheme(currentBg, !useGradient, true);
}

function toggleLayout() {
    wideMode = !wideMode;
    theme.savePreference("layout", wideMode ? "wide" : "center");
    applyLayout();
    followPlayer();
}

function setField(el, text) {
    el.value = text;
    el.scrolling = el.textWidth > el.width;
}

function followPlayer() {
    var playing = isSounding();
    playButton.visible = !playing;
    pauseButton.visible = playing;

    var title = player.currentMedia.name;
    var hasSong = title != "";
    var artist = hasSong ? player.currentMedia.getItemInfo("Artist") : "";
    var album = hasSong ? player.currentMedia.getItemInfo("Album") : "";

    var shownTitle = hasSong ? title : "Nothing playing";

    setField(titleCenter, shownTitle);
    setField(artistCenter, artist);
    setField(albumCenter, album);

    setField(titleWide, shownTitle);
    setField(artistWide, artist);
    setField(albumWide, album);

    if (hasSong && album != "") {
        topHeader.value = "NOW PLAYING  \\u00B7  " + album;
    } else {
        topHeader.value = "NOW PLAYING";
    }
    topDot.visible = playing;
}

function onHexKey() {
    if (event.keyCode == 13) {
        applyCustomColor();
    } else if (event.keyCode == 27) {
        closeColorPanel();
    }
}

function onKey() {
    if (event.keyCode == 27) {
        if (colorPanel.visible) {
            closeColorPanel();
        } else {
            view.returnToMediaCenter();
        }
    }
}
"""


def compute_layout(width: int, height: int) -> dict[str, int | float]:
    """Compute proportional Spotify Fullscreen geometry for any resolution up to 4096x4096."""
    u = min(width / 1920.0, height / 1080.0)
    margin_x = sc(80, u)

    deck_y = height - sc(211, u)
    ctrl_center_y = height - sc(122, u)
    hero_h = deck_y - sc(24, u)

    # Centered layout
    center_size = sc(560, u)
    center_x = (width - center_size) // 2
    center_y = max(sc(76, u), (deck_y - sc(245, u) - center_size) // 2 + sc(32, u))

    # Wide (Classic Spotify Desktop) layout
    wide_size = sc(520, u)
    wide_group_w = min(width - margin_x * 2, sc(1640, u))
    wide_x = (width - wide_group_w) // 2
    wide_y = max(sc(96, u), deck_y - sc(133, u) - wide_size)
    wide_text_x = wide_x + wide_size + sc(64, u)
    wide_text_w = (wide_x + wide_group_w) - wide_text_x

    center_text_w = min(width - sc(160, u), sc(1480, u))
    center_text_x = (width - center_text_w) // 2

    # Seek bar & timestamps
    time_w = sc(68, u)
    time_gap = sc(16, u)
    seek_x = margin_x + time_w + time_gap
    seek_w = width - 2 * seek_x
    seek_h = sc(16, u)
    total_time_x = seek_x + seek_w + time_gap

    # Transport & utility buttons
    cx = width // 2
    play_sz = sc(68, u)
    skip_sz = sc(48, u)
    mode_sz = sc(44, u)
    util_sz = sc(40, u)
    mute_sz = sc(36, u)
    vol_w = sc(152, u)
    vol_h = sc(16, u)

    exit_x = width - margin_x - util_sz
    vol_x = exit_x - sc(28, u) - vol_w
    mute_x = vol_x - sc(8, u) - mute_sz

    shadow_pad = sc(96, u)

    # Color Picker Popover geometry
    cp_w = sc(376, u)
    cp_h = sc(224, u)
    cp_x = margin_x
    cp_y = deck_y - cp_h - sc(18, u)
    sw_w = sc(58, u)
    sw_h = sc(36, u)
    sw_gap_x = sc(11, u)
    sw_gap_y = sc(10, u)
    sw_left = sc(21, u)
    sw_row1_y = sc(46, u)
    sw_row2_y = sw_row1_y + sw_h + sw_gap_y

    custom_y = sw_row2_y + sw_h + sc(16, u)
    btn_h = sc(32, u)
    edit_bg_w = sc(174, u)
    apply_x = sw_left + edit_bg_w + sc(8, u)
    apply_w = sc(70, u)
    style_x = apply_x + apply_w + sc(8, u)
    style_w = cp_w - sw_left - style_x

    return {
        "w": width,
        "h": height,
        "u": u,
        "margin_x": margin_x,
        "hero_h": hero_h,
        "top_dot_x": margin_x,
        "top_dot_y": sc(47, u),
        "top_dot_sz": sc(14, u),
        "top_hdr_x": margin_x + sc(24, u),
        "top_hdr_y": sc(44, u),
        "top_hdr_w": width - margin_x * 2 - sc(40, u),
        "top_hdr_h": sc(22, u),
        "top_hdr_pt": sc(10, u),
        "shadow_pad": shadow_pad,
        "shadow_offset": sc(14, u),
        "shadow_blur": sc(22, u),
        # Center layout
        "center_size": center_size,
        "center_x": center_x,
        "center_y": center_y,
        "center_shadow_x": center_x - shadow_pad,
        "center_shadow_y": center_y - shadow_pad,
        "center_shadow_sz": center_size + shadow_pad * 2,
        "center_text_x": center_text_x,
        "center_text_w": center_text_w,
        "center_title_y": center_y + center_size + sc(28, u),
        "center_title_h": sc(56, u),
        "center_title_pt": sc(30, u),
        "center_artist_y": center_y + center_size + sc(88, u),
        "center_artist_h": sc(34, u),
        "center_artist_pt": sc(16, u),
        "center_album_y": center_y + center_size + sc(126, u),
        "center_album_h": sc(26, u),
        "center_album_pt": sc(12, u),
        # Wide layout
        "wide_size": wide_size,
        "wide_x": wide_x,
        "wide_y": wide_y,
        "wide_shadow_x": wide_x - shadow_pad,
        "wide_shadow_y": wide_y - shadow_pad,
        "wide_shadow_sz": wide_size + shadow_pad * 2,
        "wide_text_x": wide_text_x,
        "wide_text_w": wide_text_w,
        "wide_title_y": wide_y + wide_size - sc(226, u),
        "wide_title_h": sc(72, u),
        "wide_title_pt": sc(40, u),
        "wide_artist_y": wide_y + wide_size - sc(142, u),
        "wide_artist_h": sc(42, u),
        "wide_artist_pt": sc(20, u),
        "wide_album_y": wide_y + wide_size - sc(92, u),
        "wide_album_h": sc(30, u),
        "wide_album_pt": sc(13, u),
        # Seek row
        "time_y": deck_y - sc(2, u),
        "time_w": time_w,
        "time_h": sc(22, u),
        "time_pt": sc(11, u),
        "seek_x": seek_x,
        "seek_y": deck_y,
        "seek_w": seek_w,
        "seek_h": seek_h,
        "seek_bar_h": sc(5, u, minimum=3),
        "seek_border": sc(4, u, minimum=2),
        "total_time_x": total_time_x,
        # Control row
        "layout_x": margin_x,
        "layout_y": ctrl_center_y - util_sz // 2,
        "theme_x": margin_x + util_sz + sc(12, u),
        "theme_y": ctrl_center_y - util_sz // 2,
        "util_sz": util_sz,
        "shuffle_x": cx - sc(208, u),
        "shuffle_y": ctrl_center_y - mode_sz // 2,
        "mode_sz": mode_sz,
        "prev_x": cx - sc(124, u),
        "prev_y": ctrl_center_y - skip_sz // 2,
        "skip_sz": skip_sz,
        "play_x": cx - play_sz // 2,
        "play_y": ctrl_center_y - play_sz // 2,
        "play_sz": play_sz,
        "next_x": cx + sc(76, u),
        "next_y": ctrl_center_y - skip_sz // 2,
        "repeat_x": cx + sc(164, u),
        "repeat_y": ctrl_center_y - mode_sz // 2,
        # Right utilities
        "mute_x": mute_x,
        "mute_y": ctrl_center_y - mute_sz // 2,
        "mute_sz": mute_sz,
        "vol_x": vol_x,
        "vol_y": ctrl_center_y - vol_h // 2,
        "vol_w": vol_w,
        "vol_h": vol_h,
        "vol_bar_h": sc(4, u, minimum=3),
        "exit_x": exit_x,
        "exit_y": ctrl_center_y - util_sz // 2,
        # Color Picker Popover
        "cp_x": cp_x,
        "cp_y": cp_y,
        "cp_w": cp_w,
        "cp_h": cp_h,
        "cp_hdr_x": sc(21, u),
        "cp_hdr_y": sc(16, u),
        "cp_hdr_w": sc(280, u),
        "cp_hdr_h": sc(20, u),
        "cp_hdr_pt": sc(9, u),
        "cp_close_x": cp_w - sc(42, u),
        "cp_close_y": sc(11, u),
        "cp_close_sz": sc(28, u),
        "sw_w": sw_w,
        "sw_h": sw_h,
        "sw_gap_x": sw_gap_x,
        "sw_left": sw_left,
        "sw_row1_y": sw_row1_y,
        "sw_row2_y": sw_row2_y,
        "custom_y": custom_y,
        "btn_h": btn_h,
        "edit_bg_w": edit_bg_w,
        "edit_x": sw_left + sc(8, u),
        "edit_y": custom_y + sc(6, u),
        "edit_w": edit_bg_w - sc(16, u),
        "edit_h": btn_h - sc(12, u),
        "edit_pt": sc(10, u),
        "apply_x": apply_x,
        "apply_w": apply_w,
        "apply_lbl_y": custom_y + sc(7, u),
        "style_x": style_x,
        "style_w": style_w,
        "btn_pt": sc(9, u),
        "hint_y": custom_y + btn_h + sc(12, u),
        "hint_w": cp_w - sw_left * 2,
        "hint_h": sc(20, u),
        "hint_pt": sc(8, u),
    }


def render_swatches_xml(L: dict[str, int | float]) -> str:
    lines: list[str] = []
    for idx, (sid, label, hex_val, _rgb, default_grad) in enumerate(COLOR_SWATCHES):
        col = idx % 5
        row = idx // 5
        x = L["sw_left"] + col * (L["sw_w"] + L["sw_gap_x"])
        y = L["sw_row1_y"] if row == 0 else L["sw_row2_y"]
        grad_js = "true" if default_grad else "false"
        lines.append(
            f'    <BUTTON id="{sid}" left="{x}" top="{y}" width="{L["sw_w"]}" height="{L["sw_h"]}" '
            f'cursor="hand" onClick="pickPreset(\'{hex_val}\', {grad_js});" '
            f'upToolTip="{label} ({hex_val})" '
            f'image="{sid}.png" hoverImage="{sid}_hover.png" downImage="{sid}_hover.png"/>'
        )
    return "\n".join(lines)


def render_wms(L: dict[str, int | float], default_bg: str, title_suffix: str = "") -> str:
    skin_title = f"Spotify Fullscreen{title_suffix}"
    swatches_xml = render_swatches_xml(L)
    return f"""<!--
  {skin_title} — Cover-only fullscreen skin for Spotifast ({L['w']}x{L['h']}).
  Press Esc or Ctrl+M (or click the bottom-right exit icon) to return to the main window.
  Click the bottom-left icons to switch layouts or customize the background color.
-->
<THEME title="{skin_title}" author="fanton-francesco" copyright="MIT License">
<VIEW id="main" width="{L['w']}" height="{L['h']}" titleBar="false" resizable="false"
      backgroundColor="{default_bg}" scriptFile="fullscreen.js"
      onLoad="boot();" onKeyDown="onKey();">

  <PLAYER playState_onChange="followPlayer();" currentMedia_onChange="followPlayer();"/>

  <!-- Translucent ambient gradient/vignette overlay (toggled for Gradient vs Flat) -->
  <SUBVIEW id="bgVignette" left="0" top="0" width="{L['w']}" height="{L['h']}" zIndex="1"
           backgroundImage="bg_vignette_dark.png" passThrough="true"/>

  <!-- Subtle Top Bar -->
  <SUBVIEW id="topDot" left="{L['top_dot_x']}" top="{L['top_dot_y']}" width="{L['top_dot_sz']}" height="{L['top_dot_sz']}" zIndex="5"
           backgroundImage="spotify_dot.png" passThrough="true"/>
  <TEXT id="topHeader" left="{L['top_hdr_x']}" top="{L['top_hdr_y']}" width="{L['top_hdr_w']}" height="{L['top_hdr_h']}" zIndex="5"
        fontSize="{L['top_hdr_pt']}" fontStyle="bold" foregroundColor="#a7a7a7"
        value="NOW PLAYING"/>

  <!-- =========================================================
       LAYOUT 1: CENTERED HERO COVER (Spotify Cover Fullscreen)
       ========================================================= -->
  <SUBVIEW id="layoutCenter" left="0" top="0" width="{L['w']}" height="{L['hero_h']}" zIndex="2" passThrough="true">
    <SUBVIEW id="shadowCenter" left="{L['center_shadow_x']}" top="{L['center_shadow_y']}" width="{L['center_shadow_sz']}" height="{L['center_shadow_sz']}" zIndex="1"
             backgroundImage="cover_shadow_center.png" passThrough="true"/>
    <SUBVIEW id="artBackCenter" left="{L['center_x']}" top="{L['center_y']}" width="{L['center_size']}" height="{L['center_size']}" zIndex="2"
             backgroundColor="#1c1c20" passThrough="true"/>
    <SUBVIEW id="artCenter" left="{L['center_x']}" top="{L['center_y']}" width="{L['center_size']}" height="{L['center_size']}" zIndex="3"
             backgroundImage="wmpimage_albumart" passThrough="true"/>
    <SUBVIEW id="rimCenter" left="{L['center_x']}" top="{L['center_y']}" width="{L['center_size']}" height="{L['center_size']}" zIndex="4"
             backgroundImage="cover_rim_center.png" passThrough="true"/>

    <TEXT id="titleCenter" left="{L['center_text_x']}" top="{L['center_title_y']}" width="{L['center_text_w']}" height="{L['center_title_h']}" zIndex="5"
          fontSize="{L['center_title_pt']}" fontStyle="bold" foregroundColor="#ffffff"
          justification="center" scrollingAmount="1" scrollingDelay="35"
          value=""/>
    <TEXT id="artistCenter" left="{L['center_text_x']}" top="{L['center_artist_y']}" width="{L['center_text_w']}" height="{L['center_artist_h']}" zIndex="5"
          fontSize="{L['center_artist_pt']}" foregroundColor="#b3b3b3"
          justification="center" scrollingAmount="1" scrollingDelay="40"
          value=""/>
    <TEXT id="albumCenter" left="{L['center_text_x']}" top="{L['center_album_y']}" width="{L['center_text_w']}" height="{L['center_album_h']}" zIndex="5"
          fontSize="{L['center_album_pt']}" foregroundColor="#808088"
          justification="center" scrollingAmount="1" scrollingDelay="45"
          value=""/>
  </SUBVIEW>

  <!-- =========================================================
       LAYOUT 2: CLASSIC SPOTIFY DESKTOP FULLSCREEN (Left Cover)
       ========================================================= -->
  <SUBVIEW id="layoutWide" left="0" top="0" width="{L['w']}" height="{L['hero_h']}" zIndex="2" visible="false" passThrough="true">
    <SUBVIEW id="shadowWide" left="{L['wide_shadow_x']}" top="{L['wide_shadow_y']}" width="{L['wide_shadow_sz']}" height="{L['wide_shadow_sz']}" zIndex="1"
             backgroundImage="cover_shadow_wide.png" passThrough="true"/>
    <SUBVIEW id="artBackWide" left="{L['wide_x']}" top="{L['wide_y']}" width="{L['wide_size']}" height="{L['wide_size']}" zIndex="2"
             backgroundColor="#1c1c20" passThrough="true"/>
    <SUBVIEW id="artWide" left="{L['wide_x']}" top="{L['wide_y']}" width="{L['wide_size']}" height="{L['wide_size']}" zIndex="3"
             backgroundImage="wmpimage_albumart" passThrough="true"/>
    <SUBVIEW id="rimWide" left="{L['wide_x']}" top="{L['wide_y']}" width="{L['wide_size']}" height="{L['wide_size']}" zIndex="4"
             backgroundImage="cover_rim_wide.png" passThrough="true"/>

    <TEXT id="titleWide" left="{L['wide_text_x']}" top="{L['wide_title_y']}" width="{L['wide_text_w']}" height="{L['wide_title_h']}" zIndex="5"
          fontSize="{L['wide_title_pt']}" fontStyle="bold" foregroundColor="#ffffff"
          justification="left" scrollingAmount="1" scrollingDelay="35"
          value=""/>
    <TEXT id="artistWide" left="{L['wide_text_x']}" top="{L['wide_artist_y']}" width="{L['wide_text_w']}" height="{L['wide_artist_h']}" zIndex="5"
          fontSize="{L['wide_artist_pt']}" foregroundColor="#b3b3b3"
          justification="left" scrollingAmount="1" scrollingDelay="40"
          value=""/>
    <TEXT id="albumWide" left="{L['wide_text_x']}" top="{L['wide_album_y']}" width="{L['wide_text_w']}" height="{L['wide_album_h']}" zIndex="5"
          fontSize="{L['wide_album_pt']}" foregroundColor="#808088"
          justification="left" scrollingAmount="1" scrollingDelay="45"
          value=""/>
  </SUBVIEW>

  <!-- =========================================================
       SPOTIFY BOTTOM CONTROL DECK
       ========================================================= -->
  <TEXT id="elapsedTime" left="{L['margin_x']}" top="{L['time_y']}" width="{L['time_w']}" height="{L['time_h']}" zIndex="10"
        fontSize="{L['time_pt']}" foregroundColor="#b3b3b3" justification="right"
        value="wmpprop:player.controls.currentPositionString"/>

  <SEEKSLIDER id="seekBar" left="{L['seek_x']}" top="{L['seek_y']}" width="{L['seek_w']}" height="{L['seek_h']}" zIndex="10"
              borderSize="{L['seek_border']}" slide="false" cursor="hand"
              backgroundImage="seek_back.png"
              foregroundImage="seek_fill.png"
              foregroundHoverImage="seek_fill_hover.png"
              thumbImage="thumb_hidden.png"
              thumbHoverImage="thumb_hover.png"
              thumbDownImage="thumb_hover.png"/>

  <TEXT id="totalTime" left="{L['total_time_x']}" top="{L['time_y']}" width="{L['time_w']}" height="{L['time_h']}" zIndex="10"
        fontSize="{L['time_pt']}" foregroundColor="#b3b3b3" justification="left"
        value="wmpprop:player.currentMedia.durationString"/>

  <!-- Left Utilities: Switch Layout + Background Color Picker -->
  <BUTTON id="layoutButton" left="{L['layout_x']}" top="{L['layout_y']}" width="{L['util_sz']}" height="{L['util_sz']}" zIndex="10"
          cursor="hand" onClick="toggleLayout();"
          upToolTip="Switch layout (Centered / Spotify Desktop)"
          image="layout_wide.png" hoverImage="layout_wide_hover.png" downImage="layout_wide_hover.png"/>

  <BUTTON id="themeButton" left="{L['theme_x']}" top="{L['theme_y']}" width="{L['util_sz']}" height="{L['util_sz']}" zIndex="10"
          cursor="hand" onClick="toggleColorPanel();"
          upToolTip="Background color"
          image="palette.png" hoverImage="palette_hover.png" downImage="palette_hover.png"/>

  <!-- Center Transport Controls -->
  <SHUFFLEBUTTON id="shuffleButton" left="{L['shuffle_x']}" top="{L['shuffle_y']}" width="{L['mode_sz']}" height="{L['mode_sz']}" zIndex="10"
                 cursor="hand"
                 image="shuffle.png" hoverImage="shuffle_hover.png"
                 downImage="shuffle_on.png" hoverDownImage="shuffle_on_hover.png"/>

  <PREVBUTTON id="prevButton" left="{L['prev_x']}" top="{L['prev_y']}" width="{L['skip_sz']}" height="{L['skip_sz']}" zIndex="10"
              cursor="hand"
              image="prev.png" hoverImage="prev_hover.png"
              downImage="prev_down.png" disabledImage="prev_off.png"/>

  <PLAYBUTTON id="playButton" left="{L['play_x']}" top="{L['play_y']}" width="{L['play_sz']}" height="{L['play_sz']}" zIndex="10"
              cursor="hand"
              image="play.png" hoverImage="play_hover.png"
              downImage="play_down.png" disabledImage="play_off.png"/>

  <PAUSEBUTTON id="pauseButton" left="{L['play_x']}" top="{L['play_y']}" width="{L['play_sz']}" height="{L['play_sz']}" zIndex="10"
               visible="false" cursor="hand"
               image="pause.png" hoverImage="pause_hover.png"
               downImage="pause_down.png" disabledImage="pause_off.png"/>

  <NEXTBUTTON id="nextButton" left="{L['next_x']}" top="{L['next_y']}" width="{L['skip_sz']}" height="{L['skip_sz']}" zIndex="10"
              cursor="hand"
              image="next.png" hoverImage="next_hover.png"
              downImage="next_down.png" disabledImage="next_off.png"/>

  <REPEATBUTTON id="repeatButton" left="{L['repeat_x']}" top="{L['repeat_y']}" width="{L['mode_sz']}" height="{L['mode_sz']}" zIndex="10"
                cursor="hand"
                image="repeat.png" hoverImage="repeat_hover.png"
                downImage="repeat_on.png" hoverDownImage="repeat_on_hover.png"/>

  <!-- Right Utilities: Mute + Volume + Exit Fullscreen -->
  <MUTEBUTTON id="muteButton" left="{L['mute_x']}" top="{L['mute_y']}" width="{L['mute_sz']}" height="{L['mute_sz']}" zIndex="10"
              cursor="hand" enabled="wmpprop:player.settings.isAvailable('Mute')"
              image="speaker.png" hoverImage="speaker_hover.png"
              downImage="speaker_muted.png" hoverDownImage="speaker_muted_hover.png"
              disabledImage="speaker_off.png"/>

  <VOLUMESLIDER id="volumeBar" left="{L['vol_x']}" top="{L['vol_y']}" width="{L['vol_w']}" height="{L['vol_h']}" zIndex="10"
                borderSize="{L['seek_border']}" slide="false" cursor="hand"
                enabled="wmpprop:player.settings.isAvailable('Volume')"
                backgroundImage="vol_back.png"
                foregroundImage="vol_fill.png"
                foregroundHoverImage="vol_fill_hover.png"
                disabledImage="vol_off.png"
                thumbImage="thumb_hidden.png"
                thumbHoverImage="thumb_hover.png"
                thumbDownImage="thumb_hover.png"/>

  <RETURNBUTTON id="returnButton" left="{L['exit_x']}" top="{L['exit_y']}" width="{L['util_sz']}" height="{L['util_sz']}" zIndex="10"
                cursor="hand"
                upToolTip="Exit full screen (Esc / Ctrl+M)"
                image="exit_fs.png" hoverImage="exit_fs_hover.png" downImage="exit_fs_down.png"/>

  <!-- =========================================================
       FLOATING BACKGROUND COLOR PICKER POPOVER
       ========================================================= -->
  <SUBVIEW id="colorPanel" left="{L['cp_x']}" top="{L['cp_y']}" width="{L['cp_w']}" height="{L['cp_h']}" zIndex="30"
           visible="false" backgroundImage="color_panel_bg.png">
    <TEXT id="colorPanelTitle" left="{L['cp_hdr_x']}" top="{L['cp_hdr_y']}" width="{L['cp_hdr_w']}" height="{L['cp_hdr_h']}"
          fontSize="{L['cp_hdr_pt']}" fontStyle="bold" foregroundColor="#a7a7a7"
          value="BACKGROUND COLOR"/>
    <BUTTON id="closeColorBtn" left="{L['cp_close_x']}" top="{L['cp_close_y']}" width="{L['cp_close_sz']}" height="{L['cp_close_sz']}"
            cursor="hand" onClick="closeColorPanel();" upToolTip="Close"
            image="close_x.png" hoverImage="close_x_hover.png" downImage="close_x_hover.png"/>

{swatches_xml}

    <!-- Custom color input + Apply + Gradient/Flat toggle -->
    <SUBVIEW id="hexInputFrame" left="{L['sw_left']}" top="{L['custom_y']}" width="{L['edit_bg_w']}" height="{L['btn_h']}"
             backgroundImage="edit_box_bg.png" passThrough="true"/>
    <EDITBOX id="hexInput" left="{L['edit_x']}" top="{L['edit_y']}" width="{L['edit_w']}" height="{L['edit_h']}"
             backgroundColor="#262630" foregroundColor="#ffffff"
             fontSize="{L['edit_pt']}" textLimit="24" value="{default_bg}"
             onKeyDown="onHexKey();"/>

    <BUTTON id="applyColorBtn" left="{L['apply_x']}" top="{L['custom_y']}" width="{L['apply_w']}" height="{L['btn_h']}"
            cursor="hand" onClick="applyCustomColor();" upToolTip="Apply custom color"
            image="btn_apply.png" hoverImage="btn_apply_hover.png" downImage="btn_apply_down.png"/>
    <TEXT id="applyColorLabel" left="{L['apply_x']}" top="{L['apply_lbl_y']}" width="{L['apply_w']}" height="{L['edit_h']}"
          fontSize="{L['btn_pt']}" fontStyle="bold" foregroundColor="#0e0e10"
          justification="center" passThrough="true" value="Apply"/>

    <BUTTON id="styleToggleBtn" left="{L['style_x']}" top="{L['custom_y']}" width="{L['style_w']}" height="{L['btn_h']}"
            cursor="hand" onClick="toggleGradient();" upToolTip="Switch between subtle gradient and flat solid color"
            image="btn_pill.png" hoverImage="btn_pill_hover.png" downImage="btn_pill_hover.png"/>
    <TEXT id="styleToggleLabel" left="{L['style_x']}" top="{L['apply_lbl_y']}" width="{L['style_w']}" height="{L['edit_h']}"
          fontSize="{L['btn_pt']}" foregroundColor="#e4e4ec"
          justification="center" passThrough="true" value="Gradient"/>

    <TEXT id="colorHint" left="{L['sw_left']}" top="{L['hint_y']}" width="{L['hint_w']}" height="{L['hint_h']}"
          fontSize="{L['hint_pt']}" foregroundColor="#8a8a94"
          value="Type any hex (#ff85b3) or name (pink, blue, white)"/>
  </SUBVIEW>

</VIEW>
</THEME>
"""


def default_skins_dir() -> Path | None:
    """Detect Spotifast's local skins folder (Flatpak, native Linux, macOS, Windows)."""
    sys_name = platform.system()
    home = Path.home()
    if sys_name == "Linux":
        flatpak = home / ".var/app/rocks.spotifast.Spotifast/config/spotifast"
        if flatpak.exists():
            return flatpak / "skins"
        return home / ".config/spotifast/skins"
    if sys_name == "Darwin":
        return home / "Library/Application Support/me.paolino.spotifast/skins"
    if sys_name == "Windows":
        return home / "AppData/Roaming/paolino/spotifast/config/skins"
    return None


def generate_icon_set(assets: Path, L: dict[str, int | float], u: float, light_mode: bool) -> None:
    """Generate all icons & sliders for either dark background (light ink) or light background (dark ink)."""
    s = "_dark" if light_mode else ""

    if light_mode:
        fg = INK_DARK
        fg_down = (72, 72, 80)
        muted = MUTED_DARK
        dim = DIM_DARK
        disc_bg = INK_DARK
        disc_bg_down = (56, 56, 64)
        disc_bg_off = (176, 176, 184, 180)
        disc_icon = WHITE
        disc_icon_off = (242, 242, 246, 255)
        green = SPOTIFY_GREEN_DEEP
        green_hov = SPOTIFY_GREEN
        track_bg = (0, 0, 0, 38)
        track_off = (0, 0, 0, 24)
        rim_col = (0, 0, 0, 28)
    else:
        fg = WHITE
        fg_down = (150, 150, 154)
        muted = MUTED_LIGHT
        dim = DIM_LIGHT
        disc_bg = WHITE
        disc_bg_down = (212, 212, 216)
        disc_bg_off = (110, 110, 114, 180)
        disc_icon = INK_DARK
        disc_icon_off = (24, 24, 26, 255)
        green = SPOTIFY_GREEN
        green_hov = SPOTIFY_GREEN_HOVER
        track_bg = (255, 255, 255, 58)
        track_off = (255, 255, 255, 28)
        rim_col = (255, 255, 255, 28)

    # Cover rims
    make_cover_rim(L["center_size"], rim_col).save(assets / f"cover_rim_center{s}.png", optimize=True)
    make_cover_rim(L["wide_size"], rim_col).save(assets / f"cover_rim_wide{s}.png", optimize=True)

    # Exact-width sliders
    make_slider_bar(L["seek_w"], L["seek_h"], L["seek_bar_h"], track_bg).save(assets / f"seek_back{s}.png", optimize=True)
    make_slider_bar(L["seek_w"], L["seek_h"], L["seek_bar_h"], (*fg, 255)).save(assets / f"seek_fill{s}.png", optimize=True)
    make_slider_bar(L["seek_w"], L["seek_h"], L["seek_bar_h"], (*green, 255)).save(assets / f"seek_fill_hover{s}.png", optimize=True)

    make_slider_bar(L["vol_w"], L["vol_h"], L["vol_bar_h"], track_bg).save(assets / f"vol_back{s}.png", optimize=True)
    make_slider_bar(L["vol_w"], L["vol_h"], L["vol_bar_h"], (*fg, 255)).save(assets / f"vol_fill{s}.png", optimize=True)
    make_slider_bar(L["vol_w"], L["vol_h"], L["vol_bar_h"], (*green, 255)).save(assets / f"vol_fill_hover{s}.png", optimize=True)
    make_slider_bar(L["vol_w"], L["vol_h"], L["vol_bar_h"], track_off).save(assets / f"vol_off{s}.png", optimize=True)

    make_thumb(L["seek_h"], sc(14, u), (*fg, 255)).save(assets / f"thumb_hover{s}.png", optimize=True)

    # Play / Pause
    p_sz = L["play_sz"]
    c_rest, c_hov, c_down = sc(60, u), sc(64, u), sc(58, u)
    make_play_button(p_sz, c_rest, (*disc_bg, 255), (*disc_icon, 255)).save(assets / f"play{s}.png", optimize=True)
    make_play_button(p_sz, c_hov, (*disc_bg, 255), (*disc_icon, 255)).save(assets / f"play_hover{s}.png", optimize=True)
    make_play_button(p_sz, c_down, (*disc_bg_down, 255), (*disc_icon, 255)).save(assets / f"play_down{s}.png", optimize=True)
    make_play_button(p_sz, c_rest, disc_bg_off, disc_icon_off).save(assets / f"play_off{s}.png", optimize=True)

    make_pause_button(p_sz, c_rest, (*disc_bg, 255), (*disc_icon, 255)).save(assets / f"pause{s}.png", optimize=True)
    make_pause_button(p_sz, c_hov, (*disc_bg, 255), (*disc_icon, 255)).save(assets / f"pause_hover{s}.png", optimize=True)
    make_pause_button(p_sz, c_down, (*disc_bg_down, 255), (*disc_icon, 255)).save(assets / f"pause_down{s}.png", optimize=True)
    make_pause_button(p_sz, c_rest, disc_bg_off, disc_icon_off).save(assets / f"pause_off{s}.png", optimize=True)

    # Skip
    s_sz = L["skip_sz"]
    make_skip_button(s_sz, -1, (*muted, 255), u).save(assets / f"prev{s}.png", optimize=True)
    make_skip_button(s_sz, -1, (*fg, 255), u).save(assets / f"prev_hover{s}.png", optimize=True)
    make_skip_button(s_sz, -1, (*fg_down, 255), u).save(assets / f"prev_down{s}.png", optimize=True)
    make_skip_button(s_sz, -1, (*dim, 160), u).save(assets / f"prev_off{s}.png", optimize=True)

    make_skip_button(s_sz, +1, (*muted, 255), u).save(assets / f"next{s}.png", optimize=True)
    make_skip_button(s_sz, +1, (*fg, 255), u).save(assets / f"next_hover{s}.png", optimize=True)
    make_skip_button(s_sz, +1, (*fg_down, 255), u).save(assets / f"next_down{s}.png", optimize=True)
    make_skip_button(s_sz, +1, (*dim, 160), u).save(assets / f"next_off{s}.png", optimize=True)

    # Shuffle / Repeat
    m_sz = L["mode_sz"]
    make_shuffle_button(m_sz, (*muted, 255), u, False).save(assets / f"shuffle{s}.png", optimize=True)
    make_shuffle_button(m_sz, (*fg, 255), u, False).save(assets / f"shuffle_hover{s}.png", optimize=True)
    make_shuffle_button(m_sz, (*green, 255), u, True).save(assets / f"shuffle_on{s}.png", optimize=True)
    make_shuffle_button(m_sz, (*green_hov, 255), u, True).save(assets / f"shuffle_on_hover{s}.png", optimize=True)

    make_repeat_button(m_sz, (*muted, 255), u, False).save(assets / f"repeat{s}.png", optimize=True)
    make_repeat_button(m_sz, (*fg, 255), u, False).save(assets / f"repeat_hover{s}.png", optimize=True)
    make_repeat_button(m_sz, (*green, 255), u, True).save(assets / f"repeat_on{s}.png", optimize=True)
    make_repeat_button(m_sz, (*green_hov, 255), u, True).save(assets / f"repeat_on_hover{s}.png", optimize=True)

    # Mute / Speaker
    mu_sz = L["mute_sz"]
    make_speaker_button(mu_sz, (*muted, 255), u, False).save(assets / f"speaker{s}.png", optimize=True)
    make_speaker_button(mu_sz, (*fg, 255), u, False).save(assets / f"speaker_hover{s}.png", optimize=True)
    make_speaker_button(mu_sz, (*green, 255), u, True).save(assets / f"speaker_muted{s}.png", optimize=True)
    make_speaker_button(mu_sz, (*green_hov, 255), u, True).save(assets / f"speaker_muted_hover{s}.png", optimize=True)
    make_speaker_button(mu_sz, (*dim, 140), u, False).save(assets / f"speaker_off{s}.png", optimize=True)

    # Utilities
    u_sz = L["util_sz"]
    make_exit_fullscreen_button(u_sz, (*muted, 255), u).save(assets / f"exit_fs{s}.png", optimize=True)
    make_exit_fullscreen_button(u_sz, (*fg, 255), u).save(assets / f"exit_fs_hover{s}.png", optimize=True)
    make_exit_fullscreen_button(u_sz, (*fg_down, 255), u).save(assets / f"exit_fs_down{s}.png", optimize=True)

    make_layout_button(u_sz, (*muted, 255), u, True).save(assets / f"layout_wide{s}.png", optimize=True)
    make_layout_button(u_sz, (*fg, 255), u, True).save(assets / f"layout_wide_hover{s}.png", optimize=True)
    make_layout_button(u_sz, (*muted, 255), u, False).save(assets / f"layout_center{s}.png", optimize=True)
    make_layout_button(u_sz, (*fg, 255), u, False).save(assets / f"layout_center_hover{s}.png", optimize=True)

    make_palette_button(u_sz, (*muted, 255), u).save(assets / f"palette{s}.png", optimize=True)
    make_palette_button(u_sz, (*fg, 255), u).save(assets / f"palette_hover{s}.png", optimize=True)


def build_skin(
    width: int,
    height: int,
    wmz_path: Path,
    title_suffix: str = "",
    default_bg: str = "#141418",
    default_grad: bool = True,
) -> Path:
    if not (640 <= width <= 4096 and 480 <= height <= 4096):
        raise ValueError("Width must be 640..4096 and height must be 480..4096 (Spotifast WMP view limit).")

    L = compute_layout(width, height)
    u = float(L["u"])

    with tempfile.TemporaryDirectory(prefix="spotifast-skin-") as tmp:
        assets = Path(tmp)

        # Translucent ambient vignettes (for dark and light custom backgrounds)
        make_vignette(width, height, light_mode=False).save(assets / "bg_vignette_dark.png", optimize=True)
        make_vignette(width, height, light_mode=True).save(assets / "bg_vignette_light.png", optimize=True)

        # Cover shadows
        make_cover_shadow(L["center_size"], L["shadow_pad"], L["shadow_offset"], L["shadow_blur"]).save(
            assets / "cover_shadow_center.png", optimize=True
        )
        make_cover_shadow(L["wide_size"], L["shadow_pad"], L["shadow_offset"], L["shadow_blur"]).save(
            assets / "cover_shadow_wide.png", optimize=True
        )

        # Shared transparent thumb + green status dot
        make_thumb(L["seek_h"], 0, (*WHITE, 0)).save(assets / "thumb_hidden.png", optimize=True)
        make_spotify_dot(L["top_dot_sz"], u).save(assets / "spotify_dot.png", optimize=True)

        # Both dark-bg (light ink) and light-bg (dark ink) icon sets
        generate_icon_set(assets, L, u, light_mode=False)
        generate_icon_set(assets, L, u, light_mode=True)

        # Color picker popover assets
        make_panel_bg(L["cp_w"], L["cp_h"], u).save(assets / "color_panel_bg.png", optimize=True)
        make_close_x_button(L["cp_close_sz"], (*MUTED_LIGHT, 255), u).save(assets / "close_x.png", optimize=True)
        make_close_x_button(L["cp_close_sz"], (*WHITE, 255), u).save(assets / "close_x_hover.png", optimize=True)

        for sid, _label, _hex, rgb, _grad in COLOR_SWATCHES:
            make_swatch(L["sw_w"], L["sw_h"], rgb, u, hovered=False).save(assets / f"{sid}.png", optimize=True)
            make_swatch(L["sw_w"], L["sw_h"], rgb, u, hovered=True).save(assets / f"{sid}_hover.png", optimize=True)

        make_pill_button(L["edit_bg_w"], L["btn_h"], (38, 38, 48, 255), (255, 255, 255, 42), u).save(
            assets / "edit_box_bg.png", optimize=True
        )
        make_pill_button(L["apply_w"], L["btn_h"], (*SPOTIFY_GREEN, 255), None, u).save(
            assets / "btn_apply.png", optimize=True
        )
        make_pill_button(L["apply_w"], L["btn_h"], (*SPOTIFY_GREEN_HOVER, 255), None, u).save(
            assets / "btn_apply_hover.png", optimize=True
        )
        make_pill_button(L["apply_w"], L["btn_h"], (*SPOTIFY_GREEN_DEEP, 255), None, u).save(
            assets / "btn_apply_down.png", optimize=True
        )
        make_pill_button(L["style_w"], L["btn_h"], (46, 46, 56, 255), (255, 255, 255, 36), u).save(
            assets / "btn_pill.png", optimize=True
        )
        make_pill_button(L["style_w"], L["btn_h"], (64, 64, 78, 255), (255, 255, 255, 70), u).save(
            assets / "btn_pill_hover.png", optimize=True
        )

        # Write WMS & JS
        (assets / "fullscreen.wms").write_text(
            render_wms(L, default_bg=default_bg, title_suffix=title_suffix).strip() + "\n",
            encoding="utf-8",
        )
        js = (
            JS_SOURCE.replace("__DEFAULT_BG__", default_bg)
            .replace("__DEFAULT_GRAD__", "true" if default_grad else "false")
            .strip()
            + "\n"
        )
        (assets / "fullscreen.js").write_text(js, encoding="utf-8")

        wmz_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(wmz_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file in sorted(assets.iterdir()):
                if file.is_file():
                    zf.write(file, arcname=file.name)

    size_kb = wmz_path.stat().st_size / 1024
    print(f"Built {wmz_path.name} ({width}x{height}, {size_kb:.1f} KiB)")
    return wmz_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Spotify Fullscreen skin (.wmz) for Spotifast.")
    parser.add_argument("--width", type=int, default=1920, help="Skin width in pixels (default: 1920)")
    parser.add_argument("--height", type=int, default=1080, help="Skin height in pixels (default: 1080)")
    parser.add_argument("--bg", type=str, default="#141418", help="Default background color (default: #141418)")
    parser.add_argument("--flat", action="store_true", help="Start with flat solid background instead of subtle gradient")
    parser.add_argument("--output", type=Path, default=None, help="Output .wmz path")
    parser.add_argument("--all", action="store_true", help="Build all common resolution presets into dist/")
    parser.add_argument("--install", action="store_true", help="Copy the built skin into Spotifast's skins folder")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent

    if args.all:
        dist = root / "dist"
        for label, w, h in PRESETS:
            out = dist / f"Spotify-Fullscreen-{label}.wmz"
            build_skin(w, h, out, title_suffix=f" ({label})", default_bg=args.bg, default_grad=not args.flat)
        return

    out = args.output or (root / f"Spotify-Fullscreen-{args.width}x{args.height}.wmz")
    built = build_skin(args.width, args.height, out, default_bg=args.bg, default_grad=not args.flat)

    if args.install:
        skins_dir = default_skins_dir()
        if skins_dir is None:
            print("Could not detect Spotifast's skins directory automatically.")
            return
        skins_dir.mkdir(parents=True, exist_ok=True)
        dest = skins_dir / "Spotify Fullscreen.wmz"
        dest.write_bytes(built.read_bytes())
        print(f"Installed to {dest}")


if __name__ == "__main__":
    main()
