#!/usr/bin/env python3
"""CONTENT MULTIPLIER - auto-edit for a video the creator filmed (by Dolev Harush | AXIS).

Runs only where you can run commands on the user's computer (Claude Code). Two steps:

  1) prepare: 9:16 1080x1920, cut the silences, transcribe locally (whisper) -> captions.srt
     python edit_video.py prepare RAW.mp4 --work DIR [--model PATH] [--lang he] [--no-cut]

  2) (Claude reads DIR/captions.srt, fixes misheard words against what it knows,
      may mark 1-2 punch words per line with *stars*; timings stay as they are)

  3) render: animated captions + hook title -> <out>.mp4 + <out>-cover.png
     python edit_video.py render --work DIR [--hook "..."] [--handle @x] [--style dark|light|bold]
                                 [--accent #hex] [--captions outline|box] [--out final.mp4]

Needs: Python + Pillow, ffmpeg with the whisper filter (ffmpeg 8+, e.g. Windows `winget install
Gyan.FFmpeg`), or whisper-cli (Mac: `brew install whisper.cpp`), and a ggml model
(default ~/.cache/whisper-models/ivrit-large-v3-turbo.bin, see references/local-transcription.md).
Nothing is uploaded anywhere.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import unicodedata
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_creatives as mc  # noqa: E402  (same folder: fonts, theme, Hebrew/RTL layout)
from PIL import Image, ImageDraw  # noqa: E402

W, H, FPS = 1080, 1920, 30
DEFAULT_MODEL = os.path.join(os.path.expanduser("~"), ".cache", "whisper-models", "ivrit-large-v3-turbo.bin")


def die(msg):
    sys.exit("ERROR: " + msg)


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


# --------------------------------------------------------------------------- prepare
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


def transcribe(ff, video, work, model, lang):
    srt = os.path.join(work, "captions.srt")
    model = os.path.abspath(model)
    if not os.path.exists(model):
        die(f"whisper model not found: {model} (see references/local-transcription.md)")
    _, out_txt, err_txt = run([ff, "-hide_banner", "-h", "filter=whisper"])
    help_txt = out_txt + err_txt
    if "whisper AVOptions" in help_txt or "Transcribe audio using whisper" in help_txt:
        mdir, mname = os.path.split(model)
        tmp = "cm-captions-tmp.srt"
        opts = f"model={mname}:language={lang}:queue=10:destination={tmp}:format=srt"
        if "max_len" in help_txt:
            opts += ":max_len=22"
        # run from the model folder with relative names: a Windows drive letter (C:) breaks filter options
        code, _, err = run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", os.path.abspath(video),
                            "-vn", "-af", "whisper=" + opts, "-f", "null", "-"], cwd=mdir)
        produced = os.path.join(mdir, tmp)
        if code != 0 or not os.path.exists(produced):
            die("transcription failed: " + err[-400:])
        shutil.move(produced, srt)
        return srt, "ffmpeg-whisper"
    cli = shutil.which("whisper-cli") or shutil.which("whisper-cpp")
    if not cli:
        die("no whisper available: install ffmpeg 8+ with the whisper filter (Windows: winget install "
            "Gyan.FFmpeg) or whisper.cpp (Mac: brew install whisper.cpp)")
    wav = os.path.join(work, "audio16k.wav")
    run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", video, "-vn", "-ar", "16000", "-ac", "1",
         "-c:a", "pcm_s16le", wav])
    base = os.path.join(work, "captions")
    code, _, err = run([cli, "-m", model, "-l", lang, "-ml", "22", "-sow", "-osrt", "-of", base, "-f", wav])
    os.remove(wav)
    if code != 0 or not os.path.exists(base + ".srt"):
        die("transcription failed: " + err[-400:])
    return srt, "whisper-cli"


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
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", cut])
    if code != 0:
        die("cutting failed: " + err[-600:])
    new_dur = probe(ff, cut)[0]
    srt, engine = transcribe(ff, cut, a.work, a.model, a.lang)
    info = dict(source=src, source_seconds=round(duration, 2), edited_seconds=round(new_dur, 2),
                removed_seconds=round(duration - new_dur, 2), kept_parts=len(keep), transcriber=engine,
                captions=os.path.abspath(srt), cut=os.path.abspath(cut))
    with open(os.path.join(a.work, "info.json"), "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=2)
    print(json.dumps(info, ensure_ascii=False, indent=2))
    print("Next: check captions.srt (fix misheard words only, keep the timings), then run `render`.")


# --------------------------------------------------------------------------- captions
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
                text = " ".join(x.strip() for x in lines[i + 1:] if x.strip())
                # whisper wraps RTL lines in invisible bidi marks (U+202B etc.); the font draws them as boxes
                text = " ".join("".join(ch for ch in text if unicodedata.category(ch) != "Cf" and ch != "\ufffd").split())
                if text and e > s:
                    out.append((s, e, text))
                break
    return out


def chunk_captions(segs, max_words=3, max_chars=22):
    """Split segments into short on-screen chunks; time is shared by character count."""
    chunks = []
    for s, e, text in segs:
        paras = mc.parse_rich(text)
        tokens = [t for p in paras for t in p]
        groups, cur = [], []
        for tok in tokens:
            if cur and (len(cur) >= max_words or len(" ".join(x["t"] for x in cur + [tok])) > max_chars):
                groups.append(cur)
                cur = []
            cur.append(tok)
        if cur:
            groups.append(cur)
        texts = [" ".join(("*%s*" % x["t"]) if x["a"] else x["t"] for x in g) for g in groups]
        lens = [max(1, sum(len(x["t"]) for x in g)) for g in groups]
        total = sum(lens) or 1
        t0 = s
        for t, ln in zip(texts, lens):
            d = (e - s) * ln / total
            chunks.append([t0, t0 + d, t])
            t0 += d
    for i in range(len(chunks) - 1):  # no flicker: a caption stays until the next one if the gap is small
        if chunks[i + 1][0] - chunks[i][1] < 0.35:
            chunks[i][1] = chunks[i + 1][0]
    return [c for c in chunks if c[1] - c[0] >= 0.12]


def text_sprite(fonts, text, size, weight, fill, accent, max_w, stroke=0, stroke_fill=(0, 0, 0),
                box=None, box_pad=(34, 20), marker_theme=None, max_lines=2, min_size=46):
    """Render (RTL-aware) text to an RGBA sprite."""
    blk = mc.fit(fonts, text, weight, size, min_size, max_w, size * max_lines * 1.2, lh=1.12,
                 max_lines=max_lines, balance=True)
    if blk is None:
        return None
    f = blk.font
    space = f.getlength(" ")
    lines = []
    width = 0
    for words in blk.lines:
        pieces = mc.split_pieces(words)
        vis, glued = mc.visual_line(pieces, blk.base)
        ws = [f.getlength(s) for s, _ in vis]
        gaps = [0 if g else space for g in glued[:-1]] + [0]
        lw = sum(ws) + sum(gaps)
        width = max(width, lw)
        lines.append((pieces, vis, ws, gaps, lw))
    pad = stroke + 4
    bx, by = (box_pad if box else (0, 0))
    iw = int(width + 2 * (pad + bx))
    ih = int(blk.size * (1 + (len(lines) - 1) * blk.lh) + blk.size * 0.35 + 2 * (pad + by))
    im = Image.new("RGBA", (iw, ih), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if box:
        d.rounded_rectangle((pad, pad, iw - pad, ih - pad), radius=int(blk.size * 0.32), fill=box)
    for li, (pieces, vis, ws, gaps, lw) in enumerate(lines):
        x = (iw - lw) / 2
        base_y = pad + by + blk.size * 0.95 + li * blk.size * blk.lh
        for (s, k), tw, gap in zip(vis, ws, gaps):
            col = fill
            if pieces[k]["a"]:
                col = accent
            d.text((x, base_y), s, font=f, fill=col + (255,), anchor="ls",
                   stroke_width=stroke, stroke_fill=stroke_fill + (255,))
            x += tw + gap
    return im


def scaled(im, k, alpha=1.0):
    if abs(k - 1) > 0.01:
        im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.BILINEAR)
    if alpha < 0.999:
        im = im.copy()
        im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
    return im


def cmd_render(a):
    ff = ffmpeg_bin()
    cut = os.path.join(a.work, "cut.mp4")
    srt = a.captions or os.path.join(a.work, "captions.srt")
    if not os.path.exists(cut) or not os.path.exists(srt):
        die("run `prepare` first (cut.mp4 and captions.srt are missing)")
    duration = probe(ff, cut)[0]
    fonts = mc.Fonts(a.font)
    theme = mc.Theme({"style": a.style, **({"accent": a.accent} if a.accent else {})})
    accent = theme.accent  # punch words in captions + the hook box
    chunks = chunk_captions(parse_srt(srt))
    if not chunks:
        die("captions.srt has no captions")
    cap_y = int(H * 0.64)
    box_col = None
    stroke = 0
    if a.captions_style == "box":
        box_col = (16, 16, 20, 205)
    else:
        stroke = 9
    sprites = []
    for s, e, t in chunks:
        sp = text_sprite(fonts, t, 86, 900, (255, 255, 255), accent, W - 200, stroke=stroke, box=box_col)
        if sp is not None:
            sprites.append((s, e, sp))
    hook = None
    if a.hook:
        hook_fill = theme.bg if theme.style == "bold" else theme.accent  # bold: the brand colour
        hook = text_sprite(fonts, a.hook, 76, 900, mc.on_color(hook_fill), mc.on_color(hook_fill), W - 180,
                           box=hook_fill + (255,), box_pad=(40, 26), max_lines=3, min_size=44)
    hook_end = min(a.hook_seconds, duration)
    handle_sp = None
    if a.handle:
        handle_sp = text_sprite(fonts, mc.clean(a.handle), 34, 700, (255, 255, 255), (255, 255, 255), W,
                                stroke=4)

    def compose(frame, t):
        canvas = frame.convert("RGBA")
        if hook is not None and t < hook_end:
            p = min(1.0, t / 0.18) if t > 0 else 1.0
            fade = 1.0 if t < hook_end - 0.25 else max(0.0, (hook_end - t) / 0.25)
            sp = scaled(hook, 0.9 + 0.1 * mc.ease_back(p), fade)
            canvas.alpha_composite(sp, (int((W - sp.width) / 2), int(H * 0.17 - sp.height / 2)))
        if handle_sp is not None:
            canvas.alpha_composite(handle_sp, (int((W - handle_sp.width) / 2), int(H * 0.07)))
        for s, e, sp in sprites:
            if s <= t < e:
                p = min(1.0, (t - s) / 0.12)
                spr = scaled(sp, 0.82 + 0.18 * mc.ease_back(p), mc.ease_out(p))
                canvas.alpha_composite(spr, (int((W - spr.width) / 2), int(cap_y - spr.height / 2)))
                break
        return canvas.convert("RGB")

    out = os.path.abspath(a.out or os.path.join(a.work, "final.mp4"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    cover_path = os.path.splitext(out)[0] + "-cover.png"
    dec = subprocess.Popen([ff, "-hide_banner", "-loglevel", "error", "-i", cut, "-f", "rawvideo",
                            "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-"],
                           stdout=subprocess.PIPE)
    enc = subprocess.Popen([ff, "-hide_banner", "-loglevel", "error", "-y",
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-i", cut, "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest",
                            "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    n = 0
    size = W * H * 3
    cover_done = False
    try:
        while True:
            buf = dec.stdout.read(size)
            if len(buf) < size:
                break
            t = n / FPS
            img = compose(Image.frombytes("RGB", (W, H), buf), t)
            if not cover_done:
                img.save(cover_path)
                cover_done = True
            enc.stdin.write(img.tobytes())
            n += 1
    finally:
        enc.stdin.close()
        enc.wait()
        dec.wait()
    if enc.returncode != 0 or not os.path.exists(out):
        die("rendering failed")
    print(json.dumps(dict(final=out, cover=cover_path,
                          seconds=round(n / FPS, 2), captions=len(sprites), hook=bool(hook)),
                     ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(description="Auto-edit a filmed video: cut silences, captions, hook title")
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
    r.add_argument("--captions", help="edited .srt (default WORK/captions.srt)")
    r.add_argument("--hook", help="title shown at the start (the hook from the script)")
    r.add_argument("--hook-seconds", type=float, default=3.0)
    r.add_argument("--handle")
    r.add_argument("--style", default="dark", choices=["dark", "light", "bold"])
    r.add_argument("--accent")
    r.add_argument("--captions-style", default="outline", choices=["outline", "box"])
    r.add_argument("--font", default=mc.DEFAULT_FONT)
    r.add_argument("--out")
    a = ap.parse_args()
    cmd_prepare(a) if a.cmd == "prepare" else cmd_render(a)


if __name__ == "__main__":
    main()
