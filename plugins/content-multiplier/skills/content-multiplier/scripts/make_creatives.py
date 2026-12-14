#!/usr/bin/env python3
"""CONTENT MULTIPLIER - creative renderer (by Dolev Harush | AXIS).

Turns one JSON spec into finished, ready-to-post creatives:
  carousel / post  -> PNG slides 1080x1350 (4:5)
  story            -> PNG frames 1080x1920 (9:16)
  reel             -> text-animated MP4 1080x1920 + cover PNG

Needs only Pillow. Reels also need ffmpeg (on PATH, or `pip install imageio-ffmpeg`).
Hebrew (RTL) and English are laid out correctly without extra libraries.

Usage:
  python make_creatives.py spec.json --out ./creatives
The spec format is documented in ../references/design.md.
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile

try:
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
except ImportError:  # pragma: no cover
    sys.exit("Pillow is missing. Install it with:  pip install pillow")

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FONT = os.path.normpath(os.path.join(HERE, "..", "assets", "fonts", "Heebo.ttf"))
WARNINGS = []


def warn(msg):
    WARNINGS.append(msg)


# --------------------------------------------------------------------------- colours
def hex2rgb(h):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def lum(rgb):
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def on_color(bg):
    """Readable text colour on top of bg."""
    return (17, 17, 20) if contrast(bg, (17, 17, 20)) >= contrast(bg, (255, 255, 255)) else (255, 255, 255)


PRESETS = {
    "dark": dict(bg="#101014", text="#F6F4EF", muted="#A9A59D", accent="#FFC53D"),
    "light": dict(bg="#F4F1EA", text="#16151A", muted="#6E685F", accent="#E4572E"),
    "bold": dict(bg="#2D5BFF", text="#FFFFFF", muted="#DCE3FF", accent="#FFE14D"),
}


class Theme:
    def __init__(self, spec):
        spec = spec or {}
        style = spec.get("style", "dark")
        if style not in PRESETS:
            warn(f"unknown theme style '{style}', using 'dark'")
            style = "dark"
        p = dict(PRESETS[style])
        if style == "bold" and spec.get("accent") and not spec.get("bg"):
            # a brand colour given for a bold theme becomes the background
            p["bg"] = spec["accent"]
            spec = dict(spec)
            spec.pop("accent")
        for k in ("bg", "text", "muted", "accent"):
            if spec.get(k):
                p[k] = spec[k]
        self.style = style
        self.bg = hex2rgb(p["bg"])
        self.text = hex2rgb(p["text"]) if spec.get("text") else on_color(self.bg) if style == "bold" else hex2rgb(p["text"])
        self.muted = hex2rgb(p["muted"]) if spec.get("muted") else mix(self.text, self.bg, 0.38)
        self.accent = hex2rgb(p["accent"])
        self.highlight = spec.get("highlight", "color")  # color | marker
        if contrast(self.text, self.bg) < 4.5:
            warn("text colour has low contrast on the background - consider another theme or colours")
        if self.highlight == "color" and contrast(self.accent, self.bg) < 2.4:
            if not (style == "bold" and not spec.get("accent")):
                warn("accent colour is too close to the background - accent words use the 'marker' style instead (fine, no action needed)")
            self.highlight = "marker"
        self.on_accent = on_color(self.accent)
        self.faint = mix(self.bg, self.text, 0.09)


# --------------------------------------------------------------------------- fonts
LAYOUT_BASIC = getattr(getattr(ImageFont, "Layout", None), "BASIC", getattr(ImageFont, "LAYOUT_BASIC", 0))


class Fonts:
    def __init__(self, path):
        if not os.path.exists(path):
            sys.exit(f"Font not found: {path}")
        self.path = path
        self.cache = {}

    def get(self, size, weight=400):
        key = (int(size), int(weight))
        if key not in self.cache:
            f = ImageFont.truetype(self.path, int(size), layout_engine=LAYOUT_BASIC)
            try:
                f.set_variation_by_axes([weight])
            except Exception:
                pass
            self.cache[key] = f
        return self.cache[key]


# --------------------------------------------------------------------------- text + bidi
EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\U00002B00-\U00002BFF"
    "\U0000FE0F\U0000200D\U000020E3\U00002190-\U000021FF\U00002300-\U000023FF]"
)
NIQQUD = re.compile("[֑-ׇֽֿׁׂׅׄ]")
MIRROR = {"(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{", "<": ">", ">": "<", "«": "»", "»": "«"}


def clean(text):
    text = EMOJI.sub("", str(text or ""))
    text = NIQQUD.sub("", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")  # invisible bidi marks (copied IG text) render as boxes
    text = text.replace("—", "-").replace("–", "-")
    return re.sub(r"[ \t]+", " ", text).strip()


def cclass(c):
    o = ord(c)
    if 0x05D0 <= o <= 0x05EA or 0x05F0 <= o <= 0x05F2 or 0xFB1D <= o <= 0xFB4F:
        return "R"
    if c.isdigit():
        return "EN"
    if c.isalpha():
        return "L"
    return "N"


def resolve(s, base):
    """Per-character display direction (L/R) for one word, single embedding level."""
    cls = [cclass(c) for c in s]
    n = len(cls)
    # separators / terminators touching digits behave like digits: 3.5  1,000  10:30  100%  +972
    for i, c in enumerate(s):
        if cls[i] != "N":
            continue
        prev_en = i > 0 and cls[i - 1] == "EN"
        next_en = i + 1 < n and cls[i + 1] == "EN"
        if c in ".,:/+-" and prev_en and next_en:
            cls[i] = "EN"
        elif c in "%$₪€#°" and (prev_en or next_en):
            cls[i] = "EN"
    strong = []
    last = base
    for c in cls:
        if c == "L":
            last = "L"
        elif c == "R":
            last = "R"
        strong.append(last)
    out = []
    for i, c in enumerate(cls):
        if c == "L":
            out.append("L")
        elif c == "R":
            out.append("R")
        elif c == "EN":
            out.append("L")  # digits always read left to right
        else:
            prev = base
            for j in range(i - 1, -1, -1):
                if cls[j] != "N":
                    prev = "R" if cls[j] in ("R",) or (cls[j] == "EN" and base == "R") else "L"
                    break
            nxt = base
            for j in range(i + 1, n):
                if cls[j] != "N":
                    nxt = "R" if cls[j] in ("R",) or (cls[j] == "EN" and base == "R") else "L"
                    break
            out.append(prev if prev == nxt else base)
    return out


def bidi_word(s, base):
    """Visual (left-to-right drawing order) string of one word."""
    if not s:
        return s
    dirs = resolve(s, base)
    runs = []
    for ch, d in zip(s, dirs):
        if runs and runs[-1][0] == d:
            runs[-1][1].append(ch)
        else:
            runs.append([d, [ch]])
    parts = []
    for d, chars in runs:
        if d == "R":
            parts.append("".join(MIRROR.get(c, c) for c in reversed(chars)))
        else:
            parts.append("".join(chars))
    if base == "R":
        parts.reverse()
    return "".join(parts)


def word_dir(s):
    has_r = any(cclass(c) == "R" for c in s)
    if has_r:
        return "R"
    if any(cclass(c) == "L" for c in s):
        return "L"
    return "N"


def split_neutral_edges(s):
    i = 0
    while i < len(s) and cclass(s[i]) == "N":
        i += 1
    j = len(s)
    while j > i and cclass(s[j - 1]) == "N":
        j -= 1
    return s[:i], s[i:j], s[j:]


def detect_base(text):
    heb = sum(1 for c in text if cclass(c) == "R")
    lat = sum(1 for c in text if cclass(c) == "L")
    return "R" if heb >= lat and heb > 0 else "L"


def parse_rich(text):
    """'*' toggles accent. Returns paragraphs -> list of tokens {t, a}."""
    paras = []
    for para in clean(text).split("\n") if "\n" in str(text or "") else [clean(text)]:
        para = clean(para)
        chars = []
        acc = False
        for ch in para:
            if ch == "*":
                acc = not acc
                continue
            chars.append((ch, acc))
        tokens, cur = [], []
        for ch, a in chars + [(" ", False)]:
            if ch == " ":
                if cur:
                    word = "".join(c for c, _ in cur)
                    tokens.append({"t": word, "a": any(x for _, x in cur)})
                    cur = []
            else:
                cur.append((ch, a))
        if tokens:
            paras.append(tokens)
    return paras


def split_pieces(words):
    """Split mixed-direction words ('ב-Market') into glued pieces so each piece has one direction."""
    pieces = []
    for w in words:
        segs, cur, cur_dir = [], "", None
        for ch in w["t"]:
            c = cclass(ch)
            if c in ("R", "L") and cur_dir and c != cur_dir:
                segs.append(cur)
                cur, cur_dir = ch, c
            else:
                cur += ch
                if c in ("R", "L") and not cur_dir:
                    cur_dir = c
        segs.append(cur)
        for i, sgm in enumerate(segs):
            pieces.append({"t": sgm, "a": w["a"], "glue": i > 0})
    return pieces


def visual_line(tokens, base):
    """Return [(display_string, token_index)] in left-to-right drawing order."""
    other = "L" if base == "R" else "R"
    dirs = [word_dir(t["t"]) for t in tokens]
    units, i, n = [], 0, len(tokens)
    while i < n:
        if dirs[i] == other:
            j, last = i, i
            while j < n and dirs[j] in (other, "N"):
                if dirs[j] == other:
                    last = j
                j += 1
            units.append(("run", list(range(i, last + 1))))
            i = last + 1
        else:
            units.append(("one", [i]))
            i += 1
    for ui, u in enumerate(units):
        units[ui] = (u[0], u[1], ui)
    if base == "R":
        units.reverse()
    out = []
    for kind, idx, ui in units:
        if kind == "one":
            k = idx[0]
            out.append([bidi_word(tokens[k]["t"], base), k, ui])
            continue
        texts = [tokens[k]["t"] for k in idx]
        lead, core0, _ = split_neutral_edges(texts[0])
        if len(idx) == 1:
            _, core0, trail = split_neutral_edges(texts[0])
            cores = [core0]
        else:
            _, coreN, trail = split_neutral_edges(texts[-1])
            cores = [core0] + texts[1:-1] + [coreN]
        items = [[bidi_word(c, other), k, ui] for c, k in zip(cores, idx)]
        if other == "R":  # an RTL run inside an LTR line reads right to left
            items.reverse()
        if base == "R":
            mir = lambda s: "".join(MIRROR.get(c, c) for c in reversed(s))
            items[0][0] = mir(trail) + items[0][0]
            items[-1][0] = items[-1][0] + mir(lead)
        else:
            items[0][0] = lead + items[0][0]
            items[-1][0] = items[-1][0] + trail
        out.extend(items)
    first_piece = {}
    for _, k, ui in out:
        first_piece[ui] = min(k, first_piece.get(ui, k))
    glued = []
    for (_, k1, u1), (_, k2, u2) in zip(out, out[1:]):
        if u1 == u2:
            glued.append(abs(k1 - k2) == 1 and tokens[max(k1, k2)].get("glue", False))
        else:
            later = max(u1, u2)
            glued.append(abs(u1 - u2) == 1 and tokens[first_piece[later]].get("glue", False))
    glued.append(False)
    return [[s_, k] for s_, k, _ in out], glued


class Block:
    """A wrapped, sized text block ready to draw."""

    def __init__(self, lines, font, size, weight, lh, base, overflow):
        self.lines, self.font, self.size, self.weight = lines, font, size, weight
        self.lh, self.base, self.overflow = lh, base, overflow

    @property
    def height(self):
        if not self.lines:
            return 0
        return int(self.size * (1 + (len(self.lines) - 1) * self.lh))


def wrap(paras, font, width):
    space = font.getlength(" ")
    lines = []
    for tokens in paras:
        cur, w = [], 0
        for t in tokens:
            tw = font.getlength(t["t"])
            add = tw if not cur else w + space + tw
            if cur and add > width:
                lines.append(cur)
                cur, w = [t], tw
            else:
                cur.append(t)
                w = add
        if cur:
            lines.append(cur)
    return lines


def line_width(tokens, font):
    if not tokens:
        return 0
    return sum(font.getlength(t["t"]) for t in tokens) + font.getlength(" ") * (len(tokens) - 1)


def fit(fonts, text, weight, max_size, min_size, box_w, box_h, lh=1.12, max_lines=None,
        balance=False, base=None, label=""):
    paras = parse_rich(text)
    if not paras:
        return None
    base = base or detect_base(clean(text))
    size = max_size
    while True:
        font = fonts.get(size, weight)
        lines = wrap(paras, font, box_w)
        h = size * (1 + (len(lines) - 1) * lh)
        widest = max(line_width(l, font) for l in lines)
        ok = h <= box_h and widest <= box_w and (not max_lines or len(lines) <= max_lines)
        if ok or size <= min_size:
            break
        size = max(min_size, size - max(2, size // 22))
    overflow = not ok
    if overflow:
        warn(f"{label}: text is too long for the slide even at the smallest size - shorten it")
    if balance and len(lines) > 1 and not overflow:
        n = len(lines)
        lo, hi = box_w * 0.45, box_w
        best = lines
        for _ in range(14):
            mid = (lo + hi) / 2
            trial = wrap(paras, font, mid)
            if len(trial) <= n:
                best, hi = trial, mid
            else:
                lo = mid
        lines = best
    return Block(lines, font, size, weight, lh, base, overflow)


def draw_block(draw, block, x, y, w, align, color, theme, fonts, accent_color=None, sprites=None):
    """Draw block with top at y inside [x, x+w]. Returns bottom y.
    If sprites is a list, nothing is drawn; word sprites are appended instead (for animation)."""
    if block is None:
        return y
    f = block.font
    space = f.getlength(" ")
    accent_color = accent_color or theme.accent
    asc = block.size * 0.93
    for li, words in enumerate(block.lines):
        line = split_pieces(words)
        vis, glued = visual_line(line, block.base)
        widths = [f.getlength(s) for s, _ in vis]
        gaps = [0 if g else space for g in glued[:-1]] + [0]
        total = sum(widths) + sum(gaps)
        if align == "center":
            cx = x + (w - total) / 2
        elif (align == "start") == (block.base == "R"):
            cx = x + w - total
        else:
            cx = x
        baseline = y + asc + li * block.size * block.lh
        texts = []
        for j, ((s, k), tw, gap) in enumerate(zip(vis, widths, gaps)):
            acc = line[k]["a"]
            fill = color
            marker = None
            if acc:
                if theme.highlight == "marker":
                    pad = block.size * 0.12
                    left_join = j > 0 and line[vis[j - 1][1]]["a"]
                    right_join = j + 1 < len(vis) and line[vis[j + 1][1]]["a"]
                    x0 = cx - (gaps[j - 1] / 2 + 1 if left_join else pad)
                    x1 = cx + tw + (gap / 2 + 1 if right_join else pad)
                    marker = (x0, baseline - block.size * 0.80, x1, baseline + block.size * 0.20)
                    fill = theme.on_accent
                else:
                    fill = accent_color
            if sprites is not None:
                sprites.append(dict(s=s, x=cx, base=baseline, w=tw, fill=fill, marker=marker,
                                    font=f, order=(li, k)))
            else:
                texts.append((cx, s, fill, marker))
            cx += tw + gap
        if sprites is None:
            # one continuous box per highlighted phrase, then the words on top
            span = None
            for _, _, _, m in texts + [(0, "", None, None)]:
                if m and span and m[0] <= span[2] + 2:
                    span = (span[0], span[1], m[2], span[3])
                    continue
                if span:
                    draw.rounded_rectangle(span, radius=block.size * 0.12, fill=theme.accent)
                span = m
            for tx, s, fill, _ in texts:
                draw.text((tx, baseline), s, font=f, fill=fill, anchor="ls")
    return y + block.height


# --------------------------------------------------------------------------- canvas helpers
SIZES = {"4:5": (1080, 1350), "1:1": (1080, 1080), "9:16": (1080, 1920)}
FORMAT_SIZE = {"carousel": "4:5", "post": "4:5", "story": "9:16", "reel": "9:16"}


class Frame:
    def __init__(self, W, H):
        self.W, self.H = W, H
        self.M = 92
        tall = H / W > 1.5
        self.top = 210 if tall else 84
        self.bottom = 360 if tall else 84


_GLOW = {}


def background(W, H, theme, variant=0):
    key = (W, H, theme.bg, theme.accent, theme.style, variant % 4)
    if key in _GLOW:
        return _GLOW[key].copy()
    img = Image.new("RGB", (W, H), theme.bg)
    s = 6
    small = Image.new("L", (W // s, H // s), 0)
    d = ImageDraw.Draw(small)
    corners = [(1.0, 0.0), (0.0, 1.0), (0.0, 0.0), (1.0, 1.0)]
    cx, cy = corners[variant % 4]
    r = int(W * 0.62 / s)
    d.ellipse((cx * W / s - r, cy * H / s - r, cx * W / s + r, cy * H / s + r), fill=255)
    small = small.filter(ImageFilter.GaussianBlur(28))
    strength = {"dark": 0.22, "light": 0.16, "bold": 0.30}[theme.style]
    glow_col = theme.accent if theme.style != "bold" else mix(theme.bg, (255, 255, 255), 0.5)
    mask = small.resize((W, H), Image.BICUBIC).point(lambda v: int(v * strength))
    img.paste(Image.new("RGB", (W, H), glow_col), (0, 0), mask)
    _GLOW[key] = img
    return img.copy()


def draw_arrow(d, x, y, length, color, width, pointing_left):
    d.line((x, y, x + length, y), fill=color, width=width)
    h = width * 2.6
    if pointing_left:
        d.polygon([(x - 2, y), (x + h, y - h), (x + h, y + h)], fill=color)
    else:
        e = x + length
        d.polygon([(e + 2, y), (e - h, y - h), (e - h, y + h)], fill=color)


def pill(d, fonts, text, x_anchor, y, base, theme, fill, color, size=30, weight=700, align="start", W=1080, M=92):
    b = fit(fonts, text, weight, size, size, 2000, 2000, base=base)
    if not b:
        return y
    tw = line_width(b.lines[0], b.font)
    padx, pady = size * 0.75, size * 0.42
    bw, bh = tw + 2 * padx, size + 2 * pady
    if align == "center":
        x0 = (W - bw) / 2
    elif (align == "start") == (base == "R"):
        x0 = W - M - bw
    else:
        x0 = M
    d.rounded_rectangle((x0, y, x0 + bw, y + bh), radius=bh / 2, fill=fill)
    draw_block(d, b, x0 + padx, y + pady - size * 0.02, tw, "start", color, theme, fonts)
    return y + bh


def header(d, fonts, fr, brand, theme, base, logo_img=None, canvas=None):
    handle = clean(brand.get("handle", ""))
    y = fr.top
    if logo_img is not None and canvas is not None:
        lh = 64
        lw = int(logo_img.width * lh / logo_img.height)
        lg = logo_img.resize((lw, lh), Image.LANCZOS)
        x = fr.W - fr.M - lw if base == "R" else fr.M
        canvas.paste(lg, (int(x), int(y)), lg if lg.mode == "RGBA" else None)
        return
    if handle:
        f = fonts.get(30, 600)
        tw = f.getlength(handle)
        x = fr.W - fr.M - tw if base == "R" else fr.M
        d.text((x, y + 30), handle, font=f, fill=theme.muted, anchor="ls")


def dots(d, fr, idx, total, theme, base):
    if total <= 1:
        return
    r, gap, longw = 7, 12, 34
    widths = [longw if i == idx else 2 * r for i in range(total)]
    tw = sum(widths) + gap * (total - 1)
    y = fr.H - fr.bottom - r
    x = fr.W - fr.M - tw if base == "R" else fr.M
    order = list(range(total))
    if base == "R":
        order.reverse()  # first slide is the right-most dot
    for i in order:
        w = widths[i]
        col = theme.accent if i == idx else mix(theme.bg, theme.text, 0.25)
        d.rounded_rectangle((x, y - r, x + w, y + r), radius=r, fill=col)
        x += w + gap


def swipe_cue(d, fonts, fr, theme, base, label):
    f = fonts.get(38, 700)
    b = fit(fonts, label, 700, 38, 38, 2000, 2000, base=base)
    tw = line_width(b.lines[0], f)
    y = fr.H - fr.bottom - 26
    arrow_len = 64
    if base == "R":  # Hebrew: next slide comes from the left -> arrow points left, text on its right
        x_text = fr.M + arrow_len + 22
        draw_block(d, b, x_text, y - 36, tw, "start", theme.text, theme, fonts)
        draw_arrow(d, fr.M, y - 13, arrow_len, theme.accent, 5, True)
    else:
        x_arrow = fr.W - fr.M - arrow_len
        draw_block(d, b, x_arrow - 22 - tw, y - 36, tw, "start", theme.text, theme, fonts)
        draw_arrow(d, x_arrow, y - 13, arrow_len, theme.accent, 5, False)


# --------------------------------------------------------------------------- slide layouts
def L(base, he, en):
    return he if base == "R" else en


def slide_cover(img, d, fonts, fr, s, theme, base, ctx):
    W, H, M = fr.W, fr.H, fr.M
    box_w = W - 2 * M
    top, bottom = fr.top + 110, H - fr.bottom - 150
    kicker = s.get("kicker")
    title = fit(fonts, s.get("title", ""), 900, 156 if H > 1500 else 142, 64, box_w, (bottom - top) * 0.70,
                lh=1.06, max_lines=6, balance=True, base=base, label=ctx + " title")
    sub = fit(fonts, s.get("subtitle", ""), 500, 50, 34, box_w * 0.92, 220, lh=1.32, max_lines=4,
              base=base, label=ctx + " subtitle")
    total = (title.height if title else 0) + (sub.height + 40 if sub else 0) + (100 if kicker else 0)
    y = top + max(0, (bottom - top - total) * 0.42)
    if kicker:
        y = pill(d, fonts, kicker, None, y, base, theme, theme.accent, theme.on_accent, 36, 700, W=W, M=M) + 48
    y = draw_block(d, title, M, y, box_w, "start", theme.text, theme, fonts)
    if sub:
        draw_block(d, sub, M, y + 40, box_w * 0.92 if base == "L" else box_w, "start", theme.muted, theme, fonts)
    if ctx.idx == 0 and ctx.total > 1 and ctx.fmt == "carousel":
        swipe_cue(d, fonts, fr, theme, base, s.get("swipe", L(base, "החליקו", "Swipe")))


def big_outline_number(img, fonts, fr, num, theme, base):
    """Huge outlined number in the background (outline only, the glow shows through)."""
    f = fonts.get(560, 900)
    num = clean(num)
    tw = f.getlength(num)
    x = fr.M - 30 if base == "R" else fr.W - fr.M - tw + 30
    y = fr.H - fr.bottom + 40
    full = Image.new("L", img.size, 0)
    inner = Image.new("L", img.size, 0)
    ImageDraw.Draw(full).text((x, y), num, font=f, fill=255, anchor="ls", stroke_width=3, stroke_fill=255)
    ImageDraw.Draw(inner).text((x, y), num, font=f, fill=255, anchor="ls")
    from PIL import ImageChops
    ring = ImageChops.subtract(full, inner)
    img.paste(Image.new("RGB", img.size, mix(theme.bg, theme.text, 0.16)), (0, 0), ring)


def scale_for(fr):
    """Stories are taller: text can be bigger."""
    return 1.22 if fr.H / fr.W > 1.5 else 1.0


def slide_point(img, d, fonts, fr, s, theme, base, ctx):
    W, H, M = fr.W, fr.H, fr.M
    k = scale_for(fr)
    box_w = W - 2 * M
    num = s.get("number")
    if num:
        big_outline_number(img, fonts, fr, num, theme, base)
    top = fr.top + 110
    bottom = H - fr.bottom - 80
    avail = bottom - top
    nb = fit(fonts, str(num), 900, int(124 * k), int(124 * k), box_w, 400, base=base) if num else None
    title = fit(fonts, s.get("title", ""), 800, int(96 * k), 54, box_w, avail * 0.42, lh=1.1, max_lines=4,
                balance=True, base=base, label=ctx + " title")
    used = (nb.height + 34 if nb else 0) + (title.height + 84 if title else 0)
    rest = avail - used
    items = [i for i in (s.get("items") or []) if clean(i)]
    body = None
    lst = None
    if items:
        lst = measure_list(fonts, items, box_w, rest, base, ctx, k)
        content_h = lst[1]
    elif s.get("body"):
        body = fit(fonts, s["body"], 500, int(54 * k), 34, box_w, rest, lh=1.42, base=base, label=ctx + " body")
        content_h = body.height
    else:
        content_h = 0
    total = used + content_h
    y = top + max(0, (avail - total) * 0.42)
    if nb:
        y = draw_block(d, nb, M, y, box_w, "start", theme.accent, theme, fonts) + 34
    if title:
        y = draw_block(d, title, M, y, box_w, "start", theme.text, theme, fonts)
        bar_w = 96
        bx = W - M - bar_w if base == "R" else M
        d.rounded_rectangle((bx, y + 34, bx + bar_w, y + 42), radius=4, fill=theme.accent)
        y += 84
    if lst:
        draw_list(d, fonts, lst, M, y, box_w, theme, base)
    elif body:
        draw_block(d, body, M, y, box_w, "start", mix(theme.text, theme.bg, 0.1), theme, fonts)


def measure_list(fonts, items, w, avail, base, ctx, k=1.0):
    bullet = 52
    tw = w - bullet - 28
    size = int(54 * k)
    while True:
        blocks = [fit(fonts, it, 600, size, size, tw, 10_000, lh=1.3, base=base) for it in items]
        total = sum(b.height for b in blocks) + (len(blocks) - 1) * size * 0.95
        if total <= avail or size <= 30:
            break
        size -= 2
    if total > avail:
        warn(f"{ctx}: too many / too long list items - shorten them")
    return blocks, total, bullet, tw


def draw_list(d, fonts, lst, x, y, w, theme, base):
    blocks, _, bullet, tw = lst
    yy = y
    for n, b in enumerate(blocks, 1):
        bx = x + w - bullet if base == "R" else x
        cy = yy + b.size * 0.52
        d.ellipse((bx, cy - bullet / 2, bx + bullet, cy + bullet / 2), fill=theme.accent)
        nf = fonts.get(28, 800)
        d.text((bx + bullet / 2, cy + 1), str(n), font=nf, fill=theme.on_accent, anchor="mm")
        tx = x if base == "R" else x + bullet + 28
        yy = draw_block(d, b, tx, yy, tw, "start", theme.text, theme, fonts) + b.size * 0.95
    return yy


def slide_list(img, d, fonts, fr, s, theme, base, ctx):
    slide_point(img, d, fonts, fr, s, theme, base, ctx)


def slide_quote(img, d, fonts, fr, s, theme, base, ctx):
    W, H, M = fr.W, fr.H, fr.M
    box_w = W - 2 * M
    qf = fonts.get(300, 900)
    qx = W - M - qf.getlength("”") if base == "R" else M
    d.text((qx, fr.top + 330), "”" if base == "R" else "“", font=qf, fill=theme.accent, anchor="ls")
    top = fr.top + 330
    bottom = H - fr.bottom - 120
    text = fit(fonts, s.get("text", s.get("title", "")), 800, int(104 * scale_for(fr)), 50, box_w, (bottom - top) * 0.85,
               lh=1.14, max_lines=8, balance=True, base=base, label=ctx + " quote")
    author = s.get("author")
    total = text.height + (90 if author else 0)
    y = top + max(0, (bottom - top - total) * 0.45)
    y = draw_block(d, text, M, y, box_w, "start", theme.text, theme, fonts)
    if author:
        ab = fit(fonts, author, 600, 36, 28, box_w, 100, base=base)
        bar_w = 60
        bx = W - M - bar_w if base == "R" else M
        d.rounded_rectangle((bx, y + 56, bx + bar_w, y + 62), radius=3, fill=theme.accent)
        ax_w = line_width(ab.lines[0], ab.font)
        ax = bx - 20 - ax_w if base == "R" else bx + bar_w + 20
        draw_block(d, ab, ax, y + 36, ax_w + 2, "start", theme.muted, theme, fonts)


def slide_stat(img, d, fonts, fr, s, theme, base, ctx):
    W, H, M = fr.W, fr.H, fr.M
    box_w = W - 2 * M
    val = fit(fonts, s.get("value", ""), 900, 320, 140, box_w, 420, lh=1.0, max_lines=1, base=base,
              label=ctx + " value")
    lab = fit(fonts, s.get("label", ""), 700, 60, 36, box_w, 400, lh=1.2, max_lines=4, balance=True,
              base=base, label=ctx + " label")
    note = fit(fonts, s.get("note", ""), 500, 36, 28, box_w, 200, lh=1.35, base=base)
    total = val.height + 40 + (lab.height if lab else 0) + (note.height + 40 if note else 0)
    y = fr.top + (H - fr.top - fr.bottom - total) * 0.45
    y = draw_block(d, val, M, y, box_w, "center", theme.accent, theme, fonts) + 40
    if lab:
        y = draw_block(d, lab, M, y, box_w, "center", theme.text, theme, fonts)
    if note:
        draw_block(d, note, M, y + 40, box_w, "center", theme.muted, theme, fonts)


def keyword_box(d, fonts, fr, y, keyword, action, theme, base):
    W, M = fr.W, fr.M
    ab = fit(fonts, action, 600, 42, 30, W - 2 * M, 100, base=base)
    if ab:
        y = draw_block(d, ab, M, y, W - 2 * M, "center", theme.muted, theme, fonts) + 26
    kb = fit(fonts, keyword, 900, 112, 60, W - 2 * M - 140, 160, lh=1.0, max_lines=1, base=detect_base(keyword) if keyword else base)
    kw = line_width(kb.lines[0], kb.font)
    bw, bh = kw + 120, kb.height + 84
    x0 = (W - bw) / 2
    d.rounded_rectangle((x0, y, x0 + bw, y + bh), radius=30, fill=theme.accent)
    draw_block(d, kb, x0, y + 42, bw, "center", theme.on_accent, theme, fonts)
    return y + bh


def slide_cta(img, d, fonts, fr, s, theme, base, ctx):
    W, H, M = fr.W, fr.H, fr.M
    box_w = W - 2 * M
    k = scale_for(fr)
    title = fit(fonts, s.get("title", ""), 900, int(118 * k), 60, box_w, 430 * k, lh=1.08, max_lines=4, balance=True,
                base=base, label=ctx + " title")
    body = fit(fonts, s.get("body", ""), 500, 50, 32, box_w * 0.9, 300, lh=1.38, max_lines=5, balance=True,
               base=base, label=ctx + " body")
    kw = clean(s.get("keyword", ""))
    action = s.get("action", L(base, "כתבו בתגובות", "Comment"))
    kw_h = 300 if kw else 0
    total = (title.height if title else 0) + (body.height + 44 if body else 0) + (kw_h + 70 if kw else 0)
    y = fr.top + 60 + (H - fr.top - fr.bottom - 60 - total) * 0.45
    if title:
        y = draw_block(d, title, M, y, box_w, "center", theme.text, theme, fonts)
    if body:
        y = draw_block(d, body, M + box_w * 0.05, y + 44, box_w * 0.9, "center", theme.muted, theme, fonts)
    if kw:
        keyword_box(d, fonts, fr, y + 70, kw, action, theme, base)
    elif s.get("action"):
        pill(d, fonts, action, None, y + 70, base, theme, theme.accent, theme.on_accent, 40, 800,
             align="center", W=W, M=M)


LAYOUTS = {
    "cover": slide_cover, "hook": slide_cover, "point": slide_point, "tip": slide_point,
    "list": slide_list, "quote": slide_quote, "statement": slide_quote, "stat": slide_stat,
    "cta": slide_cta,
}


class Ctx(str):
    """Label string for warnings that also carries the slide position."""

    def __new__(cls, label, idx, total, fmt="carousel"):
        o = str.__new__(cls, label)
        o.idx, o.total, o.fmt = idx, total, fmt
        return o


def render_slide(s, idx, total, fmt, theme, fonts, brand, logo, piece_base, label=""):
    size = s.get("size") or FORMAT_SIZE[fmt]
    W, H = SIZES.get(size, SIZES["4:5"])
    fr = Frame(W, H)
    img = background(W, H, theme, idx)
    d = ImageDraw.Draw(img)
    layout = s.get("layout", "point")
    fn = LAYOUTS.get(layout)
    if fn is None:
        warn(f"unknown layout '{layout}' - drawn as 'point'")
        fn = slide_point
    all_text = " ".join(clean(v) for v in s.values() if isinstance(v, str))
    base = piece_base or detect_base(all_text)
    header(d, fonts, fr, brand, theme, base, logo, img)
    fn(img, d, fonts, fr, s, theme, base, Ctx(f"{label} slide {idx + 1}", idx, total, fmt))
    if fmt == "carousel":
        dots(d, fr, idx, total, theme, base)
    return img


# --------------------------------------------------------------------------- reels
def ease_out(p):
    return 1 - (1 - p) ** 3


def ease_back(p):
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2


def find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def word_sprite(sp, theme):
    f = sp["font"]
    pad = int(f.size * 0.25)
    w = int(sp["w"] + 2 * pad)
    h = int(f.size * 1.5)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    base_y = int(f.size * 1.08)
    if sp["marker"]:
        m = sp["marker"]
        mx0 = m[0] - sp["x"] + pad
        d.rounded_rectangle((mx0, base_y - f.size * 0.80, mx0 + (m[2] - m[0]), base_y + f.size * 0.20),
                            radius=f.size * 0.12, fill=theme.accent + (255,))
    d.text((pad, base_y), sp["s"], font=f, fill=sp["fill"] + (255,), anchor="ls")
    return im, sp["x"] - pad, sp["base"] - base_y


def render_reel(piece, theme, fonts, brand, out_dir, base_hint, fps=30):
    W, H = SIZES["9:16"]
    fr = Frame(W, H)
    M = fr.M
    scenes = [dict(sc) for sc in piece.get("scenes", []) if clean(sc.get("text", ""))]
    cta = piece.get("cta")
    if not scenes:
        warn(f"{piece['id']}: reel has no scenes")
        return None, None
    all_text = " ".join(clean(sc["text"]) for sc in scenes)
    base = base_hint or detect_base(all_text)
    box_w = W - 2 * M
    top, bottom = fr.top + 150, H - fr.bottom - 60
    prepared = []
    for i, sc in enumerate(scenes):
        is_last = i == len(scenes) - 1
        kw = clean(cta.get("keyword", "")) if (cta and is_last) else ""
        box_h = (bottom - top) - (330 if kw else 0)
        size_max = 142 if i == 0 else 124
        blk = fit(fonts, sc["text"], 900, size_max, 58, box_w, box_h * 0.8, lh=1.1, max_lines=7, balance=True,
                  base=base, label=f"{piece['id']} scene {i + 1}")
        total_h = blk.height + (330 if kw else 0)
        y = top + max(0, (bottom - top - total_h) * 0.45)
        sprites = []
        draw_block(None, blk, M, y, box_w, "center", theme.text, theme, fonts, sprites=sprites)
        sprites.sort(key=lambda sp: sp["order"])
        built = [word_sprite(sp, theme) for sp in sprites]
        words = len(built)
        stagger = 0.0 if i == 0 else 0.12
        reveal = words * stagger
        hold = float(sc.get("hold") or min(4.6, max(1.7, 0.9 + words * 0.30)))
        kw_img = None
        if kw:
            kw_img = Image.new("RGBA", (W, 330), (0, 0, 0, 0))
            kd = ImageDraw.Draw(kw_img)
            keyword_box(kd, fonts, Frame(W, 330 + 400), 10, kw, cta.get("action", L(base, "כתבו בתגובות", "Comment")),
                        theme, base)
            hold = max(hold, 3.0)
        prepared.append(dict(sprites=built, stagger=stagger, dur=reveal + hold + 0.22, kw=kw_img,
                             kw_y=int(y + blk.height + 50)))
    total = sum(p["dur"] for p in prepared)
    if total > 90:
        warn(f"{piece['id']}: reel is {total:.0f}s - consider fewer/shorter scenes (best: 15-45s)")
    # cover image = first scene, fully shown
    bg_static = background(W, H, theme, 0)
    handle = clean(brand.get("handle", ""))

    def compose(t_global, scene_i, t):
        frame = bg_static.copy().convert("RGBA")
        sc = prepared[scene_i]
        d = ImageDraw.Draw(frame)
        # progress bar
        px = int((W - 2 * M) * min(1.0, t_global / total))
        d.rounded_rectangle((M, fr.top - 40, W - M, fr.top - 32), radius=4, fill=mix(theme.bg, theme.text, 0.18) + (255,))
        if px > 8:
            if base == "R":
                d.rounded_rectangle((W - M - px, fr.top - 40, W - M, fr.top - 32), radius=4, fill=theme.accent + (255,))
            else:
                d.rounded_rectangle((M, fr.top - 40, M + px, fr.top - 32), radius=4, fill=theme.accent + (255,))
        if handle:
            f = fonts.get(30, 600)
            d.text((W / 2, fr.top + 20), handle, font=f, fill=theme.muted + (255,), anchor="mm")
        exit_start = sc["dur"] - 0.22
        exit_p = 0.0 if t < exit_start or scene_i == len(prepared) - 1 else (t - exit_start) / 0.22
        for wi, (im, x, y) in enumerate(sc["sprites"]):
            if sc["stagger"] == 0:
                p = 1.0
            else:
                p = max(0.0, min(1.0, (t - wi * sc["stagger"]) / 0.26))
            if p <= 0:
                continue
            alpha = ease_out(p) * (1 - ease_out(min(1, exit_p)))
            scale = 0.72 + 0.28 * ease_back(p)
            dy = (1 - ease_out(p)) * 26 - ease_out(min(1, exit_p)) * 40
            spr = im
            if abs(scale - 1) > 0.01:
                nw, nh = max(1, int(im.width * scale)), max(1, int(im.height * scale))
                spr = im.resize((nw, nh), Image.BILINEAR)
            if alpha < 0.999:
                a = spr.getchannel("A").point(lambda v, k=alpha: int(v * k))
                spr = spr.copy()
                spr.putalpha(a)
            ox = x + (im.width - spr.width) / 2
            oy = y + (im.height - spr.height) / 2 + dy
            frame.alpha_composite(spr, (int(ox), int(oy)))
        if sc["kw"] is not None:
            reveal_end = len(sc["sprites"]) * sc["stagger"] + 0.2
            p = max(0.0, min(1.0, (t - reveal_end) / 0.35))
            if p > 0:
                k = sc["kw"]
                if p < 1:
                    k = k.copy()
                    k.putalpha(k.getchannel("A").point(lambda v, a=ease_out(p): int(v * a)))
                frame.alpha_composite(k, (0, int(sc["kw_y"] + (1 - ease_out(p)) * 40)))
        return frame.convert("RGB")

    os.makedirs(out_dir, exist_ok=True)
    cover = compose(0.0, 0, 0.0)
    cover_path = os.path.join(out_dir, "cover.png")
    cover.save(cover_path)
    storyboard = []
    for i, sc in enumerate(prepared):
        storyboard.append(compose(0, i, sc["dur"] - 0.25))
    ff = find_ffmpeg()
    if not ff:
        warn(f"{piece['id']}: ffmpeg not found - saved the cover only. Install ffmpeg (or `pip install imageio-ffmpeg`) and run again for the MP4")
        return None, (cover_path, storyboard)
    out = os.path.join(out_dir, "reel.mp4")
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "64k", "-shortest", "-movflags", "+faststart", out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    t_global = 0.0
    try:
        for i, sc in enumerate(prepared):
            n = int(round(sc["dur"] * fps))
            for fi in range(n):
                t = fi / fps
                proc.stdin.write(compose(t_global + t, i, t).tobytes())
            t_global += sc["dur"]
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode != 0 or not os.path.exists(out):
        warn(f"{piece['id']}: ffmpeg failed to write the MP4")
        return None, (cover_path, storyboard)
    return out, (cover_path, storyboard)


# --------------------------------------------------------------------------- previews
def plain_visual(text):
    """One line of mixed Hebrew/English as a left-to-right drawable string (labels, no accents)."""
    words = [{"t": w, "a": False} for w in str(text).replace("*", "").split()]
    if not words:
        return ""
    pieces = split_pieces(words)
    vis, glued = visual_line(pieces, "L")
    out = ""
    for (seg, _), g in zip(vis, glued):
        out += seg + ("" if g else " ")
    return out.rstrip()


def contact_sheet(rows, path, theme, fonts):
    """rows: [(label, [PIL images])] -> one overview PNG."""
    th = 420
    gap = 18
    pad = 40
    label_h = 64
    rendered = []
    width = 0
    for label, ims in rows:
        thumbs = [im.resize((int(im.width * th / im.height), th), Image.LANCZOS) for im in ims]
        w = sum(t.width for t in thumbs) + gap * (len(thumbs) - 1)
        width = max(width, w)
        rendered.append((label, thumbs))
    W = width + 2 * pad
    H = pad + sum(label_h + th + pad for _ in rendered)
    sheet = Image.new("RGB", (W, H), (232, 229, 222))
    d = ImageDraw.Draw(sheet)
    y = pad
    f = fonts.get(34, 700)
    for label, thumbs in rendered:
        d.text((pad, y + 40), plain_visual(label), font=f, fill=(30, 30, 30), anchor="ls")
        x = pad
        for t in thumbs:
            sheet.paste(t, (x, y + label_h))
            x += t.width + gap
        y += label_h + th + pad
    sheet.save(path)
    return path


# --------------------------------------------------------------------------- main
PREVIEW_TIDY = "00-preview.png"


def main():
    ap = argparse.ArgumentParser(description="Render CONTENT MULTIPLIER creatives from a JSON spec")
    ap.add_argument("spec")
    ap.add_argument("--out", default="creatives")
    ap.add_argument("--font", default=DEFAULT_FONT)
    ap.add_argument("--only", help="render only this piece id")
    ap.add_argument("--no-video", action="store_true", help="skip MP4 encoding (cover + storyboard only)")
    ap.add_argument("--tidy", action="store_true",
                    help="user-facing folder (Claude Code): no creatives.zip, no report.json, preview named for people")
    a = ap.parse_args()
    with open(a.spec, encoding="utf-8") as fh:
        spec = json.load(fh)
    theme = Theme(spec.get("theme"))
    fonts = Fonts(a.font)
    brand = spec.get("brand", {}) or {}
    logo = None
    if brand.get("logo"):
        try:
            logo = Image.open(brand["logo"]).convert("RGBA")
        except Exception as e:  # noqa
            warn(f"logo could not be opened ({e}) - using the handle instead")
    dir_pref = {"rtl": "R", "ltr": "L"}.get(str(spec.get("direction", "auto")).lower())
    os.makedirs(a.out, exist_ok=True)
    made, rows = [], []
    for piece in spec.get("pieces", []):
        pid = re.sub(r"[^\w\-]+", "-", str(piece.get("id", "piece"))).strip("-") or "piece"
        piece["id"] = pid
        if a.only and pid != a.only:
            continue
        fmt = piece.get("format", "carousel")
        pdir = os.path.join(a.out, pid)
        os.makedirs(pdir, exist_ok=True)
        if fmt == "reel":
            mp4, extra = render_reel(piece, theme, fonts, brand, pdir, dir_pref) if not a.no_video else \
                render_reel_novideo(piece, theme, fonts, brand, pdir, dir_pref)
            if extra:
                made.append(extra[0])
                rows.append((f"{pid}  (reel - scene by scene)", extra[1]))
            if mp4:
                made.append(mp4)
            continue
        if fmt not in FORMAT_SIZE:
            warn(f"{pid}: unknown format '{fmt}' - drawn as a post")
            fmt = "post"
        slides = piece.get("slides", [])
        if not slides:
            warn(f"{pid}: no slides")
            continue
        imgs = []
        for i, s in enumerate(slides):
            img = render_slide(s, i, len(slides), fmt, theme, fonts, brand, logo, dir_pref, pid)
            name = "slide" if fmt == "carousel" else ("frame" if fmt == "story" else "post")
            path = os.path.join(pdir, f"{name}-{i + 1:02d}.png" if len(slides) > 1 else f"{name}.png")
            img.save(path, optimize=True)
            made.append(path)
            imgs.append(img)
        rows.append((f"{pid}  ({fmt}, {len(imgs)})", imgs))
    preview = None
    if rows:
        preview = contact_sheet(rows, os.path.join(a.out, PREVIEW_TIDY if a.tidy else "preview.png"), theme, fonts)
    if a.tidy:
        print(f"Done: {len(made)} files in {os.path.abspath(a.out)}")
        for p in made:
            print("  " + os.path.relpath(p, a.out))
        print(f"  {PREVIEW_TIDY}  (all pieces at a glance)")
        print("WARNINGS:\n  - " + "\n  - ".join(WARNINGS) if WARNINGS else "No warnings.")
        return
    zpath = os.path.join(a.out, "creatives.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        # everything rendered so far in this folder (so --only re-renders keep the other pieces)
        for root, _, files in os.walk(a.out):
            for fn in sorted(files):
                if fn.endswith((".png", ".mp4")) and fn not in ("preview.png", PREVIEW_TIDY):
                    fp = os.path.join(root, fn)
                    z.write(fp, os.path.relpath(fp, a.out))
    report = dict(files=[os.path.relpath(p, a.out) for p in made], preview="preview.png" if preview else None,
                  zip="creatives.zip", warnings=WARNINGS)
    with open(os.path.join(a.out, "report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(f"Done: {len(made)} files in {os.path.abspath(a.out)}")
    for p in made:
        print("  " + os.path.relpath(p, a.out))
    print("  preview.png  (all pieces at a glance)")
    print("  creatives.zip")
    if WARNINGS:
        print("WARNINGS:")
        for w in WARNINGS:
            print("  - " + w)
    else:
        print("No warnings.")


def render_reel_novideo(piece, theme, fonts, brand, pdir, dir_pref):
    global find_ffmpeg
    real = find_ffmpeg
    find_ffmpeg = lambda: None  # noqa
    try:
        WARN_BEFORE = len(WARNINGS)
        r = render_reel(piece, theme, fonts, brand, pdir, dir_pref)
        del WARNINGS[WARN_BEFORE:]
        return r
    finally:
        find_ffmpeg = real


if __name__ == "__main__":
    main()
