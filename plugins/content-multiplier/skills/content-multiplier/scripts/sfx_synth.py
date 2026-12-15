"""Sound effects for the video edit, synthesised in code (no sound files, no licences, no downloads).

pop, click, whoosh, whoosh_short, impact, chime, riser, sparkle - 48kHz float samples.
mix_track() places them on a timeline and returns raw stereo float32 bytes (ffmpeg: -f f32le -ar 48000 -ac 2).
Pure Python (no numpy) so it runs anywhere the skill runs.
"""
import array
import math
import random

SR = 48000
_CACHE = {}


def _n(sec):
    return int(sec * SR)


def _svf_bandpass(xs, fc_of, q=0.7):
    """Chamberlin state-variable band-pass; fc_of(i) gives the centre frequency per sample."""
    low = band = 0.0
    out = []
    for i, x in enumerate(xs):
        f = 2 * math.sin(math.pi * min(fc_of(i), SR / 7) / SR)
        low += f * band
        high = x - low - q * band
        band += f * high
        out.append(band)
    return out


def _norm(xs, peak=1.0):
    m = max(1e-9, max(abs(v) for v in xs))
    return [v * peak / m for v in xs]


def pop():
    n, out, ph = _n(0.11), [], 0.0
    for i in range(n):
        t = i / SR
        f = 260 + 700 * math.exp(-t / 0.018)
        ph += 2 * math.pi * f / SR
        a = (1 - math.exp(-t / 0.0015)) * math.exp(-t / 0.032)
        out.append(math.sin(ph) * a)
    return _norm(out)


def click(soft=True):
    rnd = random.Random(7)
    n, out, prev, ph = _n(0.05), [], 0.0, 0.0
    tone = 1900 if soft else 2600
    for i in range(n):
        t = i / SR
        x = rnd.uniform(-1, 1)
        hp = x - prev
        prev = x
        ph += 2 * math.pi * tone / SR
        out.append(hp * 0.5 * math.exp(-t / 0.003) + math.sin(ph) * 0.6 * math.exp(-t / (0.012 if soft else 0.008)))
    return _norm(out)


def whoosh(dur=0.5):
    rnd = random.Random(11)
    n = _n(dur)
    noise = [rnd.uniform(-1, 1) for _ in range(n)]

    def fc(i):
        p = i / n
        return 250 + 2600 * math.sin(math.pi * min(1.0, p * 1.15)) ** 1.5

    bp = _svf_bandpass(noise, fc, q=0.55)
    out = []
    for i, v in enumerate(bp):
        p = i / n
        env = math.sin(math.pi * p ** 0.8) ** 2
        out.append(v * env)
    return _norm(out)


def whoosh_short():
    return whoosh(0.26)


def impact():
    rnd = random.Random(3)
    n, out, ph, lp = _n(0.8), [], 0.0, 0.0
    for i in range(n):
        t = i / SR
        f = 38 + 40 * math.exp(-t / 0.06)
        ph += 2 * math.pi * f / SR
        body = math.sin(ph) * math.exp(-t / 0.28)
        lp += 0.03 * (rnd.uniform(-1, 1) - lp)
        thump = lp * 6 * math.exp(-t / 0.045)
        out.append((body + thump) * (1 - math.exp(-t / 0.001)))
    return _norm(out)


def chime():
    n, out = _n(1.0), []
    # soft and low (no sharp highs): a warm bell, gentle attack, long soft tail
    parts = [(659.3, 1.0, 0.6), (987.8, 0.45, 0.45), (1318.5, 0.18, 0.3)]
    for i in range(n):
        t = i / SR
        v = sum(a * math.sin(2 * math.pi * f * t) * math.exp(-t / d) for f, a, d in parts)
        out.append(v * (1 - math.exp(-t / 0.012)))
    return _norm(out)


def riser(dur=1.6):
    rnd = random.Random(5)
    n = _n(dur)
    noise = [rnd.uniform(-1, 1) for _ in range(n)]
    bp = _svf_bandpass(noise, lambda i: 400 + 3200 * (i / n) ** 2, q=0.5)
    out, ph = [], 0.0
    for i, v in enumerate(bp):
        p = i / n
        ph += 2 * math.pi * (220 + 700 * p * p) / SR
        fade = min(1.0, (n - i) / _n(0.03))
        out.append((v * 0.8 + math.sin(ph) * 0.25) * p * p * fade)
    return _norm(out)


def sparkle():
    rnd = random.Random(9)
    n = _n(0.5)
    out = [0.0] * n
    for k in range(7):
        start = _n(rnd.uniform(0, 0.32))
        f = rnd.uniform(1100, 2300)  # soft "magic", no piercing highs
        for i in range(_n(0.2)):
            j = start + i
            if j >= n:
                break
            t = i / SR
            out[j] += math.sin(2 * math.pi * f * t) * (1 - math.exp(-t / 0.01)) * math.exp(-t / 0.06) * (0.9 - k * 0.08)
    return _norm(out)


SOUNDS = {
    "pop": pop, "click": lambda: click(False), "click-soft": click, "whoosh": whoosh,
    "whoosh-short": whoosh_short, "impact": impact, "chime": chime, "riser": riser, "sparkle": sparkle,
}
# loudness of each sound against a voice normalised to -14 LUFS (peak, 0-1)
LEVEL = {"pop": 0.30, "click": 0.30, "click-soft": 0.24, "whoosh": 0.22, "whoosh-short": 0.18,
         "impact": 0.42, "chime": 0.13, "riser": 0.14, "sparkle": 0.10}


def sound(name):
    if name not in _CACHE:
        _CACHE[name] = SOUNDS[name]()
    return _CACHE[name]


def mix_track(events, total_seconds, volume=1.0):
    """events: [(seconds, name)] or [(seconds, name, level)]. Returns raw f32le stereo bytes."""
    n = _n(total_seconds)
    buf = array.array("f", bytes(8 * n))  # stereo interleaved, zeros
    for ev in events:
        t, name = ev[0], ev[1]
        if name not in SOUNDS or t >= total_seconds:
            continue
        lvl = (ev[2] if len(ev) > 2 else LEVEL[name]) * volume
        smp = sound(name)
        start = max(0, _n(t))
        # a little stereo width: whooshes sweep left to right
        sweep = name.startswith("whoosh")
        m = len(smp)
        for i in range(min(m, n - start)):
            v = smp[i] * lvl
            if sweep:
                p = i / m
                lg, rg = 1.15 - 0.5 * p, 0.65 + 0.5 * p
            else:
                lg = rg = 1.0
            k = 2 * (start + i)
            buf[k] += v * lg
            buf[k + 1] += v * rg
    return buf.tobytes()
