#!/usr/bin/env python3
"""Render preview PNGs of the 1.0.8 Time/HR page.

Mirrors source/RideView.mc drawTime(): same vertical anchors, same colon
block geometry, same BMFont advance widths pulled directly from
resources/fonts/digits.fnt and labels.fnt. Not a watch screenshot — a
pixel-faithful preview of what the Monkey C code draws at 260 x 260, the
plain fēnix 6 target.

The renderer prints a pixel bounding box for the composed time block and
the HR number and verifies both centre on x=130 within ±2 px. Writes to
/opt/cursor/artifacts/ by default (or $1).
"""

import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from gen_fonts import SEVEN, LABELS  # noqa: E402


def read_fnt(path):
    """Tiny BMFont parser. Returns {char: xadvance}."""
    out = {}
    for line in path.read_text().splitlines():
        if not line.startswith("char "):
            continue
        fields = dict(f.split("=") for f in line.split()[1:])
        cid = int(fields["id"])
        out[chr(cid)] = int(fields["xadvance"])
    return out


DIGITS_ADV = read_fnt(ROOT / "resources/fonts/digits.fnt")
LABELS_ADV = read_fnt(ROOT / "resources/fonts/labels.fnt")

DIGIT_H = 74  # lineHeight from digits.fnt
LABEL_H = 27  # lineHeight from labels.fnt
# Visual-centre offset — keep in sync with RideView.mc digitPad().
DIGIT_PAD = 3


def text_width(string, adv):
    return sum(adv[c] for c in string)


# ---- draw helpers that match RideView.mc ----

def draw_one_digit(draw, x, y, mask, color, t=6, w=40, h=70):
    """Draw one 7-segment glyph. Mirrors gen_fonts.draw_seven, but to an
    RGB ImageDraw with an explicit colour. The glyph origin (x, y) matches
    the BMFont bake: left pixel column at x, top at y, 40 px wide, 70 px tall."""
    mid = y + h // 2
    bot = y + h
    if mask[0]:
        draw.rectangle([x + t, y, x + w - t - 1, y + t - 1], fill=color)
    if mask[1]:
        draw.rectangle([x + w - t, y + t, x + w - 1, mid - 1], fill=color)
    if mask[2]:
        draw.rectangle([x + w - t, mid, x + w - 1, bot - t - 1], fill=color)
    if mask[3]:
        draw.rectangle([x + t, bot - t, x + w - t - 1, bot - 1], fill=color)
    if mask[4]:
        draw.rectangle([x, mid, x + t - 1, bot - t - 1], fill=color)
    if mask[5]:
        draw.rectangle([x, y + t, x + t - 1, mid - 1], fill=color)
    if mask[6]:
        draw.rectangle([x + t, mid - t // 2, x + w - t - 1, mid + t // 2 - 1], fill=color)


def draw_digits(draw, x_left, y_top, text, color):
    """Draw a 7-segment string left-aligned at (x_left, y_top). Each glyph
    sits at xoffset=1 inside its 48-px advance slot, matching digits.fnt."""
    x = x_left
    for ch in text:
        mask = SEVEN.get(ch, SEVEN["0"])
        # xoffset=1 inside the 48-wide advance slot. Glyph is 40 wide, 70 tall,
        # drawn at y_top + 2 inside the 74-tall line (yoffset=0 but y_top=2 in bake).
        draw_one_digit(draw, x + 1, y_top + 2, mask, color)
        x += DIGITS_ADV[ch]


def draw_labels(draw, x_left, y_top, text, color, scale=3):
    """Draw labels font (5x7 glyph at scale 3) left-aligned at (x_left, y_top)."""
    gw = 5 * scale
    advance = gw + scale  # 1-px gap at scale 3 → 18 px advance to match labels.fnt xadvance=21 roughly
    # The real labels font has xadvance=21. Our bake uses 21 (5*3 + 6px padding
    # around the glyph in cell_w=21). Use that in the preview.
    pitch = 21
    x = x_left + 3  # internal padding so glyph starts after the 3 px left pad
    for ch in text.upper():
        g = LABELS.get(ch, LABELS[" "])
        for ry, row in enumerate(g):
            for rx, bit in enumerate(row):
                if bit == "1":
                    draw.rectangle(
                        [x + rx * scale, y_top + 2 + ry * scale,
                         x + (rx + 1) * scale - 1, y_top + 2 + (ry + 1) * scale - 1],
                        fill=color,
                    )
        x += pitch


# ---- geometry helpers that mirror RideView.mc ----

def time_gap(h, digit_h):
    return digit_h // 5 if h >= 400 else 6


def rec_top(h):
    if h >= 400:
        return 20
    return 10 if h >= 260 else 6


def time_colon_block(digit_h):
    return 16 if digit_h >= 100 else 10


def time_colon_dot(digit_h):
    return 10 if digit_h >= 100 else 6


def time_colon_upper_y(digit_h):
    return digit_h * 7 // 24


def time_colon_lower_y(digit_h):
    return digit_h * 17 // 24 - time_colon_dot(digit_h) // 2


def time_ampm_gap(h):
    return 8 if h >= 400 else 4


def time_top_y(h, digit_h):
    return h // 2 - digit_h - time_gap(h, digit_h)


def hr_top_y(h, digit_h):
    return h // 2 + time_gap(h, digit_h)


def compact_top_y(h, digit_h):
    if h >= 400:
        return h - 60
    return h - 38


# ---- composer ----

def render_time(size, state):
    img = Image.new("RGB", (size, size), "#000000")
    draw = ImageDraw.Draw(img)
    cx = size // 2
    h = size
    digit_h = DIGIT_H

    # REC / READY header.
    phase_word = {"REC": "REC", "READY": "READY", "PAUSED": "PAUSED"}[state["phase"]]
    phase_color = {"REC": "#FFAA00", "READY": "#FFFFFF", "PAUSED": "#FFAA00"}[state["phase"]]
    rec_w = text_width(phase_word, LABELS_ADV)
    draw_labels(draw, cx - rec_w // 2, rec_top(h), phase_word, phase_color)

    # Time composition.
    hours = state["hours"]
    minutes = state["minutes"]
    ampm = state.get("ampm")

    h_w = text_width(hours, DIGITS_ADV)
    m_w = text_width(minutes, DIGITS_ADV)
    c_block = time_colon_block(digit_h)
    c_dot = time_colon_dot(digit_h)
    c_pad = (c_block - c_dot) // 2
    ampm_w = 0
    ampm_gap = time_ampm_gap(h)
    if ampm is not None:
        ampm_w = text_width(ampm, LABELS_ADV) + ampm_gap
    total = h_w + c_block + m_w + ampm_w

    time_top = time_top_y(h, digit_h)
    x_start = cx - total // 2 + DIGIT_PAD

    # Draw hours.
    draw_digits(draw, x_start, time_top, hours, "#FFFF00")
    # Colon dots.
    colon_left = x_start + h_w + c_pad
    draw.rectangle(
        [colon_left, time_top + time_colon_upper_y(digit_h),
         colon_left + c_dot - 1, time_top + time_colon_upper_y(digit_h) + c_dot - 1],
        fill="#FFFF00",
    )
    draw.rectangle(
        [colon_left, time_top + time_colon_lower_y(digit_h),
         colon_left + c_dot - 1, time_top + time_colon_lower_y(digit_h) + c_dot - 1],
        fill="#FFFF00",
    )
    # Minutes.
    minutes_x = x_start + h_w + c_block
    draw_digits(draw, minutes_x, time_top, minutes, "#FFFF00")
    # AM/PM.
    if ampm is not None:
        ampm_x = minutes_x + m_w + ampm_gap
        draw_labels(draw, ampm_x, time_top, ampm, "#FFFF00")

    # HR number.
    hr_top = hr_top_y(h, digit_h)
    hr_str = state["hr"]
    hr_color = state["hr_color"]
    hr_w = text_width(hr_str, DIGITS_ADV)
    hr_x_start = cx - hr_w // 2 + DIGIT_PAD
    draw_digits(draw, hr_x_start, hr_top, hr_str, hr_color)

    # Compact avg/max.
    compact_str = state["compact"]
    compact_w = text_width(compact_str, LABELS_ADV)
    compact_x_start = cx - compact_w // 2
    draw_labels(draw, compact_x_start, compact_top_y(h, digit_h), compact_str, "#AAAAAA")

    # Five page dots (page 4 = time active).
    dot_y = h - 14
    dx = cx - 27
    for i in range(5):
        color = "#FFAA00" if i == 4 else "#555555"
        draw.rectangle([dx + i * 12, dot_y, dx + i * 12 + 6, dot_y + 6], fill=color)

    # Centre-of-advance = midpoint of the logical glyph advance box, which
    # is what the Monkey C centering actually targets. Pixel bbox is the
    # extent of lit ink; those two can differ when a digit (e.g. "1")
    # draws only the right-hand side of its advance slot.
    time_advance_box = (x_start, x_start + total - 1)
    hr_advance_box = (hr_x_start, hr_x_start + hr_w - 1)
    compact_advance_box = (compact_x_start, compact_x_start + compact_w - 1)
    time_pixel_box = pixel_bbox(img, size, time_top, digit_h, yellow_only=True)
    hr_pixel_box = pixel_bbox(img, size, hr_top, digit_h, yellow_only=False)
    return img, {
        "cx": cx,
        "time": {
            "advance": time_advance_box,
            "pixel": time_pixel_box,
            "width": total,
            "y_top": time_top,
            "y_bot": time_top + digit_h - 1,
        },
        "hr": {
            "advance": hr_advance_box,
            "pixel": hr_pixel_box,
            "width": hr_w,
            "y_top": hr_top,
            "y_bot": hr_top + digit_h - 1,
        },
        "compact": {
            "advance": compact_advance_box,
            "width": compact_w,
            "y_top": compact_top_y(h, digit_h),
        },
    }


def pixel_bbox(img, size, y_top, y_h, yellow_only):
    px = img.load()
    xs = []
    for y in range(y_top, y_top + y_h):
        for x in range(size):
            r, g, b = px[x, y]
            if yellow_only:
                hit = r > 200 and g > 200 and b < 80
            else:
                hit = r + g + b > 60
            if hit:
                xs.append(x)
    if not xs:
        return None
    return (min(xs), max(xs))


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/opt/cursor/artifacts")
    out.mkdir(parents=True, exist_ok=True)

    # Time-of-day and HR values are chosen to show digits whose lit pixels
    # span the whole 40 px glyph box (no leading "1", which only lights
    # its right vertical bars and would skew the pixel bbox regardless of
    # how the composed block is positioned).
    states = [
        dict(
            name="hr-present-24h",
            phase="REC",
            hours="20", minutes="08", ampm=None,
            hr="95", hr_color="#FFAA00",
            compact="148/171",
        ),
        dict(
            name="hr-present-12h",
            phase="REC",
            hours="2", minutes="08", ampm="PM",
            hr="95", hr_color="#FFAA00",
            compact="148/171",
        ),
        dict(
            name="no-signal",
            phase="READY",
            hours="20", minutes="08", ampm=None,
            hr="--", hr_color="#FFFFFF",
            compact="--/--",
        ),
    ]

    size = 260
    hdr = ("state", "time_adv_bbox", "time_adv_c", "time_px_bbox", "time_px_c",
           "hr_adv_bbox", "hr_adv_c", "hr_px_bbox", "hr_px_c")
    print("  ".join(f"{s:>14}" for s in hdr))
    for st in states:
        img, meas = render_time(size, st)
        path = out / f"mxride-1.0.8-time-{size}px-{st['name']}.png"
        img.save(path)
        cx = meas["cx"]

        def centre(bbox):
            if bbox is None:
                return None
            return (bbox[0] + bbox[1]) / 2.0

        t_adv = meas["time"]["advance"]
        t_px = meas["time"]["pixel"]
        h_adv = meas["hr"]["advance"]
        h_px = meas["hr"]["pixel"]
        row = (
            st["name"], str(t_adv), f"{centre(t_adv):+.2f}", str(t_px),
            f"{centre(t_px):+.2f}" if t_px else "-",
            str(h_adv), f"{centre(h_adv):+.2f}", str(h_px),
            f"{centre(h_px):+.2f}" if h_px else "-",
        )
        print("  ".join(f"{s:>14}" for s in row))

        off_time_px = centre(t_px) - cx
        off_hr_px = centre(h_px) - cx if h_px else 0.0
        assert abs(off_time_px) <= 2.0, (
            f"{st['name']} time pixel bbox off-centre by {off_time_px:+.2f} px (want ≤ 2)"
        )
        assert abs(off_hr_px) <= 2.0, (
            f"{st['name']} HR pixel bbox off-centre by {off_hr_px:+.2f} px (want ≤ 2)"
        )
        print("  wrote", path)


if __name__ == "__main__":
    main()
