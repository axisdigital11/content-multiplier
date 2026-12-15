#!/usr/bin/env python3
"""CONTENT MULTIPLIER - pro auto-edit for a video the creator filmed (by Dolev Harush | AXIS).

Runs only where you can run commands on the user's computer (Claude Code). Free and local.

  1) prepare: 9:16 1080x1920, cut the silences, transcribe word by word (local whisper)
     python edit_video.py prepare RAW.mp4 --work DIR [--model PATH] [--lang he] [--no-cut]
     -> DIR/cut.mp4, DIR/captions.srt (lines), DIR/words.json (word timings), DIR/info.json

  2) Claude fixes misheard words in captions.srt (timings stay), marks *key words*, and writes
     DIR/plan.json - the edit: hook, punch boxes, chips, chapter pills, full-screen cards
     (list / number / statement / bars), emphasis, end card. See references/video-editing.md.

  3) render: camera punch-ins and zoom-outs on every cut, word-by-word captions, the plan's
     animated graphics, synthesised sound effects, voice levelled to -14 LUFS, end card.
     python edit_video.py render --work DIR [--plan DIR/plan.json] [--hook "..."] [--name "..."]
            [--handle @x] [--style dark|light|bold] [--accent #hex] [--out final.mp4]
     Check frames first, without rendering the whole video:  render ... --frames 1.5,9,22

Needs: Python + Pillow, ffmpeg with the whisper filter (ffmpeg 8+, Windows `winget install
Gyan.FFmpeg`) or whisper-cli (Mac `brew install whisper.cpp`), and a ggml model (default
~/.cache/whisper-models/ivrit-large-v3-turbo.bin, see references/local-transcription.md).
Nothing is uploaded anywhere. Sound effects are generated in code (sfx_synth.py), no files.
"""
import argparse
import bisect
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_creatives as mc  # noqa: E402  (fonts, theme, Hebrew/RTL layout)
import sfx_synth as sfx  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageOps  # noqa: E402

W, H, FPS = 1080, 1920, 30
DEFAULT_MODEL = os.path.join(os.path.expanduser("~"), ".cache", "whisper-models", "ivrit-large-v3-turbo.bin")
WARN = []
INK = (26, 23, 20)
WHITE = (255, 255, 255)


def die(msg):
    sys.exit("ERROR: " + msg)


def warn(msg):
    WARN.append(msg)


def ffmpeg_bin():
    exe = shutil.which("ffmpeg")
    if not exe:
        die("ffmpeg not found. Windows: winget install Gyan.FFmpeg  |  Mac: brew install ffmpeg")
    return exe


def run(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def probe(ff, path):
    _, _, err = run([ff, "-hide_banner", "-i", path])
    dur = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    size = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", err)
    rot = re.search(r"rotate\s*:\s*(-?\d+)|rotation of (-?[\d.]+)", err)
    if not dur:
        die(f"can't read the video: {path}")
    seconds = int(dur.group(1)) * 3600 + int(dur.group(2)) * 60 + float(dur.group(3))
    w, h = (int(size.group(1)), int(size.group(2))) if size else (W, H)
    if rot and abs(float(rot.group(1) or rot.group(2) or 0)) % 180 == 90:
        w, h = h, w
    return seconds, w, h, "Audio:" in err


# =========================================================================== prepare
def keep_intervals(ff, path, duration, noise_db, min_silence, pad):
    _, _, err = run([ff, "-hide_banner", "-i", path, "-vn", "-af",
                     f"silencedetect=noise={noise_db}dB:d={min_silence}", "-f", "null", "-"])
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    silences = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else duration
        silences.append((max(0.0, s), min(duration, e)))
    keep, t = [], 0.0
    for s, e in silences:
        a, b = t, s + pad
        if b - a > 0.2:
            keep.append((max(0.0, a), min(duration, b)))
        t = max(t, e - pad)
    if duration - t > 0.2:
        keep.append((t, duration))
    merged = []
    for a, b in keep:
        if merged and a <= merged[-1][1] + 0.05:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged or [(0.0, duration)]


def frame_filter(w, h):
    if w / h <= 0.8:  # portrait-ish: fill and crop
        return "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1"
    # landscape / square: blurred background + the full frame in the middle
    return ("split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
            "boxblur=30:2,eq=brightness=-0.12[bg];[b]scale=1080:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1")


def strip_marks(text):
    # whisper wraps RTL lines in invisible bidi marks (U+202B etc.); the font draws them as boxes
    return " ".join("".join(ch for ch in text if unicodedata.category(ch) != "Cf" and ch != "�").split())


def parse_srt(path):
    with open(path, encoding="utf-8-sig") as fh:
        raw = fh.read().replace("\r\n", "\n")
    out = []
    for block in re.split(r"\n\s*\n", raw.strip()):
        lines = block.strip().split("\n")
        for i, ln in enumerate(lines):
            m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", ln)
            if m:
                g = [int(x) for x in m.groups()]
                s = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
                e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
                text = strip_marks(" ".join(x.strip() for x in lines[i + 1:] if x.strip()))
                if text and e >= s:
                    out.append((s, max(e, s + 0.06), text))
                break
    return out


def split_timed(s, e, text):
    """One timed piece of text -> timed words, time shared by character count."""
    toks = text.split()
    if not toks:
        return []
    lens = [max(1, len(t)) for t in toks]
    total, t0, out = sum(lens), s, []
    for tok, ln in zip(toks, lens):
        d = (e - s) * ln / total
        out.append((t0, t0 + d, tok))
        t0 += d
    return out


def fmt_ts(t):
    ms = int(round(t * 1000))
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def group_lines(words, max_words=4, max_chars=24):
    lines, cur = [], []
    for i, w in enumerate(words):
        if cur and (len(cur) >= max_words or len(" ".join(x[2] for x in cur + [w])) > max_chars
                    or w[0] - cur[-1][1] > 0.5):
            lines.append(cur)
            cur = []
        cur.append(w)
        if re.search(r"[.,?!:;]$", w[2]):
            lines.append(cur)
            cur = []
    if cur:
        lines.append(cur)
    return [(ln[0][0], ln[-1][1], " ".join(x[2] for x in ln)) for ln in lines]


def transcribe(ff, video, work, model, lang):
    """-> list of timed words [(s, e, word)], engine name."""
    model = os.path.abspath(model)
    if not os.path.exists(model):
        die(f"whisper model not found: {model} (see references/local-transcription.md)")
    _, out_txt, err_txt = run([ff, "-hide_banner", "-h", "filter=whisper"])
    help_txt = out_txt + err_txt
    if "whisper AVOptions" in help_txt or "Transcribe audio using whisper" in help_txt:
        mdir, mname = os.path.split(model)
        tmp = "cm-words-tmp.srt"
        word_level = "max_len" in help_txt
        opts = f"model={mname}:language={lang}:queue=10:destination={tmp}:format=srt"
        if word_level:
            opts += ":max_len=1"
        # run from the model folder with relative names: a Windows drive letter (C:) breaks filter options
        code, _, err = run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", os.path.abspath(video),
                            "-vn", "-af", "whisper=" + opts, "-f", "null", "-"], cwd=mdir)
        produced = os.path.join(mdir, tmp)
        if code != 0 or not os.path.exists(produced):
            die("transcription failed: " + err[-400:])
        segs = parse_srt(produced)
        os.remove(produced)
        engine = "ffmpeg-whisper"
    else:
        cli = shutil.which("whisper-cli") or shutil.which("whisper-cpp")
        if not cli:
            die("no whisper available: install ffmpeg 8+ with the whisper filter (Windows: winget install "
                "Gyan.FFmpeg) or whisper.cpp (Mac: brew install whisper.cpp)")
        wav = os.path.join(work, "audio16k.wav")
        run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", video, "-vn", "-ar", "16000", "-ac", "1",
             "-c:a", "pcm_s16le", wav])
        base = os.path.join(work, "words-tmp")
        code, _, err = run([cli, "-m", model, "-l", lang, "-ml", "1", "-sow", "-osrt", "-of", base, "-f", wav])
        os.remove(wav)
        if code != 0 or not os.path.exists(base + ".srt"):
            die("transcription failed: " + err[-400:])
        segs = parse_srt(base + ".srt")
        os.remove(base + ".srt")
        engine = "whisper-cli"
    words = []
    for s, e, text in segs:
        words.extend(split_timed(s, e, text))
    if not words:
        die("no speech found in the video")
    return words, engine


def cmd_prepare(a):
    ff = ffmpeg_bin()
    src = os.path.abspath(a.video)
    if not os.path.exists(src):
        die(f"video not found: {src}")
    os.makedirs(a.work, exist_ok=True)
    duration, w, h, has_audio = probe(ff, src)
    if not has_audio:
        die("this video has no audio track - nothing to caption")
    keep = [(0.0, duration)] if a.no_cut else keep_intervals(ff, src, duration, a.noise, a.min_silence, 0.12)
    sel = "+".join(f"between(t,{s:.3f},{e:.3f})" for s, e in keep)
    vf = f"[0:v]fps={FPS},select='{sel}',setpts=N/{FPS}/TB,{frame_filter(w, h)}[v]"
    af = f"[0:a]aselect='{sel}',asetpts=N/SR/TB,aresample=48000[a]"
    cut = os.path.join(a.work, "cut.mp4")
    code, _, err = run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", src,
                        "-filter_complex", vf + ";" + af, "-map", "[v]", "-map", "[a]",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-bf", "0", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", cut])
    if code != 0:
        die("cutting failed: " + err[-600:])
    new_dur = probe(ff, cut)[0]
    cuts, acc = [], 0.0
    for s, e in keep[:-1]:
        acc += e - s
        cuts.append(round(acc, 3))
    words, engine = transcribe(ff, cut, a.work, a.model, a.lang)
    with open(os.path.join(a.work, "words.json"), "w", encoding="utf-8") as fh:
        json.dump([[round(s, 3), round(e, 3), t] for s, e, t in words], fh, ensure_ascii=False)
    srt = os.path.join(a.work, "captions.srt")
    with open(srt, "w", encoding="utf-8") as fh:
        for i, (s, e, t) in enumerate(group_lines(words), 1):
            fh.write(f"{i}\n{fmt_ts(s)} --> {fmt_ts(e)}\n{t}\n\n")
    info = dict(source=src, source_seconds=round(duration, 2), edited_seconds=round(new_dur, 2),
                removed_seconds=round(duration - new_dur, 2), kept_parts=len(keep), cuts=cuts,
                words=len(words), transcriber=engine, captions=os.path.abspath(srt), cut=os.path.abspath(cut))
    with open(os.path.join(a.work, "info.json"), "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=2)
    print(json.dumps(info, ensure_ascii=False, indent=2))
    print("Next: fix misheard words in captions.srt (keep the timings), write plan.json, then `render`.")


# =========================================================================== easing / helpers
def clamp(v, a=0.0, b=1.0):
    return a if v < a else b if v > b else v


def prog(t, a, d):
    return clamp((t - a) / d) if d > 0 else (1.0 if t >= a else 0.0)


def e_out(p):
    return 1 - (1 - p) ** 3


def e_expo(p):
    return 1.0 if p >= 1 else 1 - 2 ** (-10 * p)


def e_back(p, s=1.7):
    c3 = s + 1
    return 1 + c3 * (p - 1) ** 3 + s * (p - 1) ** 2


FADE = 0.3  # soft scene change


def mixc(a, b, t):
    return mc.mix(a, b, t)


def norm_word(s):
    return re.sub(r"[^\w]", "", mc.clean(s)).lower()


def scaled(im, k, alpha=1.0):
    if abs(k - 1) > 0.01:
        im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.BILINEAR)
    if alpha < 0.999:
        im = im.copy()
        a = im.getchannel("A").point(lambda v: int(v * alpha))
        im.putalpha(a)
    return im


def paste(canvas, sp, x, y):
    x, y = int(round(x)), int(round(y))
    if sp is None or x >= canvas.width or y >= canvas.height or x + sp.width <= 0 or y + sp.height <= 0:
        return
    if x < 0 or y < 0:
        sp = sp.crop((max(0, -x), max(0, -y), sp.width, sp.height))
        x, y = max(0, x), max(0, y)
    canvas.alpha_composite(sp, (x, y))


def place(canvas, sp, cx, cy, scale=1.0, alpha=1.0, blur=0.0, anchor="c"):
    """Draw a sprite centred (anchor c), right-anchored (r: cx = right edge) or left-anchored (l)."""
    if sp is None or alpha <= 0.01 or scale <= 0.01:
        return
    if blur > 0.4:
        sp = sp.filter(ImageFilter.GaussianBlur(blur))
    sp = scaled(sp, scale, alpha)
    x = cx - sp.width / 2 if anchor == "c" else cx - sp.width if anchor == "r" else cx
    paste(canvas, sp, x, cy - sp.height / 2)


def vgrad_alpha(width, height, stops, color=(0, 0, 0)):
    """Vertical gradient sprite; stops = [(0..1 position, alpha 0..1)]."""
    col = Image.new("L", (1, height))
    px = col.load()
    for y in range(height):
        p = y / max(1, height - 1)
        a = stops[-1][1]
        for (p0, a0), (p1, a1) in zip(stops, stops[1:]):
            if p0 <= p <= p1:
                a = a0 + (a1 - a0) * ((p - p0) / (p1 - p0) if p1 > p0 else 0)
                break
        else:
            if p < stops[0][0]:
                a = stops[0][1]
        px[0, y] = int(255 * a)
    im = Image.new("RGBA", (width, height), color + (0,))
    im.putalpha(col.resize((width, height)))
    return im


def radial_bg(center, edge, cy=0.3, rx=1.2, ry=0.8):
    sw, sh = 108, 192
    small = Image.new("RGB", (sw, sh))
    px = small.load()
    for y in range(sh):
        for x in range(sw):
            d = math.hypot((x / sw - 0.5) / rx, (y / sh - cy) / ry) * 2
            px[x, y] = mixc(center, edge, clamp(d))
    return small.resize((W, H), Image.BICUBIC)


# =========================================================================== text sprites
class Sprite:
    def __init__(self, im, ranges=None, size=0):
        self.im, self.ranges, self.size = im, ranges or {}, size


def words_of(text):
    return [tok for para in mc.parse_rich(text) for tok in para]


def _layout(fonts, words, size, weight, key_weight, key_scale, base):
    pieces = []
    for wi, w in enumerate(words):
        for p in mc.split_pieces([w]):
            p["w"] = wi
            pieces.append(p)
    vis, glued = mc.visual_line(pieces, base)
    space = fonts.get(size, weight).getlength(" ") * 1.15
    items, x = [], 0.0
    for idx, ((s, k), g) in enumerate(zip(vis, glued)):
        wi = pieces[k]["w"]
        key = bool(words[wi].get("a"))
        f = fonts.get(max(8, round(size * (key_scale if key else 1))), key_weight if key else weight)
        wd = f.getlength(s)
        items.append((x, s, f, wi, wd, key))
        x += wd + (0 if (g or idx == len(vis) - 1) else space)
    return items, x


def line_sprite(fonts, words, size, weight=800, color=WHITE, accent=None, base=None, key_weight=900,
                key_scale=1.0, shadow=0.0, max_w=None, min_size=24):
    """One line of words (RTL-aware) -> Sprite with per-word x ranges."""
    if isinstance(words, str):
        words = words_of(words)
    if not words:
        return None
    base = base or mc.detect_base(" ".join(w["t"] for w in words))
    accent = accent or color
    items, width = _layout(fonts, words, size, weight, key_weight, key_scale, base)
    while max_w and width > max_w and size > min_size:
        size -= 2
        items, width = _layout(fonts, words, size, weight, key_weight, key_scale, base)
    hmax = size * max(1.0, key_scale)
    pad = int(size * 0.4)
    iw, ih = int(math.ceil(width)) + 2 * pad, int(math.ceil(hmax * 1.32)) + 2 * pad
    base_y = pad + hmax * 1.02
    txt = Image.new("RGBA", (iw, ih), (0, 0, 0, 0))
    d = ImageDraw.Draw(txt)
    ranges = {}
    for x, s, f, wi, wd, key in items:
        d.text((pad + x, base_y), s, font=f, fill=(accent if key else color) + (255,), anchor="ls")
        r = ranges.get(wi)
        ranges[wi] = (min(r[0], pad + x), max(r[1], pad + x + wd)) if r else (pad + x, pad + x + wd)
    if shadow > 0:
        sh = Image.new("RGBA", (iw, ih), (0, 0, 0, 0))
        ds = ImageDraw.Draw(sh)
        for x, s, f, wi, wd, key in items:
            ds.text((pad + x, base_y + size * 0.05), s, font=f, fill=(0, 0, 0, int(255 * shadow)), anchor="ls")
        sh = sh.filter(ImageFilter.GaussianBlur(max(2, size * 0.12)))
        txt = Image.alpha_composite(sh, txt)
    return Sprite(txt, ranges, size)


def block_sprite(fonts, text, max_size, min_size, max_w, max_lines=3, weight=900, color=INK, accent=None,
                 shadow=0.0, lh=1.12, key_scale=1.0, align="c"):
    """Wrapped multi-line text -> RGBA image (lines centred)."""
    paras = mc.parse_rich(text)
    if not paras:
        return None
    base = mc.detect_base(mc.clean(text))
    size, lines = max_size, []
    while True:
        lines = []
        for para in paras:
            cur = []
            for w in para:
                test = cur + [w]
                if cur and _layout(fonts, test, size, weight, 900, key_scale, base)[1] > max_w:
                    lines.append(cur)
                    cur = [w]
                else:
                    cur = test
            lines.append(cur)
        fits = all(_layout(fonts, ln, size, weight, 900, key_scale, base)[1] <= max_w for ln in lines)
        if (len(lines) <= max_lines and fits) or size <= min_size:
            break
        size = max(min_size, size - 4)
    sps = [line_sprite(fonts, ln, size, weight, color, accent, base, key_scale=key_scale, shadow=shadow).im
           for ln in lines]
    step = size * lh * max(1.0, key_scale)
    bw = max(s.width for s in sps)
    bh = int(sps[0].height + step * (len(sps) - 1))
    out = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    for i, s in enumerate(sps):
        if align == "c":
            x = (bw - s.width) // 2
        else:  # start of the reading direction
            x = bw - s.width if base == "R" else 0
        out.alpha_composite(s, (x, int(i * step)))
    return out


# --------------------------------------------------------------------------- icons
def icon_sprite(name, size, color, stroke=9):
    k = 4
    im = Image.new("RGBA", (100 * k, 100 * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = color + (255,)
    sw = stroke * k

    def ln(*pts):
        pts = [(x * k, y * k) for x, y in pts]
        d.line(pts, fill=c, width=sw, joint="curve")
        for x, y in (pts[0], pts[-1]):
            d.ellipse((x - sw / 2, y - sw / 2, x + sw / 2, y + sw / 2), fill=c)

    def circ(cx, cy, r, fill=False):
        box = ((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k)
        d.ellipse(box, fill=c if fill else None, outline=None if fill else c, width=sw)

    if name == "check":
        ln((20, 52), (42, 74), (82, 28))
    elif name == "x":
        ln((26, 26), (74, 74))
        ln((74, 26), (26, 74))
    elif name == "plus":
        ln((50, 18), (50, 82))
        ln((18, 50), (82, 50))
    elif name == "search":
        circ(42, 42, 24)
        ln((60, 60), (84, 84))
    elif name == "star":
        pts = []
        for i in range(10):
            r = 40 if i % 2 == 0 else 17
            a = -math.pi / 2 + i * math.pi / 5
            pts.append((50 + r * math.cos(a), 54 + r * math.sin(a)))
        ln(*(pts + [pts[0]]))
    elif name == "heart":
        pts = []
        for i in range(41):
            tt = i / 40 * 2 * math.pi
            x = 16 * math.sin(tt) ** 3
            y = 13 * math.cos(tt) - 5 * math.cos(2 * tt) - 2 * math.cos(3 * tt) - math.cos(4 * tt)
            pts.append((50 + x * 2.3, 48 - y * 2.3))
        ln(*pts)
    elif name == "arrow":
        ln((14, 50), (86, 50))
        ln((64, 28), (86, 50), (64, 72))
    elif name == "clock":
        circ(50, 50, 36)
        ln((50, 30), (50, 52), (66, 62))
    elif name == "people":
        circ(36, 36, 14)
        circ(68, 40, 11)
        d.arc((12 * k, 60 * k, 60 * k, 108 * k), 180, 360, fill=c, width=sw)
        d.arc((56 * k, 60 * k, 92 * k, 96 * k), 200, 340, fill=c, width=sw)
    elif name == "chart":
        ln((14, 84), (86, 84))
        ln((14, 74), (38, 50), (56, 62), (86, 26))
    elif name == "book":
        ln((50, 28), (38, 21), (12, 24), (12, 80), (38, 77), (50, 84), (62, 77), (88, 80), (88, 24), (62, 21), (50, 28))
        ln((50, 28), (50, 84))
    elif name == "bulb":
        circ(50, 42, 26)
        ln((40, 76), (60, 76))
        ln((43, 87), (57, 87))
    elif name == "money":
        circ(50, 50, 36)
        ln((60, 36), (44, 36), (40, 44), (60, 56), (56, 64), (40, 64))
        ln((50, 26), (50, 74))
    else:  # dot
        circ(50, 50, 16, fill=True)
    return im.resize((size, size), Image.LANCZOS)


# =========================================================================== the edit
class Look:
    """Colours for this edit, from the theme of the pack's designed files."""

    def __init__(self, theme):
        acc = theme.accent
        self.gold = acc if mc.lum(acc) > 0.18 else mixc(acc, WHITE, 0.55)  # accent on video (dark bg)
        self.cream = mixc((248, 244, 237), acc, 0.05)
        deep = acc
        for _ in range(12):
            if mc.contrast(deep, self.cream) >= 3.3:
                break
            deep = mixc(deep, (0, 0, 0), 0.12)
        self.deep = deep  # accent on light cards
        self.ink = INK
        self.pill_a, self.pill_b = mixc(acc, (0, 0, 0), 0.12), mixc(acc, (0, 0, 0), 0.42)
        self.chip = mixc((244, 239, 230), acc, 0.04)
        self.cream_bg = radial_bg(mixc((252, 249, 244), acc, 0.03), mixc((236, 228, 215), acc, 0.06))
        self.dark_bg = radial_bg((42, 36, 30), (14, 12, 10), cy=0.4, rx=1.0, ry=0.7)


def get_items(raw, keys):
    """[[at, text, icon], ...] or [{"at":..,"text":..}] -> list of dicts."""
    out = []
    for it in raw or []:
        if isinstance(it, dict):
            out.append(it)
        elif isinstance(it, (list, tuple)):
            out.append({k: v for k, v in zip(keys, it)})
        elif isinstance(it, str):
            out.append({"text": it})
    return out


def num(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


class Edit:
    def __init__(self, a, plan, fonts, look, words, duration, cuts):
        self.a, self.P, self.fonts, self.L = a, plan, fonts, look
        self.dur = duration
        self.words = words
        self.sfx = []  # (t, name)
        P = plan
        keys = [norm_word(k) for k in P.get("keywords", []) if norm_word(k)]
        for w in words:
            if not w["key"] and keys:
                n = norm_word(w["t"])
                w["key"] = any(n == k or (n.endswith(k) and len(n) - len(k) <= 2) for k in keys)
        self.base = mc.detect_base(" ".join(w["t"] for w in words[:30]))
        self.rtl = self.base == "R"
        self._hook(P.get("hook"))
        self._cards(P.get("cards"))
        self._overlays()
        self._end_card(P.get("end_card", None))
        self.total = self.dur + (self.end["seconds"] if self.end else 0)
        self._captions()
        self._camera(cuts)
        self._emphasis(P.get("emphasis"))
        self.vign = vgrad_alpha(W, int(H * 0.56), [(0, 0), (0.32, 0.45), (0.54, 0.55), (0.82, 0.2), (1, 0.2)])
        self.vign_y = int(H * 0.44)

    # ------------------------------------------------------------------ hook
    def _hook(self, spec):
        self.hook = None
        if isinstance(spec, str):
            spec = {"text": spec}
        spec = spec or ({"text": self.a.hook} if self.a.hook else None)
        if not spec or not spec.get("text"):
            self.hook_end = 0.0
            return
        toks = words_of(spec["text"])
        f, L = self.fonts, self.L
        big_first = bool(re.fullmatch(r"[\d.,%+₪$€]+", toks[0]["t"])) and len(toks) > 1
        # when the hook is what they say first, each word pops in as it is spoken
        times, j = [], 0
        spoken = [w for w in self.words if w["s"] < 8]
        for tok in toks:
            n, hit = norm_word(tok["t"]), None
            for k in range(j, min(j + 4, len(spoken))):
                if norm_word(spoken[k]["t"]) == n:
                    hit = k
                    break
            if hit is not None:
                times.append(spoken[hit]["s"])
                j = hit + 1
            else:
                times.append(None)
        matched = sum(1 for x in times if x is not None)
        if matched >= max(2, 0.6 * len(toks)):
            last = 0.0
            for i, x in enumerate(times):
                times[i] = last + 0.12 if x is None else max(x, last)
                last = times[i]
            times[0] = 0.0
            end = num(spec.get("end")) or self.a.hook_seconds or clamp(spoken[min(j, len(spoken)) - 1]["e"] + 0.45, 2.2, 6.0)
        else:
            end = num(spec.get("end")) or self.a.hook_seconds or 3.0
            step = min(0.24, max(0.1, (end - 1.0) / max(1, len(toks))))
            times = [0.0] + [0.2 + i * step for i in range(len(toks) - 1)]
        end = clamp(end, 1.2, self.dur)
        # layout
        sprites = []
        for i, tok in enumerate(toks):
            if big_first and i == 0:
                sp = line_sprite(f, [dict(tok, a=False)], 270, 900, L.gold, shadow=0.5)
            elif big_first and i == 1:
                sp = line_sprite(f, [dict(tok, a=False)], 140, 900, WHITE, shadow=0.5)
            else:
                sp = None
            sprites.append(sp)
        rest = [i for i in range(len(toks)) if sprites[i] is None]
        size = 100
        while True:
            for i in rest:
                k = toks[i]["a"]
                sprites[i] = line_sprite(f, [toks[i]], int(size * (1.22 if k else 1)), 900 if k else 800,
                                         L.gold if k else WHITE, shadow=0.5)
            lines = self._wrap([i for i in rest], sprites, W - 140)
            if len(lines) <= (3 if big_first else 4) or size <= 60:
                break
            size -= 8
        if big_first:
            lines = [[0, 1]] + lines
        rows, y = [], 0
        for ln in lines:
            hgt = max(sprites[i].im.height for i in ln) * 0.78
            rows.append((ln, y + hgt / 2))
            y += hgt
        top = H * 0.6 - y / 2
        pos = {}
        for ln, cy in rows:
            order = ln[::-1] if self.rtl else ln
            ew = [sprites[i].im.width - 2 * int(sprites[i].size * 0.4) for i in order]
            gap = 34
            width = sum(ew) + gap * (len(order) - 1)
            x = (W - width) / 2
            for i, w_ in zip(order, ew):
                pos[i] = (x + w_ / 2, top + cy)
                x += w_ + gap
        self.hook = dict(toks=toks, sprites=sprites, pos=pos, times=times, big_first=big_first)
        self.hook_end = end
        self.hook_band = vgrad_alpha(W, int(H * 0.6), [(0, 0), (0.2, 0.65), (0.58, 0.7), (0.8, 0.1), (1, 0.1)])
        self.sfx.append((0.0, "impact"))
        for i, tok in enumerate(toks):
            if i and (tok["a"] or (big_first and i == 1)):
                self.sfx.append((times[i], "pop"))

    def _wrap(self, idx, sprites, max_w):
        lines, cur, wsum = [], [], 0
        for i in idx:
            w = sprites[i].im.width - 2 * int(sprites[i].size * 0.4)
            if cur and wsum + w + 26 > max_w:
                lines.append(cur)
                cur, wsum = [], 0
            cur.append(i)
            wsum += w + 26
        if cur:
            lines.append(cur)
        return lines

    def draw_hook(self, cv, t):
        hk = self.hook
        if not hk or t >= self.hook_end:
            return
        fade = clamp((self.hook_end - t) / FADE)
        band = self.hook_band if fade > 0.99 else scaled(self.hook_band, 1.0, fade)
        paste(cv, band, 0, int(H * 0.4))
        for i, tok in enumerate(hk["toks"]):
            t0 = hk["times"][i]
            if t < t0:
                continue
            big = tok["a"] or (hk["big_first"] and i < 2)
            cx, cy = hk["pos"][i]
            if big:
                p = prog(t, t0, 0.3)
                s, al, dy = 1.6 - 0.6 * e_expo(p), min(1.0, p * 3), 0
            else:
                p = prog(t, t0, 0.2)
                s, al, dy = 0.6 + 0.4 * e_back(p, 2), p, 30 * (1 - p)
            place(cv, hk["sprites"][i].im, cx, cy + dy, s, al * fade)

    # ------------------------------------------------------------------ cards
    def _cards(self, raw):
        self.cards = []
        f, L = self.fonts, self.L
        for c in raw or []:
            at, end, typ = num(c.get("at")), num(c.get("end")), c.get("type", "statement")
            if at is None or end is None or end <= at or at >= self.dur:
                warn(f"card skipped (needs at < end inside the video): {c}")
                continue
            end = min(end, self.dur)
            card = dict(type=typ, at=at, end=end, captions=bool(c.get("captions", False)), el=[])
            if typ == "list":
                items = get_items(c.get("items"), ["at", "text", "icon"])[:6]
                if c.get("title"):
                    card["title"] = line_sprite(f, c["title"], 48, 700, L.deep, max_w=W - 160)
                n = max(1, len(items))
                spacing = min(220, 1050 / n)
                top = max(470, (H - n * spacing) / 2 - 60)
                card["title_y"] = top - 140
                rows = []
                for i, it in enumerate(items):
                    rows.append(dict(at=num(it.get("at"), at + 0.15 + i * 0.35),
                                     sp=self._list_row(i + 1, it.get("text", ""), it.get("icon"), spacing),
                                     cy=top + i * spacing + spacing * 0.43))
                    self.sfx.append((rows[-1]["at"], "pop"))
                card["rows"] = rows
            elif typ == "number":
                card["num"] = line_sprite(f, str(c.get("number", "")), 420, 900, L.gold, max_w=W - 100, min_size=160)
                if c.get("text"):
                    card["word"] = line_sprite(f, c["text"], 160, 900, WHITE, max_w=W - 120, min_size=70)
                    card["word_at"] = num(c.get("text_at"), at + 0.45)
                self.sfx.append((at, "impact"))
            elif typ == "bars":
                if c.get("title"):
                    card["title"] = block_sprite(f, c["title"], 80, 52, W - 140, 2, 900, INK, L.deep)
                bars = get_items(c.get("bars"), ["at", "label", "value"])[:4]
                n = max(1, len(bars))
                bw = min(200, (W - 340 - 40 * (n - 1)) / n)
                gap = (W - 340 - bw * n) / max(1, n - 1) if n > 1 else 0
                out = []
                for i, b in enumerate(bars):
                    v = clamp(num(b.get("value"), 1.0), 0.05, 1.0)
                    slot = (n - 1 - i) if self.rtl else i
                    bx = W / 2 if n == 1 else 170 + slot * (bw + gap) + bw / 2
                    out.append(dict(at=num(b.get("at"), at + 0.4 + i * 0.35), v=v,
                                    x=bx, bar=self._bar(int(bw)),
                                    label=line_sprite(f, b.get("label", ""), 46, 800, INK, max_w=bw + 60)))
                    self.sfx.append((out[-1]["at"], "pop"))
                card["bars"] = out
                big = c.get("big")
                if isinstance(big, dict) and big.get("text"):
                    card["big"] = self._big_line(big.get("text"), big.get("small", ""))
                    card["big_at"] = num(big.get("at"), at + 1.6)
                    self.sfx.append((card["big_at"], "impact"))
            else:  # statement
                card["type"] = "statement"
                if c.get("kicker"):
                    card["title"] = line_sprite(f, c["kicker"], 48, 700, L.deep, max_w=W - 160)
                card["text"] = block_sprite(f, c.get("text", ""), 124, 64, W - 160, 4, 900, INK, L.deep)
                self.sfx.append((at, "impact"))
            self.sfx.append((max(0.0, at - 0.06), "whoosh"))
            if end < self.dur - 0.2:
                self.sfx.append((end - 0.04, "whoosh-short"))
            self.cards.append(card)
        self.cards.sort(key=lambda c: c["at"])
        self.card_starts = [c["at"] for c in self.cards]

    def _list_row(self, n, text, icon, spacing):
        f, L = self.fonts, self.L
        rh = int(min(190, spacing - 20))
        numsp = line_sprite(f, "%02d" % n, int(rh * 0.58), 900, L.deep)
        ic = icon_sprite(icon, int(rh * 0.55), INK, 7) if icon else None
        avail = W - 260 - numsp.im.width - (ic.width + 24 if ic else 0) - 70
        tx = line_sprite(f, text, int(rh * 0.55), 900, INK, L.deep, max_w=avail, min_size=40)
        row = Image.new("RGBA", (W - 260, rh), (0, 0, 0, 0))
        parts = [numsp.im] + ([ic] if ic else []) + [tx.im]
        x = row.width if self.rtl else 0
        for p in parts:
            if self.rtl:
                x -= p.width
                row.alpha_composite(p, (int(x), int((rh - p.height) / 2)))
                x -= 24
            else:
                row.alpha_composite(p, (int(x), int((rh - p.height) / 2)))
                x += p.width + 24
        ImageDraw.Draw(row).rectangle((0, rh - 3, row.width, rh), fill=L.deep + (64,))
        return row

    def _bar(self, bw):
        L = self.L
        bh = 350
        g = Image.new("RGBA", (bw, bh))
        d = ImageDraw.Draw(g)
        top, bot = mixc(L.deep, WHITE, 0.25), L.deep
        for y in range(bh):
            d.line((0, y, bw, y), fill=mixc(top, bot, y / bh) + (255,))
        mask = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, bw - 1, bh + 20), radius=22, fill=255)
        g.putalpha(mask)
        return g

    def _big_line(self, big, small):
        f, L = self.fonts, self.L
        a = line_sprite(f, big, 118, 900, L.deep, max_w=W - 160, min_size=60)
        if not small:
            return a.im
        b = line_sprite(f, small, 70, 900, INK, max_w=360, min_size=40)
        wd = a.im.width + b.im.width - 20
        out = Image.new("RGBA", (wd, max(a.im.height, b.im.height)), (0, 0, 0, 0))
        hb = out.height
        if self.rtl:
            out.alpha_composite(a.im, (wd - a.im.width, hb - a.im.height))
            out.alpha_composite(b.im, (0, hb - b.im.height - int(a.size * 0.08)))
        else:
            out.alpha_composite(a.im, (0, hb - a.im.height))
            out.alpha_composite(b.im, (wd - b.im.width, hb - b.im.height - int(a.size * 0.08)))
        return out

    def card_at(self, t):
        i = bisect.bisect_right(self.card_starts, t) - 1
        if i >= 0 and t < self.cards[i]["end"]:
            return self.cards[i]
        return None

    def draw_card(self, c, t):
        L = self.L
        dark = c["type"] == "number"
        cv = (L.dark_bg if dark else L.cream_bg).convert("RGBA")
        r = t - c["at"]
        if c.get("title") is not None:
            p = prog(r, 0.02, 0.25)
            sp = c["title"].im if isinstance(c["title"], Sprite) else c["title"]
            ty = c.get("title_y", 330) if c["type"] == "list" else (H * 0.3 if c["type"] == "statement" else 170 + sp.height / 2)
            place(cv, sp, W / 2, ty - 20 * (1 - e_out(p)), 1.0, p)
        if c["type"] == "list":
            for row in c["rows"]:
                p = prog(t, row["at"], 0.3)
                if p > 0:
                    place(cv, row["sp"], W / 2 - 120 * (1 - e_back(p, 1.6)), row["cy"], 1.0, min(1.0, p * 2))
        elif c["type"] == "number":
            p = prog(r, 0, 0.3)
            place(cv, c["num"].im, W / 2, 650, 1.8 - 0.8 * e_expo(p), min(1.0, p * 2))
            if c.get("word"):
                p = prog(t, c["word_at"], 0.25)
                place(cv, c["word"].im, W / 2, 1010 + 60 * (1 - e_back(p, 2)), 1.0, p)
        elif c["type"] == "statement":
            p = prog(r, 0, 0.3)
            place(cv, c["text"], W / 2, H * 0.45, 1.25 - 0.25 * e_expo(p), min(1.0, p * 2))
        elif c["type"] == "bars":
            floor = 760
            for b in c["bars"]:
                p = prog(t, b["at"], 0.45)
                if p <= 0:
                    continue
                hgt = int(350 * b["v"] * max(0.02, e_back(p, 1.4)))
                bar = b["bar"].resize((b["bar"].width, max(2, hgt)), Image.BILINEAR)
                paste(cv, bar, b["x"] - bar.width / 2, floor - hgt)
                lp = prog(t, b["at"], 0.2)
                place(cv, b["label"].im, b["x"], floor + 40 + 20 * (1 - lp), 1.0, lp)
            if c.get("big") is not None:
                p = prog(t, c["big_at"], 0.3)
                place(cv, c["big"], W / 2, 930, 1.6 - 0.6 * e_expo(p), min(1.0, p * 2))
        # slow push-in over the whole card
        z = 1.0 + 0.04 * clamp(r / max(0.5, c["end"] - c["at"]))
        if z > 1.002:
            cw, ch = W / z, H / z
            cv = cv.resize((W, H), Image.BILINEAR, box=((W - cw) / 2, (H - ch) / 2, (W + cw) / 2, (H + ch) / 2))
        return cv

    # ------------------------------------------------------------------ overlays on the video
    def _overlays(self):
        f, L, P = self.fonts, self.L, self.P
        self.punches = []
        for p in P.get("punch", []) or []:
            at, end = num(p.get("at")), num(p.get("end"))
            if at is None or not p.get("text"):
                continue
            end = end if end and end > at else at + 1.6
            tx = line_sprite(f, p["text"], 74, 900, WHITE, L.gold, max_w=W - 200, min_size=44)
            pad_x, pad_y = 44, 14
            box = Image.new("RGBA", (tx.im.width + 2 * pad_x - 30, tx.im.height + 2 * pad_y - 30), (0, 0, 0, 0))
            ImageDraw.Draw(box).rounded_rectangle((1, 1, box.width - 2, box.height - 2), radius=28,
                                                  fill=(14, 12, 10, 184), outline=L.gold + (90,), width=2)
            box.alpha_composite(tx.im, ((box.width - tx.im.width) // 2, (box.height - tx.im.height) // 2))
            self.punches.append((at, end, box))
            self.sfx.append((at, "click-soft"))
        self.pills = []
        for c in P.get("chapters", []) or []:
            at, end = num(c.get("at")), num(c.get("end"))
            if at is None or not c.get("text"):
                continue
            end = end if end and end > at else at + 4
            words = ([{"t": str(c["num"]), "a": True}] if c.get("num") else []) + words_of(c["text"])
            tx = line_sprite(f, words, 40, 700, WHITE, mixc(L.gold, WHITE, 0.55))
            pw, ph = tx.im.width + 30, tx.im.height - 4
            pill = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
            grad = Image.new("RGBA", (pw, ph))
            gd = ImageDraw.Draw(grad)
            for x in range(pw):
                gd.line((x, 0, x, ph), fill=mixc(L.pill_a, L.pill_b, x / pw) + (255,))
            mask = Image.new("L", (pw, ph), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=ph // 2, fill=255)
            pill.paste(grad, (0, 0), mask)
            pill.alpha_composite(tx.im, ((pw - tx.im.width) // 2, (ph - tx.im.height) // 2))
            self.pills.append((at, end, pill))
        self.chips = []
        for g in P.get("chips", []) or []:
            items = get_items(g.get("items"), ["at", "text", "icon"])[:5]
            if not items:
                continue
            ats = [num(it.get("at"), 0) for it in items]
            end = num(g.get("end"), max(ats) + 3)
            out, y = [], H * 0.17
            for it, at in zip(items, ats):
                chip = self._chip(it.get("text", ""), it.get("icon") or g.get("icon") or "check")
                out.append(dict(at=at, sp=chip, cy=y + chip.height / 2))
                y += chip.height + 20
                self.sfx.append((at, "pop"))
            self.chips.append(dict(items=out, end=end))
        self.lowers = []
        for lo in (P.get("lower", []) or []) + (P.get("name_tag", []) or []):
            at, end = num(lo.get("at")), num(lo.get("end"))
            if at is None or not lo.get("text"):
                continue
            tx = line_sprite(f, lo["text"], 82, 900, WHITE, L.gold, shadow=0.55, max_w=W - 160)
            self.lowers.append((at, end if end and end > at else at + 1.8, tx))
            self.sfx.append((at, "whoosh-short"))
        extra = P.get("sfx")
        if isinstance(extra, list):
            for e in extra:
                if isinstance(e, (list, tuple)) and len(e) >= 2 and e[1] in sfx.SOUNDS:
                    self.sfx.append((num(e[0], 0), e[1]))

    def _chip(self, text, icon):
        f, L = self.fonts, self.L
        tx = line_sprite(f, text, 44, 800, INK, max_w=W * 0.55)
        ic = icon_sprite(icon, 46, L.deep, 9)
        w = tx.im.width + ic.width + 20
        h = max(ic.height, tx.im.height - 26) + 22
        chip = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((6, 10, w - 6, h - 2), radius=22, fill=(0, 0, 0, 80))
        chip.alpha_composite(sh.filter(ImageFilter.GaussianBlur(8)))
        ImageDraw.Draw(chip).rounded_rectangle((2, 2, w - 3, h - 6), radius=22, fill=L.chip + (242,))
        cy = (h - 4) // 2
        if self.rtl:
            chip.alpha_composite(tx.im, (8, cy - tx.im.height // 2))
            chip.alpha_composite(ic, (w - ic.width - 18, cy - ic.height // 2))
        else:
            chip.alpha_composite(ic, (18, cy - ic.height // 2))
            chip.alpha_composite(tx.im, (w - tx.im.width - 8, cy - tx.im.height // 2))
        return chip

    def draw_overlays(self, cv, t):
        L = self.L
        for g in self.chips:
            if t >= g["end"]:
                continue
            fade = clamp((g["end"] - t) / 0.12)
            for it in g["items"]:
                if t < it["at"]:
                    continue
                p = prog(t, it["at"], 0.26)
                dx = 80 * (1 - e_out(p))
                if self.rtl:
                    place(cv, it["sp"], W - 40 + dx, it["cy"], 0.8 + 0.2 * e_back(p, 2), p * fade, anchor="r")
                else:
                    place(cv, it["sp"], 40 - dx, it["cy"], 0.8 + 0.2 * e_back(p, 2), p * fade, anchor="l")
        for at, end, tx in self.lowers:
            if at <= t < end:
                p = prog(t, at, 0.35)
                fade = clamp((end - t) / 0.12)
                x = ((W - 70) if self.rtl else 70) - 140 * (1 - e_expo(p))
                place(cv, tx.im, x, H * 0.755, 1.0, p * fade, anchor="r" if self.rtl else "l")
                lp = e_out(prog(t, at + 0.1, 0.4))
                lw = int(330 * lp)
                if lw > 2:
                    bar = Image.new("RGBA", (lw, 8), L.gold + (int(255 * fade),))
                    bx = (W - 70 - lw) if self.rtl else 70
                    paste(cv, bar, bx, H * 0.755 + tx.im.height / 2 - tx.size * 0.25)
        for at, end, box in self.punches:
            if at <= t < end:
                p = prog(t, at, 0.28)
                fade = clamp((end - t) / 0.12)
                place(cv, box, W / 2, H * 0.615, 0.7 + 0.3 * e_back(p), min(1.0, p * 2) * fade, blur=12 * (1 - p))
        for at, end, pill in self.pills:
            if at <= t < end:
                p = prog(t, at, 0.3)
                fade = clamp((end - t) / 0.12)
                place(cv, pill, W / 2, H * 0.677 + 24 * (1 - e_out(p)), 0.8 + 0.2 * e_back(p, 2), p * fade)

    # ------------------------------------------------------------------ captions
    def _captions(self):
        hidden = [(0.0, self.hook_end)] if self.hook else []
        hidden += [(c["at"], c["end"]) for c in self.cards if not c["captions"]]
        hidden.append((self.dur, 1e9))

        def is_hidden(t):
            return any(a <= t < b for a, b in hidden)

        pages, cur = [], []
        for w in self.words:
            if is_hidden(w["s"] + 0.02):
                if cur:
                    pages.append(cur)
                cur = []
                continue
            length = sum(len(x["t"]) + 1 for x in cur) + len(w["t"])
            if cur and (len(cur) >= 4 or length > 21 or w["s"] - cur[-1]["e"] > 0.6):
                pages.append(cur)
                cur = []
            cur.append(w)
            if re.search(r"[.,?!:;]$", w["t"]):
                pages.append(cur)
                cur = []
        if cur:
            pages.append(cur)
        self.pages = []
        for k, p in enumerate(pages):
            start = p[0]["s"] - 0.05
            nxt = pages[k + 1][0]["s"] - 0.05 if k + 1 < len(pages) else 1e9
            end = min(nxt, p[-1]["e"] + 0.45)
            for a, b in hidden:
                if start < a < end:
                    end = a
            self.pages.append(dict(words=p, start=start, end=end, spr={}))
        self.page_starts = [p["start"] for p in self.pages]
        self.box = self.a.captions_style == "box"
        self._cap_cache = (None, None, None)

    def _page_sprites(self, page, ink):
        if ink in page["spr"]:
            return page["spr"][ink]
        L = self.L
        toks = [{"t": re.sub(r"[.,]+$", "", w["t"]) or w["t"], "a": w["key"]} for w in page["words"]]
        color, key = (WHITE, L.gold) if ink == "light" else (INK, L.deep)
        lit = line_sprite(self.fonts, toks, 74, 800, color, key, base=self.base, key_weight=900,
                          shadow=0.6 if (ink == "light" and not self.box) else 0.0, max_w=W - 140, min_size=46)
        dim = scaled(lit.im, 1.0, 0.34)
        if self.box:
            bx = Image.new("RGBA", lit.im.size, (0, 0, 0, 0))
            ImageDraw.Draw(bx).rounded_rectangle((8, 10, bx.width - 8, bx.height - 10), radius=26,
                                                 fill=(14, 12, 10, 190))
            dim = Image.alpha_composite(bx, dim)
        page["spr"][ink] = (lit, dim)
        return page["spr"][ink]

    def draw_captions(self, cv, t, ink="light"):
        i = bisect.bisect_right(self.page_starts, t) - 1
        if i < 0 or t >= self.pages[i]["end"]:
            return
        page = self.pages[i]
        lit, dim = self._page_sprites(page, ink)
        n_lit = sum(1 for w in page["words"] if w["s"] <= t + 0.03)
        key = (i, ink, n_lit)
        if self._cap_cache[0] == key:
            img = self._cap_cache[1]
        else:
            img = dim.copy()
            for wi, w in enumerate(page["words"]):
                if w["s"] <= t + 0.03 and wi in lit.ranges:
                    x0, x1 = lit.ranges[wi]
                    img.alpha_composite(lit.im.crop((int(x0) - 6, 0, int(x1) + 6, lit.im.height)), (int(x0) - 6, 0))
            self._cap_cache = (key, img, None)
        p = prog(t, page["start"], 0.12)
        place(cv, img, W / 2, H * (0.53 if ink == "light" else 0.68), 0.9 + 0.1 * e_back(p), min(1.0, p * 2.5))

    # ------------------------------------------------------------------ camera
    def _camera(self, cuts):
        P = self.P
        self.zoom_on = P.get("zoom", True) is not False and not self.a.no_zoom
        pts = [0.0]
        if isinstance(P.get("punches"), list):
            pts += [x for x in (num(v) for v in P["punches"]) if x is not None]
        else:
            forced = set(round(x, 2) for x in cuts)
            if self.hook:
                forced.add(round(self.hook_end, 2))
            for c in self.cards:
                forced.add(round(c["end"], 2))
            cands = sorted(forced | set(round(pg["words"][0]["s"], 2) for pg in self.pages))
            sentence = set()
            for k in range(1, len(self.pages)):
                if re.search(r"[.?!]$", self.pages[k - 1]["words"][-1]["t"]):
                    sentence.add(round(self.pages[k]["words"][0]["s"], 2))
            last = 0.0
            for c in cands:
                gap = c - last
                if (c in forced and gap >= 1.0) or (gap >= 2.0 and (c in sentence or gap >= 3.2)):
                    pts.append(c)
                    last = c
        self.points = sorted(set(round(x, 3) for x in pts if 0 <= x < self.dur))

    def zoom(self, t):
        if not self.zoom_on:
            return 1.0
        i = bisect.bisect_right(self.points, t) - 1
        a = self.points[max(0, i)]
        b = self.points[i + 1] if i + 1 < len(self.points) else self.dur
        zi = 1.14 if i <= 0 else (1.0 if i % 2 else 1.12)
        return zi + 0.05 * (1 - e_out(prog(t, a, 0.25))) + 0.03 * clamp((t - a - 0.25) / max(0.3, b - a - 0.25))

    # ------------------------------------------------------------------ emphasis
    def _emphasis(self, raw):
        """The strongest line: the picture turns black-and-white (no screen shakes, by design)."""
        self.emph = []
        for e in raw or []:
            at = num(e.get("at"))
            if at is None:
                continue
            end = num(e.get("end"), at + 0.8)
            self.emph.append(dict(at=at, end=end))
            self.sfx.append((at, "impact"))

    def mono_amount(self, t):
        for e in self.emph:
            if e["at"] <= t < e["end"]:
                return min(prog(t, e["at"], 0.15), clamp((e["end"] - t) / 0.2))
        return 0.0

    # ------------------------------------------------------------------ end card
    def _end_card(self, spec):
        self.end = None
        if spec is False:
            return
        spec = spec if isinstance(spec, dict) else {}
        handle = mc.clean(self.a.handle or "")
        name = spec.get("name") or self.a.name or handle
        if not name:
            return
        f, L = self.fonts, self.L
        rtl = mc.detect_base(name + " " + (spec.get("sub") or "")) == "R" or (self.rtl and not spec.get("button"))
        sub = spec.get("sub")
        if sub is None:
            sub = handle if handle and handle != name else ""
        btn = spec.get("button") or ("עקבו" if rtl else "Follow")
        done = spec.get("done") or ("עוקבים" if rtl else "Following")
        e = dict(seconds=clamp(num(spec.get("seconds"), 3.2), 1.5, 6.0))
        e["name"] = line_sprite(f, name, 140, 900, INK, max_w=W - 120, min_size=60).im
        e["sub"] = line_sprite(f, sub, 52, 700, L.deep, max_w=W - 140).im if sub else None
        e["btn_a"] = self._button(btn, "plus", L.deep, rtl)
        e["btn_b"] = self._button(done, "check", INK, rtl)
        e["cursor"] = self._cursor()
        self.end = e

    def _button(self, text, icon, fill, rtl):
        f = self.fonts
        tx = line_sprite(f, text, 60, 900, WHITE, max_w=420)
        ic = icon_sprite(icon, 44, WHITE, 11)
        w = max(400, tx.im.width + ic.width + 70)
        h = 130
        b = Image.new("RGBA", (w, h + 30), (0, 0, 0, 0))
        sh = Image.new("RGBA", b.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((10, 22, w - 10, h + 14), radius=30, fill=(60, 40, 20, 90))
        b.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12)))
        ImageDraw.Draw(b).rounded_rectangle((0, 0, w - 1, h - 1), radius=30, fill=fill + (255,))
        total = tx.im.width + ic.width - 20
        x0 = (w - total) / 2
        cy = h / 2
        if rtl:
            b.alpha_composite(ic, (int(x0), int(cy - ic.height / 2)))
            b.alpha_composite(tx.im, (int(x0 + ic.width - 20 + 4), int(cy - tx.im.height / 2)))
        else:
            b.alpha_composite(tx.im, (int(x0 - 4), int(cy - tx.im.height / 2)))
            b.alpha_composite(ic, (int(x0 + tx.im.width - 20), int(cy - ic.height / 2)))
        return b

    def _cursor(self):
        k = 4
        im = Image.new("RGBA", (90 * k, 90 * k), (0, 0, 0, 0))
        pts = [(10, 6), (10, 70), (27, 55), (39, 82), (51, 77), (39, 50), (62, 50)]
        ImageDraw.Draw(im).polygon([(x * k, y * k) for x, y in pts], fill=(255, 255, 255, 255),
                                   outline=(20, 20, 20, 255), width=5 * k)
        return im.resize((90, 90), Image.LANCZOS)

    def draw_end(self, t):
        e, L = self.end, self.L
        cv = L.cream_bg.convert("RGBA")
        r = t - self.dur
        p = prog(r, 0.05, 0.35)
        place(cv, e["name"], W / 2, 640 + 40 * (1 - e_expo(p)), 1.0, p)
        if e["sub"] is not None:
            p = prog(r, 0.25, 0.3)
            place(cv, e["sub"], W / 2, 770 + 20 * (1 - e_out(p)), 1.0, p)
        p = prog(r, 0.45, 0.3)
        click = 1.0
        if 1.3 <= r < 1.46:
            q = (r - 1.3) / 0.08
            click = 1 - 0.1 * (q if q <= 1 else 2 - q)
        btn = e["btn_b"] if r >= 1.38 else e["btn_a"]
        place(cv, btn, W / 2, 980, (0.6 + 0.4 * e_back(p, 2)) * click, p)
        cp = prog(r, 0.7, 0.55)
        if cp > 0:
            cx, cy = W / 2 + 60 + 260 * (1 - e_out(cp)), 1000 + 260 * (1 - e_out(cp))
            paste(cv, scaled(e["cursor"], 1.0, min(1.0, cp * 2)), cx, cy)
        return cv

    # ------------------------------------------------------------------ one frame
    def video_layer(self, frame, t):
        z = self.zoom(t)
        if z > 1.001:
            cw, ch = W / z, H / z
            ox, oy = W * 0.5, H * 0.32
            left = clamp(ox - ox / z, 0, W - cw)
            top = clamp(oy - oy / z, 0, H - ch)
            frame = frame.resize((W, H), Image.BILINEAR, box=(left, top, left + cw, top + ch))
        m = self.mono_amount(t)
        if m > 0.01:
            gray = ImageOps.grayscale(frame).point(lambda v: int(v * 0.8)).convert("RGB")
            frame = gray if m >= 0.99 else Image.blend(frame, gray, m)
        cv = frame.convert("RGBA")
        cv.alpha_composite(self.vign, (0, self.vign_y))
        self.draw_hook(cv, t)
        self.draw_overlays(cv, t)
        if not (self.hook and t < self.hook_end):
            self.draw_captions(cv, t, "light")
        return cv.convert("RGB")

    def card_layer(self, c, t):
        cv = self.draw_card(c, t)
        if c["captions"]:
            self.draw_captions(cv, t, "dark")
        return cv.convert("RGB")

    def _neighbour(self, c, before):
        """The card that touches this one (ends where it starts, or starts where it ends)."""
        for o in self.cards:
            if o is c:
                continue
            if before and abs(o["end"] - c["at"]) < 0.08:
                return o
            if not before and abs(o["at"] - c["end"]) < 0.08:
                return o
        return None

    def compose(self, frame, t):
        """Scenes change with a soft ~0.3 s fade. Animation -> animation: the new one fades in OVER the
        old one, which stays full underneath, so the camera never peeks between them."""
        if self.end and t >= self.dur:
            img = self.draw_end(t).convert("RGB")
            p = prog(t, self.dur, FADE)
            if p < 1:
                img = Image.blend(self.compose(frame, self.dur - 0.001), img, e_out(p))
            return img
        c = self.card_at(t)
        if c is None:
            return self.video_layer(frame, t)
        img = self.card_layer(c, t)
        p_in = prog(t, c["at"], FADE)
        if p_in < 1:
            prev = self._neighbour(c, before=True)
            under = self.card_layer(prev, t) if prev else self.video_layer(frame, t)
            img = Image.blend(under, img, e_out(p_in))
        if not self._neighbour(c, before=False) and not (self.end and c["end"] >= self.dur - 0.05):
            p_out = clamp((c["end"] - t) / FADE)
            if p_out < 1:
                img = Image.blend(self.video_layer(frame, t), img, p_out)
        return img

    # ------------------------------------------------------------------ cover
    def cover_spot(self):
        """A calm moment, mouth closed: before the first word or after the last (best), else the longest pause."""
        w, card_free = self.words, lambda t: not any(c["at"] <= t < c["end"] for c in self.cards)
        if w:
            if w[0]["s"] >= 0.12 and card_free(w[0]["s"] * 0.3):
                return max(0.04, w[0]["s"] * 0.3)
            tail = self.dur - w[-1]["e"]
            if tail >= 0.15 and card_free(w[-1]["e"] + tail * 0.7):
                return w[-1]["e"] + tail * 0.7
        gaps = [(y["s"] - x["e"], (x["e"] + y["s"]) / 2) for x, y in zip(w, w[1:]) if y["s"] - x["e"] >= 0.2]
        gaps = [g for g in gaps if card_free(g[1])]
        return max(gaps)[1] if gaps else min(0.1, self.dur / 2)

    def cover_image(self, frame2x, text):
        """2160x3840 cover: a real frame, text on the body (big first line, two smaller lines, key words
        in gold), soft shade from below, everything inside the 4:5 grid crop."""
        k = 2
        cv = frame2x.convert("RGBA")
        cv.alpha_composite(vgrad_alpha(W * k, int(H * k * 0.5), [(0, 0), (0.35, 0.35), (1, 0.62)]), (0, int(H * k * 0.5)))
        toks = words_of(text or "")
        if not toks:
            return cv.convert("RGB")
        f, L = self.fonts, self.L
        big_first = bool(re.fullmatch(r"[\d.,%+₪$€]+", toks[0]["t"]))
        head = toks[:2] if (big_first and len(toks) > 1) else toks[:1]
        rest = toks[len(head):]
        sh = 0.55
        lines = []
        if big_first and len(head) == 2:
            a_ = line_sprite(f, [dict(head[0], a=False)], 230 * k, 900, L.gold, shadow=sh).im
            b_ = line_sprite(f, [dict(head[1], a=False)], 150 * k, 900, WHITE, shadow=sh, max_w=W * k - 560 * k).im
            gap = -80 * k
            row = Image.new("RGBA", (a_.width + b_.width + gap, max(a_.height, b_.height)), (0, 0, 0, 0))
            first, second = (b_, a_) if self.rtl else (a_, b_)
            row.alpha_composite(first, (0, (row.height - first.height) // 2))
            row.alpha_composite(second, (first.width + gap, (row.height - second.height) // 2))
            lines.append(row)
        else:
            lines.append(line_sprite(f, head, 170 * k, 900, WHITE, L.gold, shadow=sh, max_w=W * k - 160 * k).im)
        if rest:
            blk = block_sprite(f, " ".join(("*%s*" % t["t"]) if t["a"] else t["t"] for t in rest),
                               96 * k, 56 * k, W * k - 170 * k, 2, 900, WHITE, L.gold, shadow=sh, lh=1.18)
            lines.append(blk)
        gap = -40 * k
        total = sum(im.height for im in lines) + gap * (len(lines) - 1)
        top = clamp(1270 * k - total / 2, 300 * k, 1620 * k - total)  # inside the grid crop (285-1635)
        y = top
        for im in lines:
            cv.alpha_composite(im, (int((W * k - im.width) / 2), int(y)))
            y += im.height + gap
        return cv.convert("RGB")

# =========================================================================== render
def load_words(work, segs):
    """Caption lines (possibly edited by Claude) + word timings -> timed words with key flags."""
    raw = []
    wp = os.path.join(work, "words.json")
    if os.path.exists(wp):
        with open(wp, encoding="utf-8") as fh:
            raw = [tuple(x) for x in json.load(fh)]
    out = []
    for s, e, text in segs:
        toks = words_of(text)
        inside = [w for w in raw if s - 0.03 <= (w[0] + w[1]) / 2 <= e + 0.03]
        if toks and len(inside) == len(toks):
            for tok, w in zip(toks, inside):
                out.append(dict(s=w[0], e=max(w[1], w[0] + 0.06), t=tok["t"], key=tok["a"]))
        else:
            lens = [max(1, len(t["t"])) for t in toks]
            total, t0 = sum(lens) or 1, s
            for tok, ln in zip(toks, lens):
                d = (e - s) * ln / total
                out.append(dict(s=t0, e=t0 + d, t=tok["t"], key=tok["a"]))
                t0 += d
    out.sort(key=lambda w: w["s"])
    return out


def build_edit(a):
    ff = ffmpeg_bin()
    cut = os.path.join(a.work, "cut.mp4")
    srt = a.captions or os.path.join(a.work, "captions.srt")
    if not os.path.exists(cut) or not os.path.exists(srt):
        die("run `prepare` first (cut.mp4 and captions.srt are missing)")
    duration = probe(ff, cut)[0]
    plan = {}
    plan_path = a.plan or os.path.join(a.work, "plan.json")
    if os.path.exists(plan_path):
        try:
            with open(plan_path, encoding="utf-8-sig") as fh:
                plan = json.load(fh)
        except ValueError as ex:
            die(f"plan.json is not valid JSON: {ex}")
    elif a.plan:
        die(f"plan not found: {a.plan}")
    info = {}
    ip = os.path.join(a.work, "info.json")
    if os.path.exists(ip):
        with open(ip, encoding="utf-8") as fh:
            info = json.load(fh)
    words = load_words(a.work, parse_srt(srt))
    if not words:
        die("captions.srt has no captions")
    fonts = mc.Fonts(a.font)
    theme = mc.Theme({"style": a.style, **({"accent": a.accent} if a.accent else {})})
    look = Look(theme)
    return ff, cut, Edit(a, plan, fonts, look, words, duration, info.get("cuts", [])), plan


def read_frame_at(ff, cut, t):
    p = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", cut, "-frames:v", "1",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-"], stdout=subprocess.PIPE)
    if len(p.stdout) < W * H * 3:
        return Image.new("RGB", (W, H), (0, 0, 0))
    return Image.frombytes("RGB", (W, H), p.stdout[:W * H * 3])


def make_cover(ff, cut, ed, plan, path):
    """Sharp 2160x3840 cover from a calm real frame (no B-frames in cut.mp4; 2x lanczos + light unsharp)."""
    spec = plan.get("cover") if isinstance(plan.get("cover"), dict) else {}
    hook = plan.get("hook")
    hook_text = hook.get("text") if isinstance(hook, dict) else hook
    text = spec.get("text") or hook_text or ed.a.hook or ""
    t = num(spec.get("at"), None)
    t = ed.cover_spot() if t is None else clamp(t, 0, ed.dur - 0.05)
    p = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", cut, "-frames:v", "1",
                        "-vf", "format=rgb48le,scale=2160:3840:flags=lanczos+accurate_rnd+full_chroma_int,"
                               "unsharp=5:5:0.55:5:5:0,format=rgb24",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    size = 2 * W * 2 * H * 3
    if len(p.stdout) < size:
        warn("cover: could not read a frame")
        return None
    frame = Image.frombytes("RGB", (2 * W, 2 * H), p.stdout[:size])
    ed.cover_image(frame, text).save(path)
    return path


def cmd_frames(a, ff, cut, ed, plan):
    out_dir = os.path.join(a.work, "snaps")
    os.makedirs(out_dir, exist_ok=True)
    cover = make_cover(ff, cut, ed, plan, os.path.join(out_dir, "cover.png"))
    times = [float(x) for x in a.frames.split(",") if x.strip()]
    paths, thumbs = [], []
    for t in times:
        img = ed.compose(read_frame_at(ff, cut, min(t, ed.dur - 0.05)), t)
        pth = os.path.join(out_dir, f"frame-{t:06.2f}.png")
        img.save(pth)
        paths.append(pth)
        thumbs.append(img.resize((270, 480)))
    sheet = Image.new("RGB", (len(thumbs) * 276, 486), (40, 40, 40))
    for i, im in enumerate(thumbs):
        sheet.paste(im, (3 + i * 276, 3))
    sp = os.path.join(out_dir, "frames-sheet.png")
    sheet.save(sp)
    print(json.dumps(dict(frames=paths, sheet=sp, cover=cover, warnings=WARN), ensure_ascii=False, indent=2))


def cmd_render(a):
    ff, cut, ed, plan = build_edit(a)
    if a.frames:
        return cmd_frames(a, ff, cut, ed, plan)
    total = ed.total
    # voice: clean low rumble, even out, -14 LUFS (Instagram level), padded to the end card
    voice = os.path.join(a.work, "voice.wav")
    code, _, err = run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", cut, "-vn", "-af",
                        "highpass=f=70,acompressor=threshold=-18dB:ratio=2.5:attack=5:release=120,"
                        f"loudnorm=I=-14:TP=-1.5:LRA=7,apad=whole_dur={total:.3f},atrim=0:{total:.3f}",
                        "-ar", "48000", "-ac", "2", voice])
    if code != 0:
        die("audio step failed: " + err[-400:])
    use_sfx = plan.get("sfx", True) is not False and not a.no_sfx
    events = []
    if use_sfx:
        cand = list(ed.sfx)
        if ed.end:
            cand += [(ed.dur, "whoosh-short"), (ed.dur + 1.3, "click"), (ed.dur + 1.4, "chime")]
        for t, name in sorted(cand):
            if 0 <= t < total and not any(n == name and abs(t - x) < 0.08 for x, n in events):
                events.append((t, name))
        raw = os.path.join(a.work, "sfx.f32")
        with open(raw, "wb") as fh:
            fh.write(sfx.mix_track(events, total, a.sfx_volume))
    out = os.path.abspath(a.out or os.path.join(a.work, "final.mp4"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    cover_path = os.path.splitext(out)[0] + (" - קאבר.png" if ed.rtl else " - cover.png")
    enc_cmd = [ff, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", voice]
    if use_sfx:
        enc_cmd += ["-f", "f32le", "-ar", "48000", "-ac", "2", "-i", os.path.join(a.work, "sfx.f32"),
                    "-filter_complex", "[1:a][2:a]amerge=inputs=2,pan=stereo|c0=c0+c2|c1=c1+c3,"
                                       "alimiter=limit=0.95[a]", "-map", "0:v", "-map", "[a]"]
    else:
        enc_cmd += ["-map", "0:v", "-map", "1:a"]
    enc_cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", "-movflags", "+faststart", out]
    dec = subprocess.Popen([ff, "-hide_banner", "-loglevel", "error", "-i", cut, "-f", "rawvideo",
                            "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-"], stdout=subprocess.PIPE)
    enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE)
    size = W * H * 3
    n_total = int(math.ceil(total * FPS))
    last = Image.new("RGB", (W, H), (0, 0, 0))
    video_open = True
    try:
        for n in range(n_total):
            t = n / FPS
            if video_open:
                buf = dec.stdout.read(size)
                if len(buf) < size:
                    video_open = False
                else:
                    last = Image.frombytes("RGB", (W, H), buf)
            img = ed.compose(last, t)
            enc.stdin.write(img.tobytes())
    finally:
        enc.stdin.close()
        enc.wait()
        dec.stdout.close()
        dec.wait()
    for tmp in ("sfx.f32",):
        pth = os.path.join(a.work, tmp)
        if os.path.exists(pth):
            os.remove(pth)
    if enc.returncode != 0 or not os.path.exists(out):
        die("rendering failed")
    make_cover(ff, cut, ed, plan, cover_path)
    print(json.dumps(dict(final=out, cover=cover_path, seconds=round(total, 2),
                          camera_moves=len(ed.points), caption_pages=len(ed.pages), cards=len(ed.cards),
                          punch_boxes=len(ed.punches), chips=sum(len(g["items"]) for g in ed.chips),
                          sound_effects=len(events), end_card=bool(ed.end), warnings=WARN),
                     ensure_ascii=False, indent=2))


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Pro auto-edit for a filmed video: cuts, zooms, word captions, "
                                             "animated graphics, sound effects")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("video")
    p.add_argument("--work", required=True)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--lang", default="he")
    p.add_argument("--no-cut", action="store_true", help="keep the pauses (no jump cuts)")
    p.add_argument("--noise", type=float, default=-35.0, help="silence threshold in dB (noisy room: -30)")
    p.add_argument("--min-silence", type=float, default=0.45, help="cut pauses longer than this (seconds)")
    r = sub.add_parser("render")
    r.add_argument("--work", required=True)
    r.add_argument("--plan", help="the edit plan (default WORK/plan.json if it exists)")
    r.add_argument("--captions", help="edited .srt (default WORK/captions.srt)")
    r.add_argument("--hook", help="hook title on the first seconds (plan.json 'hook' wins)")
    r.add_argument("--hook-seconds", type=float)
    r.add_argument("--name", help="name on the end card (plan.json 'end_card' wins)")
    r.add_argument("--handle")
    r.add_argument("--style", default="dark", choices=["dark", "light", "bold"])
    r.add_argument("--accent")
    r.add_argument("--captions-style", default="word", choices=["word", "box", "outline"])
    r.add_argument("--no-zoom", action="store_true")
    r.add_argument("--no-sfx", action="store_true")
    r.add_argument("--sfx-volume", type=float, default=1.0)
    r.add_argument("--frames", help="only save stills at these seconds (e.g. 1.5,9,22) to WORK/snaps")
    r.add_argument("--font", default=mc.DEFAULT_FONT)
    r.add_argument("--out")
    a = ap.parse_args()
    cmd_prepare(a) if a.cmd == "prepare" else cmd_render(a)


if __name__ == "__main__":
    main()
