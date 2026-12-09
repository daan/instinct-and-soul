"""
repertoire.py — a starting vocabulary of sensations for the wrist.

Named by their SHAPE, never by a meaning ("swell", not "calm"): what any of
them comes to mean is the creature's to find out. Three kinds:

  LIB   the chip's ROM library (DRV2605L lib 6, LRA) — crisp, fixed
  ENV   real-time envelopes [(ms, level 0..1), ...] — anything at any tempo
  makers  functions that build an ENV from a tempo: beat(bpm), breath(per_min),
          pulse(hz, ms), ...

    from haptic import Haptic, wait
    import repertoire as R
    hap.play(*R.LIB["double tap"][0])
    await hap.env(R.ENV["swell"][0])
    await hap.env(R.beat(62, n=4))

Effect ids are from TI's DRV2605L effect table (SLOS854). Levels under
haptic.FLOOR (~0.12) are barely felt — a first guess, check it on the skin.
"""
from haptic import wait


# ── the chip's library: (steps, what it feels like) ─────────────────────
LIB_ORDER = (
    ("tick", ((24,), "sharp tick, the smallest thing")),
    ("tap", ((1,), "strong click")),
    ("soft tap", ((7,), "soft bump")),
    ("faint tap", ((8,), "soft bump at 60%")),
    ("knock", ((4,), "sharp click")),
    ("double tap", ((10,), "double click")),
    ("triple tap", ((12,), "triple click")),
    ("tap-tap slow", ((1, wait(300), 1), "two clicks, 300 ms apart")),
    ("buzz", ((47,), "short buzz")),
    ("strong buzz", ((14,), "strong buzz")),
    ("alert", ((15,), "750 ms alert")),
    ("pulsing", ((52,), "pulsing, strong")),
    ("hum", ((64,), "transition hum")),
    ("smooth hum", ((119,), "hum without kick or brake, 50%")),
    ("whisper hum", ((123,), "hum without kick or brake, 10%")),
    ("ramp up", ((82,), "long smooth ramp up")),
    ("ramp down", ((70,), "long smooth ramp down")),
)


# ── makers: envelopes from a tempo ───────────────────────────────────────
def beat(bpm, n=1, lub=1.0, dub=0.55):
    """A two-part beat (strong then weaker), n times, at bpm."""
    period = int(60000 / bpm)
    pts, t = [], 0
    for _ in range(n):
        pts += [(t, 0.0), (t + 25, lub), (t + 70, 0.0),
                (t + 170, 0.0), (t + 195, dub), (t + 250, 0.0),
                (t + period, 0.0)]
        t += period
    return pts


def breath(per_min, n=1, low=0.15, high=0.7, rest=0.0):
    """A rise over ~40% of the cycle, a longer fall, n times."""
    period = int(60000 / per_min)
    pts, t = [(0, low)], 0
    for _ in range(n):
        up, down = int(period * 0.4), int(period * 0.6)
        pts += [(t + up, high), (t + up + down, low)]
        t += period
    if rest:
        pts.append((t + 10, rest))
    return pts


def pulse(hz, ms, level=0.8, duty=0.4):
    """On/off at hz for ms — slow throb (1-2 Hz) to flutter (10+ Hz)."""
    period = 1000.0 / hz
    on = max(10, int(period * duty))
    pts, t = [], 0.0
    while t < ms:
        ti = int(t)
        pts += [(ti, level), (ti + on, level), (ti + on + 10, 0.0),
                (int(t + period), 0.0)]
        t += period
    return pts


def wave(ms, level=0.8, floor=0.0):
    """Up and back down, evenly."""
    return [(0, floor), (ms // 2, level), (ms, floor)]


def hold(ms, level=0.5):
    """A steady press."""
    return [(10, level), (ms, level)]


# ── ready-made envelopes: (points, what it feels like) ───────────────────
ENV_ORDER = (
    ("nudge", (hold(80, 0.7), "a short press")),
    ("press", (hold(400, 0.8), "a firm steady press")),
    ("lean", (hold(1200, 0.3), "a light steady press")),
    ("swell", ([(0, 0.0), (1500, 0.8), (1700, 0.0)], "grows, then stops")),
    ("fade", ([(10, 0.8), (1500, 0.0)], "starts strong, dies away")),
    ("wave", (wave(1500), "rises and falls")),
    ("slow wave", (wave(4000, 0.6, 0.1), "a long rise and fall")),
    ("throb", (pulse(1.2, 3000, 0.7, 0.5), "slow on-off, ~1 Hz")),
    ("patter", (pulse(4, 1500, 0.6, 0.3), "quick taps, 4 Hz")),
    ("flutter", (pulse(12, 1000, 0.5, 0.5), "a fast shiver, 12 Hz")),
    ("tremble", ([(10, 0.25), (150, 0.4), (300, 0.2), (450, 0.35),
                      (600, 0.2), (800, 0.3), (1000, 0.0)], "an uneven low quiver")),
    ("beat 60", (beat(60, 3), "two-part beat at 60 bpm, x3")),
    ("beat 90", (beat(90, 4), "two-part beat at 90 bpm, x4")),
    ("breath 6", (breath(6, 1, rest=0.0), "one breath at 6/min (10 s)")),
    ("breath 12", (breath(12, 2, rest=0.0), "two breaths at 12/min (5 s each)")),
)


# (name -> (steps|points, feel)); the *_ORDER tuples keep the audition order
LIB = {n: v for n, v in LIB_ORDER}
ENV = {n: v for n, v in ENV_ORDER}
