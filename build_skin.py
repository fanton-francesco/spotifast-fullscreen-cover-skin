#!/usr/bin/env python3
"""
Generator for the 'Spotify Fullscreen' Windows Media Player skin (.wmz)
for Spotifast — cover-only fullscreen mode without lyrics.

Usage:
  python3 build_skin.py                           # Builds 1920x1080
  python3 build_skin.py --width 2560 --height 1440
  python3 build_skin.py --all                     # Builds all common presets into dist/
  python3 build_skin.py --install                 # Also installs into Spotifast's skins folder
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

# Colors (Spotify Desktop Fullscreen palette)
SPOTIFY_GREEN = (29, 185, 84)
SPOTIFY_GREEN_HOVER = (30, 215, 96)
WHITE = (255, 255, 255)
MUTED = (179, 179, 179)       # #B3B3B3
DIM = (112, 112, 116)         # disabled state
BLACK = (14, 14, 16)


def sc(value: float, factor: float, minimum: int = 1) -> int:
    return max(minimum, int(round(value * factor)))


def make_background(width: int, height: int) -> Image.Image:
    """Create a smooth Spotify-style dark charcoal-to-black vignette background."""
    # Compute smooth gradient at reduced resolution, then upscale with bicubic interpolation.
    div = 4 if max(width, height) >= 2560 else 2
    sw, sh = max(64, width // div), max(64, height // div)
    img = Image.new("RGB", (sw, sh))
    px = img.load()

    cx, cy = sw * 0.5, sh * 0.36
    rx, ry = sw * 0.62, sh * 0.62

    for y in range(sh):
        ny = y / sh
        base_r = 25.0 * (1.0 - ny) + 10.0 * ny
        base_g = 25.0 * (1.0 - ny) + 10.0 * ny
        base_b = 29.0 * (1.0 - ny) + 12.0 * ny

        deck_t = max(0.0, (ny - 0.76) / 0.24)
        deck_dark = deck_t * deck_t * 4.5

        dy = (y - cy) / ry
        dy2 = dy * dy
        for x in range(sw):
            dx = (x - cx) / rx
            d = math.sqrt(dx * dx + dy2)
            glow = max(0.0, 1.0 - d)
            glow = glow * glow * (3.0 - 2.0 * glow)

            r = base_r + glow * 22.0 - deck_dark
            g = base_g + glow * 23.0 - deck_dark
            b = base_b + glow * 26.0 - deck_dark

            px[x, y] = (
                max(0, min(255, int(round(r)))),
                max(0, min(255, int(round(g)))),
                max(0, min(255, int(round(b)))),
            )

    return img.resize((width, height), Image.Resampling.BICUBIC)


def make_cover_shadow(size: int, pad: int, corner_radius: int, offset_y: int, blur: int) -> Image.Image:
    """Soft deep floating drop shadow behind the album art."""
    total = size + pad * 2
    img = Image.new("RGBA", (total, total), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    inset = max(2, pad // 16)
    rect = (pad + inset, pad + offset_y, pad + size - inset, pad + size + offset_y)
    draw.rounded_rectangle(rect, radius=corner_radius, fill=(0, 0, 0, 165))
    return img.filter(ImageFilter.GaussianBlur(radius=blur))


def make_cover_frame(bg: Image.Image, x: int, y: int, size: int, radius: int) -> Image.Image:
    """
    Pixel-exact rounded-corner overlay cropped from bg at (x, y) so album art
    renders with crisp antialiased rounded corners and a subtle 1px inner rim.
    """
    ss = 4 if size <= 800 else 2
    crop = bg.crop((x, y, x + size, y + size)).convert("RGBA")

    mask_hi = Image.new("L", (size * ss, size * ss), 255)
    d = ImageDraw.Draw(mask_hi)
    d.rounded_rectangle((0, 0, size * ss - 1, size * ss - 1), radius=radius * ss, fill=0)
    mask = mask_hi.resize((size, size), Image.Resampling.LANCZOS)

    frame = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    frame.paste(crop, (0, 0), mask)

    rim_hi = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    dr = ImageDraw.Draw(rim_hi)
    dr.rounded_rectangle(
        (2, 2, size * ss - 3, size * ss - 3),
        radius=radius * ss,
        outline=(255, 255, 255, 24),
        width=ss,
    )
    rim = rim_hi.resize((size, size), Image.Resampling.LANCZOS)
    return Image.alpha_composite(frame, rim)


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
        d.ellipse((cx - r, cy - r + 1 * s, cx + r, cy + r + 1 * s), fill=(0, 0, 0, 80))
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


def make_spotify_dot(size: int, u: float) -> Image.Image:
    def draw_fn(d: ImageDraw.ImageDraw, w: int, h: int, s: int):
        cx, cy = w / 2.0, h / 2.0
        d.ellipse((cx - 5 * u * s, cy - 5 * u * s, cx + 5 * u * s, cy + 5 * u * s), fill=(*SPOTIFY_GREEN, 55))
        d.ellipse((cx - 3 * u * s, cy - 3 * u * s, cx + 3 * u * s, cy + 3 * u * s), fill=(*SPOTIFY_GREEN, 255))
    return supersample(size, size, draw_fn)


JS_SOURCE = """// Spotify Fullscreen skin controller for Spotifast.

var PLAYING = 3, BUFFERING = 6, WAITING = 7, TRANSITIONING = 9;
var wideMode = false;

function boot() {
    wideMode = theme.loadPreference("layout") == "wide";
    applyLayout();
    followPlayer();
}

function isSounding() {
    var st = player.playState;
    return st == PLAYING || st == BUFFERING || st == WAITING || st == TRANSITIONING;
}

function applyLayout() {
    layoutCenter.visible = !wideMode;
    layoutWide.visible = wideMode;
    if (wideMode) {
        layoutButton.image = "layout_center.png";
        layoutButton.hoverImage = "layout_center_hover.png";
        layoutButton.downImage = "layout_center_hover.png";
    } else {
        layoutButton.image = "layout_wide.png";
        layoutButton.hoverImage = "layout_wide_hover.png";
        layoutButton.downImage = "layout_wide_hover.png";
    }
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

function onKey() {
    // Esc returns smoothly to the main Spotifast window
    if (event.keyCode == 27) {
        view.returnToMediaCenter();
    }
}
"""


def compute_layout(width: int, height: int) -> dict[str, int | float]:
    """Compute proportional Spotify Fullscreen geometry for any resolution up to 4096x4096."""
    u = min(width / 1920.0, height / 1080.0)
    margin_x = sc(80, u)

    # Bottom control deck anchored to bottom of screen
    deck_y = height - sc(211, u)  # 869 at 1080p
    ctrl_center_y = height - sc(122, u)  # 958 at 1080p

    hero_h = deck_y - sc(24, u)

    # Centered layout
    center_size = sc(560, u)
    center_x = (width - center_size) // 2
    center_y = max(sc(76, u), (deck_y - sc(245, u) - center_size) // 2 + sc(32, u))

    # Wide (Classic Spotify Desktop) layout — keep horizontally balanced even on ultrawide
    wide_size = sc(520, u)
    wide_group_w = min(width - margin_x * 2, sc(1640, u))
    wide_x = (width - wide_group_w) // 2
    wide_y = max(sc(96, u), deck_y - sc(133, u) - wide_size)
    wide_text_x = wide_x + wide_size + sc(64, u)
    wide_text_w = (wide_x + wide_group_w) - wide_text_x

    # Text block in centered layout
    center_text_w = min(width - sc(160, u), sc(1480, u))
    center_text_x = (width - center_text_w) // 2

    # Seek bar & timestamps
    time_w = sc(68, u)
    time_gap = sc(16, u)
    seek_x = margin_x + time_w + time_gap
    seek_w = width - 2 * seek_x
    seek_h = sc(16, u)
    total_time_x = seek_x + seek_w + time_gap

    # Transport buttons centered around width // 2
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

    shadow_pad = sc(64, u)
    corner_r = sc(14, u)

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
        # Shadow & rounded frame
        "shadow_pad": shadow_pad,
        "shadow_offset": sc(18, u),
        "shadow_blur": sc(28, u),
        "corner_r": corner_r,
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
    }


def render_wms(L: dict[str, int | float], title_suffix: str = "") -> str:
    skin_title = f"Spotify Fullscreen{title_suffix}"
    return f"""<!--
  {skin_title} — Cover-only fullscreen skin for Spotifast ({L['w']}x{L['h']}).
  Press Esc or Ctrl+M (or click the bottom-right exit icon) to return to the main window.
  Click the bottom-left layout icon to switch between Centered Cover and Classic Spotify Desktop layouts.
-->
<THEME title="{skin_title}" author="fanton-francesco" copyright="MIT License">
<VIEW id="main" width="{L['w']}" height="{L['h']}" titleBar="false" resizable="false"
      backgroundImage="bg.png" scriptFile="fullscreen.js"
      onLoad="boot();" onKeyDown="onKey();">

  <PLAYER playState_onChange="followPlayer();" currentMedia_onChange="followPlayer();"/>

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
    <SUBVIEW id="frameCenter" left="{L['center_x']}" top="{L['center_y']}" width="{L['center_size']}" height="{L['center_size']}" zIndex="4"
             backgroundImage="cover_frame_center.png" passThrough="true"/>

    <TEXT id="titleCenter" left="{L['center_text_x']}" top="{L['center_title_y']}" width="{L['center_text_w']}" height="{L['center_title_h']}" zIndex="5"
          fontSize="{L['center_title_pt']}" fontStyle="bold" foregroundColor="#ffffff"
          justification="center" scrollingAmount="1" scrollingDelay="35"
          value=""/>
    <TEXT id="artistCenter" left="{L['center_text_x']}" top="{L['center_artist_y']}" width="{L['center_text_w']}" height="{L['center_artist_h']}" zIndex="5"
          fontSize="{L['center_artist_pt']}" foregroundColor="#b3b3b3"
          justification="center" scrollingAmount="1" scrollingDelay="40"
          value=""/>
    <TEXT id="albumCenter" left="{L['center_text_x']}" top="{L['center_album_y']}" width="{L['center_text_w']}" height="{L['center_album_h']}" zIndex="5"
          fontSize="{L['center_album_pt']}" foregroundColor="#78787d"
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
    <SUBVIEW id="frameWide" left="{L['wide_x']}" top="{L['wide_y']}" width="{L['wide_size']}" height="{L['wide_size']}" zIndex="4"
             backgroundImage="cover_frame_wide.png" passThrough="true"/>

    <TEXT id="titleWide" left="{L['wide_text_x']}" top="{L['wide_title_y']}" width="{L['wide_text_w']}" height="{L['wide_title_h']}" zIndex="5"
          fontSize="{L['wide_title_pt']}" fontStyle="bold" foregroundColor="#ffffff"
          justification="left" scrollingAmount="1" scrollingDelay="35"
          value=""/>
    <TEXT id="artistWide" left="{L['wide_text_x']}" top="{L['wide_artist_y']}" width="{L['wide_text_w']}" height="{L['wide_artist_h']}" zIndex="5"
          fontSize="{L['wide_artist_pt']}" foregroundColor="#b3b3b3"
          justification="left" scrollingAmount="1" scrollingDelay="40"
          value=""/>
    <TEXT id="albumWide" left="{L['wide_text_x']}" top="{L['wide_album_y']}" width="{L['wide_text_w']}" height="{L['wide_album_h']}" zIndex="5"
          fontSize="{L['wide_album_pt']}" foregroundColor="#78787d"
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

  <!-- Left Utility: Switch Layout (Centered <-> Spotify Desktop) -->
  <BUTTON id="layoutButton" left="{L['layout_x']}" top="{L['layout_y']}" width="{L['util_sz']}" height="{L['util_sz']}" zIndex="10"
          cursor="hand" onClick="toggleLayout();"
          upToolTip="Switch layout (Centered / Spotify Desktop)"
          image="layout_wide.png" hoverImage="layout_wide_hover.png" downImage="layout_wide_hover.png"/>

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
              cursor="hand"
              image="speaker.png" hoverImage="speaker_hover.png"
              downImage="speaker_muted.png" hoverDownImage="speaker_muted_hover.png"/>

  <VOLUMESLIDER id="volumeBar" left="{L['vol_x']}" top="{L['vol_y']}" width="{L['vol_w']}" height="{L['vol_h']}" zIndex="10"
                borderSize="{L['seek_border']}" slide="false" cursor="hand"
                backgroundImage="vol_back.png"
                foregroundImage="vol_fill.png"
                foregroundHoverImage="vol_fill_hover.png"
                thumbImage="thumb_hidden.png"
                thumbHoverImage="thumb_hover.png"
                thumbDownImage="thumb_hover.png"/>

  <RETURNBUTTON id="returnButton" left="{L['exit_x']}" top="{L['exit_y']}" width="{L['util_sz']}" height="{L['util_sz']}" zIndex="10"
                cursor="hand"
                upToolTip="Exit full screen (Esc / Ctrl+M)"
                image="exit_fs.png" hoverImage="exit_fs_hover.png" downImage="exit_fs_down.png"/>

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
        appdata = Path.home() / "AppData/Roaming"
        return appdata / "paolino/spotifast/config/skins"
    return None


def build_skin(width: int, height: int, wmz_path: Path, title_suffix: str = "") -> Path:
    if not (640 <= width <= 4096 and 480 <= height <= 4096):
        raise ValueError("Width must be 640..4096 and height must be 480..4096 (Spotifast WMP view limit).")

    L = compute_layout(width, height)
    u = float(L["u"])

    with tempfile.TemporaryDirectory(prefix="spotifast-skin-") as tmp:
        assets = Path(tmp)

        bg = make_background(width, height)
        bg.save(assets / "bg.png", optimize=True)

        make_cover_shadow(
            L["center_size"], L["shadow_pad"], L["corner_r"], L["shadow_offset"], L["shadow_blur"]
        ).save(assets / "cover_shadow_center.png", optimize=True)
        make_cover_shadow(
            L["wide_size"], L["shadow_pad"], L["corner_r"], L["shadow_offset"], L["shadow_blur"]
        ).save(assets / "cover_shadow_wide.png", optimize=True)
        make_cover_frame(bg, L["center_x"], L["center_y"], L["center_size"], L["corner_r"]).save(
            assets / "cover_frame_center.png", optimize=True
        )
        make_cover_frame(bg, L["wide_x"], L["wide_y"], L["wide_size"], L["corner_r"]).save(
            assets / "cover_frame_wide.png", optimize=True
        )

        # Exact-width sliders (single draw, zero tiling seams)
        make_slider_bar(L["seek_w"], L["seek_h"], L["seek_bar_h"], (255, 255, 255, 58)).save(
            assets / "seek_back.png", optimize=True
        )
        make_slider_bar(L["seek_w"], L["seek_h"], L["seek_bar_h"], (*WHITE, 255)).save(
            assets / "seek_fill.png", optimize=True
        )
        make_slider_bar(L["seek_w"], L["seek_h"], L["seek_bar_h"], (*SPOTIFY_GREEN, 255)).save(
            assets / "seek_fill_hover.png", optimize=True
        )

        make_slider_bar(L["vol_w"], L["vol_h"], L["vol_bar_h"], (255, 255, 255, 58)).save(
            assets / "vol_back.png", optimize=True
        )
        make_slider_bar(L["vol_w"], L["vol_h"], L["vol_bar_h"], (*WHITE, 255)).save(
            assets / "vol_fill.png", optimize=True
        )
        make_slider_bar(L["vol_w"], L["vol_h"], L["vol_bar_h"], (*SPOTIFY_GREEN, 255)).save(
            assets / "vol_fill_hover.png", optimize=True
        )

        make_thumb(L["seek_h"], 0, (*WHITE, 0)).save(assets / "thumb_hidden.png", optimize=True)
        make_thumb(L["seek_h"], sc(14, u), (*WHITE, 255)).save(assets / "thumb_hover.png", optimize=True)

        make_spotify_dot(L["top_dot_sz"], u).save(assets / "spotify_dot.png", optimize=True)

        # Play / Pause
        p_sz = L["play_sz"]
        c_rest, c_hov, c_down = sc(60, u), sc(64, u), sc(58, u)
        make_play_button(p_sz, c_rest, (*WHITE, 255), (*BLACK, 255)).save(assets / "play.png", optimize=True)
        make_play_button(p_sz, c_hov, (*WHITE, 255), (*BLACK, 255)).save(assets / "play_hover.png", optimize=True)
        make_play_button(p_sz, c_down, (212, 212, 216, 255), (*BLACK, 255)).save(assets / "play_down.png", optimize=True)
        make_play_button(p_sz, c_rest, (110, 110, 114, 180), (24, 24, 26, 255)).save(assets / "play_off.png", optimize=True)

        make_pause_button(p_sz, c_rest, (*WHITE, 255), (*BLACK, 255)).save(assets / "pause.png", optimize=True)
        make_pause_button(p_sz, c_hov, (*WHITE, 255), (*BLACK, 255)).save(assets / "pause_hover.png", optimize=True)
        make_pause_button(p_sz, c_down, (212, 212, 216, 255), (*BLACK, 255)).save(assets / "pause_down.png", optimize=True)
        make_pause_button(p_sz, c_rest, (110, 110, 114, 180), (24, 24, 26, 255)).save(assets / "pause_off.png", optimize=True)

        # Previous / Next
        s_sz = L["skip_sz"]
        make_skip_button(s_sz, -1, (*MUTED, 255), u).save(assets / "prev.png", optimize=True)
        make_skip_button(s_sz, -1, (*WHITE, 255), u).save(assets / "prev_hover.png", optimize=True)
        make_skip_button(s_sz, -1, (150, 150, 154, 255), u).save(assets / "prev_down.png", optimize=True)
        make_skip_button(s_sz, -1, (*DIM, 160), u).save(assets / "prev_off.png", optimize=True)

        make_skip_button(s_sz, +1, (*MUTED, 255), u).save(assets / "next.png", optimize=True)
        make_skip_button(s_sz, +1, (*WHITE, 255), u).save(assets / "next_hover.png", optimize=True)
        make_skip_button(s_sz, +1, (150, 150, 154, 255), u).save(assets / "next_down.png", optimize=True)
        make_skip_button(s_sz, +1, (*DIM, 160), u).save(assets / "next_off.png", optimize=True)

        # Shuffle / Repeat
        m_sz = L["mode_sz"]
        make_shuffle_button(m_sz, (*MUTED, 255), u, False).save(assets / "shuffle.png", optimize=True)
        make_shuffle_button(m_sz, (*WHITE, 255), u, False).save(assets / "shuffle_hover.png", optimize=True)
        make_shuffle_button(m_sz, (*SPOTIFY_GREEN, 255), u, True).save(assets / "shuffle_on.png", optimize=True)
        make_shuffle_button(m_sz, (*SPOTIFY_GREEN_HOVER, 255), u, True).save(assets / "shuffle_on_hover.png", optimize=True)

        make_repeat_button(m_sz, (*MUTED, 255), u, False).save(assets / "repeat.png", optimize=True)
        make_repeat_button(m_sz, (*WHITE, 255), u, False).save(assets / "repeat_hover.png", optimize=True)
        make_repeat_button(m_sz, (*SPOTIFY_GREEN, 255), u, True).save(assets / "repeat_on.png", optimize=True)
        make_repeat_button(m_sz, (*SPOTIFY_GREEN_HOVER, 255), u, True).save(assets / "repeat_on_hover.png", optimize=True)

        # Mute / Speaker
        mu_sz = L["mute_sz"]
        make_speaker_button(mu_sz, (*MUTED, 255), u, False).save(assets / "speaker.png", optimize=True)
        make_speaker_button(mu_sz, (*WHITE, 255), u, False).save(assets / "speaker_hover.png", optimize=True)
        make_speaker_button(mu_sz, (*SPOTIFY_GREEN, 255), u, True).save(assets / "speaker_muted.png", optimize=True)
        make_speaker_button(mu_sz, (*SPOTIFY_GREEN_HOVER, 255), u, True).save(assets / "speaker_muted_hover.png", optimize=True)

        # Exit Fullscreen / Layout Switch
        u_sz = L["util_sz"]
        make_exit_fullscreen_button(u_sz, (*MUTED, 255), u).save(assets / "exit_fs.png", optimize=True)
        make_exit_fullscreen_button(u_sz, (*WHITE, 255), u).save(assets / "exit_fs_hover.png", optimize=True)
        make_exit_fullscreen_button(u_sz, (150, 150, 154, 255), u).save(assets / "exit_fs_down.png", optimize=True)

        make_layout_button(u_sz, (*MUTED, 255), u, True).save(assets / "layout_wide.png", optimize=True)
        make_layout_button(u_sz, (*WHITE, 255), u, True).save(assets / "layout_wide_hover.png", optimize=True)
        make_layout_button(u_sz, (*MUTED, 255), u, False).save(assets / "layout_center.png", optimize=True)
        make_layout_button(u_sz, (*WHITE, 255), u, False).save(assets / "layout_center_hover.png", optimize=True)

        (assets / "fullscreen.wms").write_text(render_wms(L, title_suffix).strip() + "\n", encoding="utf-8")
        (assets / "fullscreen.js").write_text(JS_SOURCE.strip() + "\n", encoding="utf-8")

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
    parser.add_argument("--output", type=Path, default=None, help="Output .wmz path")
    parser.add_argument("--all", action="store_true", help="Build all common resolution presets into dist/")
    parser.add_argument("--install", action="store_true", help="Copy the built skin into Spotifast's skins folder")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent

    if args.all:
        dist = root / "dist"
        for label, w, h in PRESETS:
            out = dist / f"Spotify-Fullscreen-{label}.wmz"
            build_skin(w, h, out, title_suffix=f" ({label})")
        return

    out = args.output or (root / f"Spotify-Fullscreen-{args.width}x{args.height}.wmz")
    built = build_skin(args.width, args.height, out)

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
