"""
voice.py — the wrist's two elementary gestures, CHIRP and BREATH, rendered
on the haptic (DRV2605L, if one answers on I2C) or else on the speaker.

The speaker is for tuning by ear and for days without the motor. What
carries over to the skin is the SHAPE (tempo, rise/fall, length), not the
pitch or timbre — those are sound-only knobs.

    v = Voice()                     # finds the haptic or falls back to sound
    await v.chirp()
    await v.breath(period_s=10)     # one breath: rise ~40%, fall ~60%
    v.stop()

Every knob is in SOUND / SKIN below; the tuning script passes overrides.
"""
import time
import asyncio

# ── sound knobs (speaker) ─────────────────────────────────────────────────
SOUND = {
    "vol_max": 22,           # speaker volume at level 1.0 (0..255)
    "chirp_f0": 2400,        # Hz at the start of the chirp
    "chirp_f1": 3600,        # Hz at the end (lower than f0 = falling)
    "chirp_ms": 70,
    "chirp_n": 2,            # chirps per call
    "chirp_gap_ms": 60,
    "chirp_level": 0.6,
    # breath styles:  air   airy noise, brighter breathing in, darker out
    #                 hiss  bright noise throughout, like through the nose
    #                 wind  noise whose brightness follows the breath's swell
    #                 hum   a steady tone that swells and fades
    #                 sigh  a tone whose pitch rises in and falls out
    #   poetic:       chimes  soft bell notes rising on the in-breath,
    #                         falling (and softer) on the out-breath
    #                 bells   one high bell as the in-breath starts, one low
    #                         bell as the out-breath starts
    #                 drone   a pure tone swelling in; a fifth lower fading out
    "breath_kind": "chimes",
    "bell_in": (67, 69, 72, 74),   # MIDI notes, pentatonic (G A C D)
    "bell_out": (76, 72, 69, 67),  # E C A G
    "bell_out_level": 0.6,         # out-breath notes relative to in-breath
    "bell_decay_s": 0.6,           # how long a bell rings
    "bell_bright": 0.25,           # overtone amount: 0 = pure sine, 1 = glassy
    "bells_hi": 79, "bells_lo": 67,
    "drone_in": 72, "drone_out": 65,
    "breath_vol_max": 30,    # speaker volume at the top of a breath (0..255)
    "breath_in_bright": 0.7, # noise brightness inhaling (0..1)
    "breath_out_bright": 0.3,
    "breath_tone_hz": 330,   # hum / sigh pitch (small speakers lose < ~250 Hz)
    "breath_glide": 0.4,     # sigh: pitch range, fraction of breath_tone_hz
    "breath_low": 0.0,       # level at the bottom of a breath
    "breath_high": 1.0,      # level at the top
    "breath_in_frac": 0.4,   # share of the period spent rising
}

# ── synth knobs (M5 Unit-Synth, General MIDI; programs are 0-based GM) ────
#   GM ideas: 8 celesta, 9 glockenspiel, 10 music box, 11 vibraphone,
#   12 marimba, 14 tubular bells, 108 kalimba, 112 tinkle bell,
#   88 new-age pad, 89 warm pad, 91 choir pad, 92 bowed pad, 52 choir aahs
SYNTH = {
    "master": 50,                  # GM master volume 0..127
    "chirp_prog": 9,               # glockenspiel
    "chirp_notes": (84, 91),       # a short upward figure
    "chirp_gap_ms": 90,
    "chirp_vel": 70,
    "breath_style": "pad",         # motif | pad | bells
    "motif_prog": 11,              # vibraphone
    "motif_in": (67, 69, 72, 74),  # rising with the in-breath (G A C D)
    "motif_out": (76, 72, 69, 67), # falling with the out-breath (E C A G)
    "motif_vel": 70,
    "motif_out_vel": 45,           # the out-breath is softer
    "pad_prog": 89,                # warm pad, swells in and fades out
    "pad_in": (60, 67, 74),        # C G D
    "pad_out": (57, 64, 71),       # A E B, settling lower
    "pad_peak": 110,               # expression (CC11) at the top of a breath
    "bells_prog": 14,              # tubular bells
    "bells_hi": 72, "bells_lo": 65,
    "bells_vel": 75,
}
_CH_CHIRP, _CH_MOTIF, _CH_PAD, _CH_BELLS = 1, 2, 3, 4

GM_NAMES = {8: "celesta", 9: "glockenspiel", 10: "music box", 11: "vibraphone",
            12: "marimba", 13: "xylophone", 14: "tubular bells", 52: "choir aahs",
            88: "new-age pad", 89: "warm pad", 90: "polysynth pad",
            91: "choir pad", 92: "bowed pad", 108: "kalimba", 112: "tinkle bell"}
_NOTE = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def note_name(n):
    return "{}{}".format(_NOTE[n % 12], n // 12 - 1)


def prog_name(p):
    return GM_NAMES.get(p, "GM {}".format(p))

# ── skin knobs (haptic) ───────────────────────────────────────────────────
SKIN = {
    "chirp": (24, 0x86, 24),     # tick, 60 ms wait, tick (ROM lib 6)
    "breath_low": 0.12,          # an LRA is barely felt below ~0.12
    "breath_high": 0.7,
    "breath_in_frac": 0.4,
}

STEP_MS = 20


def make_synth():
    """The Unit-Synth on the board's Grove port (TX: CoreS3 G2, StickS3 G9),
    5 V switched on. The synth only listens, so its presence cannot be
    detected — ask for it."""
    import M5
    try:
        M5.Power.setExtOutput(True)
    except Exception:
        pass
    from synth import Sam2695Synth
    cores3 = False
    try:
        cores3 = M5.getBoard() == M5.BOARD.M5StackCoreS3
    except Exception:
        cores3 = M5.Display.width() > 200
    tx, rx = (2, 1) if cores3 else (9, 10)
    print("voice: synth on TX=G{}".format(tx))
    return Sam2695Synth(tx=tx, rx=rx)


def find_haptic():
    """A calibrated Haptic on G1/G2 (either way round), or None."""
    try:
        from machine import I2C, Pin
        from haptic import Haptic
        for sda, scl in ((1, 2), (2, 1)):
            bus = I2C(0, sda=Pin(sda), scl=Pin(scl), freq=400000)
            if 0x5A in bus.scan():
                h = Haptic(bus)
                if h.begin():
                    return h
    except Exception as e:
        print("voice: no haptic:", e)
    return None


NOISE_N = 4000             # samples per noise buffer (0.25 s at 16 kHz)
NOISE_RATE = 16000


def _noise(bright, n=NOISE_N, seed=1):
    """Low-passed white noise, 8-bit unsigned, normalised to full scale:
    bright 1 = hiss, 0 = rumble."""
    import random
    random.seed(seed)
    a = 0.03 + 0.97 * max(0.0, min(1.0, bright)) ** 2
    y, ys = 0.0, [0.0] * n
    for i in range(n):
        y += a * ((random.getrandbits(8) - 128) - y)
        ys[i] = y
    peak = max(1.0, max(abs(v) for v in ys))
    k = 120.0 / peak
    return bytearray(int(128 + v * k) for v in ys)


RATE = 11025
_SINE = None


def _sine():
    global _SINE
    if _SINE is None:
        import math
        _SINE = [math.sin(2 * math.pi * i / 256) for i in range(256)]
    return _SINE


def _hz(note):
    return 440.0 * 2 ** ((note - 69) / 12)


def _bell(note, decay_s=0.6, bright=0.25):
    """A soft struck note: sine + a little 2nd/3rd partial, quick attack,
    exponential ring. 8-bit unsigned at RATE. Integer phase, envelope
    updated every 32 samples — fast enough to render on the device."""
    import math
    tab = [int(v * 1000) for v in _sine()]
    f = _hz(note)
    n = int(RATE * decay_s * 2.2) & ~31
    att = int(RATE * 0.006)
    k = math.exp(-32.0 / (RATE * decay_s / 2.3))     # per 32-sample block
    d1 = int(65536 * 256 * f / RATE)                 # 16.16 fixed-point phase
    d2, d3 = 2 * d1, 3 * d1
    p1 = p2 = p3 = 0
    e1, e2 = 1.0, bright
    out = bytearray(n)
    i = 0
    while i < n:
        g1 = int(e1 * 90 * 1024 / 1000)              # gains for this block
        g2 = int(e2 * 0.6 * 90 * 1024 / 1000)
        g3 = int(e2 * 0.25 * 90 * 1024 / 1000)
        for j in range(i, i + 32):
            v = (tab[(p1 >> 16) & 255] * g1 + tab[(p2 >> 16) & 255] * g2
                 + tab[(p3 >> 16) & 255] * g3) >> 10
            if j < att:
                v = v * j // att
            out[j] = 128 + v
            p1 += d1
            p2 += d2
            p3 += d3
        e1 *= k
        e2 *= k * k
        i += 32
    return out


def _tone_loop(note):
    """A pure sine, a whole number of periods long, to loop seamlessly."""
    tab = _sine()
    per = max(4, round(RATE / _hz(note)))            # samples per period
    n = per * max(1, 2000 // per)
    return bytearray(128 + int(tab[(i * 256 // per) & 255] * 100) for i in range(n))


class Voice:
    def __init__(self, hap="auto", synth=False, sound=None, skin=None):
        self.hap = find_haptic() if hap == "auto" else hap
        self.sound = dict(SOUND)
        self.skin = dict(SKIN)
        self.syn = dict(SYNTH)
        self.spk = None
        self.synth = None
        self._noise = {}
        if self.hap is None and synth:
            self.synth = make_synth() if synth is True else synth
        self.tune(sound, skin)
        if self.hap is None and self.synth is None:
            import M5
            self.spk = M5.Speaker
            try:
                self.spk.begin()
            except Exception:
                pass
        self.kind = ("haptic" if self.hap else "synth" if self.synth
                     else "speaker")
        self.verbose = False       # print every note as it plays
        self.halt = False

    def tune(self, sound=None, skin=None):
        """Override knobs; synth keys (SYNTH) and speaker keys (SOUND) may be
        mixed in `sound`."""
        if sound:
            for k, v in sound.items():
                (self.syn if k in SYNTH else self.sound)[k] = v
            self._noise = {}
        if self.synth:
            y, sy = self.syn, self.synth
            sy.master_volume(y["master"])
            for ch, prog in ((_CH_CHIRP, y["chirp_prog"]), (_CH_MOTIF, y["motif_prog"]),
                             (_CH_PAD, y["pad_prog"]), (_CH_BELLS, y["bells_prog"])):
                sy.program(ch, prog)
                sy.control_change(ch, 121, 0)      # reset controllers
                sy.control_change(ch, 7, 110)
                sy.control_change(ch, 11, 127)
                sy.control_change(ch, 91, 60)      # some reverb
        if skin:
            self.skin.update(skin)

    # ── shared ──────────────────────────────────────────────────────────
    def stop(self):
        """Silence now, and end a chirp/breath in progress."""
        self.halt = True
        if self.synth:
            for ch in (_CH_CHIRP, _CH_MOTIF, _CH_PAD, _CH_BELLS):
                self.synth.control_change(ch, 123, 0)
            self.synth.control_change(_CH_PAD, 11, 0)
        elif self.hap:
            self.hap.stop()
        else:
            try:
                self.spk.stop()
            except Exception:
                pass

    def _vol(self, level):
        self.spk.setVolume(int(max(0.0, min(1.0, level)) * self.sound["vol_max"]))

    @staticmethod
    def _shape(period_ms, in_frac, low, high):
        """(t_ms, level, rising) for one breath, every STEP_MS."""
        up = int(period_ms * in_frac)
        t = 0
        while t < period_ms:
            if t < up:
                x = t / up
                # ease in-out: breath starts and turns softly
                lvl = low + (high - low) * (0.5 - 0.5 * _cos(x))
                yield t, lvl, True
            else:
                x = (t - up) / max(1, period_ms - up)
                lvl = high - (high - low) * (0.5 - 0.5 * _cos(x))
                yield t, lvl, False
            t += STEP_MS

    # ── CHIRP ───────────────────────────────────────────────────────────
    async def chirp(self):
        self.halt = False
        if self.hap:
            self.hap.play(*self.skin["chirp"])
            await asyncio.sleep_ms(200)
            return
        if self.synth:
            y = self.syn
            for i, n in enumerate(y["chirp_notes"]):
                if self.halt:
                    break
                self.synth.note(_CH_CHIRP, n, 400, y["chirp_vel"])
                if self.verbose:
                    print("  chirp {:<13} {:<4} vel {}".format(
                        prog_name(y["chirp_prog"]), note_name(n), y["chirp_vel"]))
                if i < len(y["chirp_notes"]) - 1:
                    await asyncio.sleep_ms(y["chirp_gap_ms"])
            return
        s = self.sound
        for k in range(s["chirp_n"]):
            if self.halt:
                break
            self._vol(s["chirp_level"])
            steps = max(1, s["chirp_ms"] // 10)
            for i in range(steps):
                f = s["chirp_f0"] + (s["chirp_f1"] - s["chirp_f0"]) * i // steps
                self.spk.tone(int(f), 20)
                await asyncio.sleep_ms(10)
            self.spk.stop()
            if k < s["chirp_n"] - 1:
                await asyncio.sleep_ms(s["chirp_gap_ms"])

    # ── BREATH ──────────────────────────────────────────────────────────
    async def breath(self, period_s=10.0):
        period_ms = int(period_s * 1000)
        self.halt = False
        if self.hap:
            k = self.skin
            for _, lvl, _r in self._shape(period_ms, k["breath_in_frac"],
                                          k["breath_low"], k["breath_high"]):
                if self.halt:
                    break
                self.hap.level(lvl)
                await asyncio.sleep_ms(STEP_MS)
            self.hap.stop()
            return
        if self.synth:
            await self._synth_breath(period_ms)
            return
        s = self.sound
        kind = s["breath_kind"]
        if kind in ("chimes", "bells", "drone"):
            try:
                await self._poetic(kind, period_ms)
            finally:
                self.spk.stop()
            return
        top = max(0.01, s["breath_high"])
        self._cur = None
        if kind in ("air", "hiss", "wind"):     # make buffers now, not mid-breath
            for b in ((s["breath_in_bright"], s["breath_out_bright"]) if kind == "air"
                      else (0.9,) if kind == "hiss" else [i / 5 for i in range(6)]):
                b = round(b * 5) / 5
                if b not in self._noise:
                    self._noise[b] = _noise(b)
        try:
            for _, lvl, rising in self._shape(period_ms, s["breath_in_frac"],
                                              s["breath_low"], s["breath_high"]):
                if self.halt:
                    break
                self.spk.setVolume(int(max(0.0, min(1.0, lvl))
                                       * s["breath_vol_max"]))
                rel = lvl / top                 # 0..1 through the breath
                if kind in ("air", "hiss", "wind"):
                    if kind == "air":
                        b = s["breath_in_bright"] if rising else s["breath_out_bright"]
                    elif kind == "hiss":
                        b = 0.9
                    else:
                        b = 0.1 + 0.8 * rel
                    self._play_noise(round(b * 5) / 5)
                else:
                    f = s["breath_tone_hz"]
                    if kind == "sigh":
                        f = f * (1.0 - s["breath_glide"] / 2 + s["breath_glide"] * rel)
                    self._play_tone(int(f))
                await asyncio.sleep_ms(STEP_MS)
        finally:
            self.spk.stop()

    async def _until(self, t0, at):
        while not self.halt:
            wait = at - time.ticks_diff(time.ticks_ms(), t0)
            if wait <= 0:
                return True
            await asyncio.sleep_ms(min(wait, 50))
        return False

    # ── FOLLOW: the pad driven live, one step at a time ─────────────────
    def follow(self, level, rising):
        """Hold the breath pad and set it NOW: level 0..1 (loudness),
        rising True while breathing in (in-chord), False out (out-chord).
        Call it often (every ~20-40 ms); follow_off() ends it."""
        if self.hap:
            k = self.skin
            self.hap.level(k["breath_low"] + (k["breath_high"] - k["breath_low"]) * level)
            return
        if not self.synth:
            return
        y, sy, ch = self.syn, self.synth, _CH_PAD
        chord = y["pad_in"] if rising else y["pad_out"]
        cur = getattr(self, "_fchord", None)
        if cur is not chord:
            for n in chord:
                sy.note_on(ch, n, 75)
            if cur:
                for n in cur:
                    sy.note_off(ch, n)
            self._fchord = chord
        v = int(y["pad_peak"] * max(0.0, min(1.0, level)))
        if v != getattr(self, "_fv", -1):
            sy.control_change(ch, 11, v)
            self._fv = v

    def follow_off(self):
        if self.hap:
            self.hap.stop()
        if self.synth and getattr(self, "_fchord", None):
            self.synth.control_change(_CH_PAD, 11, 0)
            for n in self._fchord:
                self.synth.note_off(_CH_PAD, n)
        self._fchord, self._fv = None, -1

    def _say(self, t0, phase, prog, what):
        if self.verbose:
            print("  {:5.1f}s  {:<4} {:<13} {}".format(
                time.ticks_diff(time.ticks_ms(), t0) / 1000, phase,
                prog_name(prog), what))

    async def _synth_breath(self, period_ms):
        y, sy = self.syn, self.synth
        up = int(period_ms * self.sound["breath_in_frac"])
        down = period_ms - up
        style = y["breath_style"]
        t0 = time.ticks_ms()
        if style == "pad":
            ch, peak = _CH_PAD, y["pad_peak"]
            sy.control_change(ch, 11, 0)
            for n in y["pad_in"]:
                sy.note_on(ch, n, 80)
            self._say(t0, "in", y["pad_prog"], "chord {} swelling to {}/127 over {:.1f}s".format(
                " ".join(note_name(n) for n in y["pad_in"]), peak, up / 1000))
            t, turned = 0, False
            while t < period_ms and not self.halt:
                if t < up:
                    lvl = 0.5 - 0.5 * _cos(t / up)
                else:
                    if not turned:              # turn at the top: settle lower
                        turned = True
                        for n in y["pad_out"]:
                            sy.note_on(ch, n, 70)
                        for n in y["pad_in"]:
                            sy.note_off(ch, n)
                        self._say(t0, "out", y["pad_prog"], "chord {} fading over {:.1f}s".format(
                            " ".join(note_name(n) for n in y["pad_out"]), down / 1000))
                    lvl = 0.5 + 0.5 * _cos((t - up) / max(1, down))
                sy.control_change(ch, 11, int(peak * lvl))
                await asyncio.sleep_ms(40)
                t = time.ticks_diff(time.ticks_ms(), t0)
            for n in y["pad_in"] + y["pad_out"]:
                sy.note_off(ch, n)
            return
        if style == "bells":
            prog = y["bells_prog"]
            events = [(0, _CH_BELLS, y["bells_hi"], y["bells_vel"]),
                      (up, _CH_BELLS, y["bells_lo"], int(y["bells_vel"] * 0.7))]
        else:
            prog = y["motif_prog"]
            ins, outs = y["motif_in"], y["motif_out"]
            events = [(up * i // len(ins), _CH_MOTIF, n,
                       int(y["motif_vel"] * (0.7 + 0.3 * i / max(1, len(ins) - 1))))
                      for i, n in enumerate(ins)]
            events += [(up + down * i // len(outs), _CH_MOTIF, n,
                        int(y["motif_out_vel"] * (1.0 - 0.5 * i / len(outs))))
                       for i, n in enumerate(outs)]
        for at, ch, n, vel in events:
            if not await self._until(t0, at):
                return
            sy.note(ch, n, 1500, vel)
            self._say(t0, "in" if at < up else "out", prog,
                      "{:<4} vel {}".format(note_name(n), vel))
        await self._until(t0, period_ms)

    def _bellbuf(self, note):
        s = self.sound
        key = ("bell", note, s["bell_decay_s"], s["bell_bright"])
        if key not in self._noise:
            self._noise[key] = _bell(note, s["bell_decay_s"], s["bell_bright"])
        return self._noise[key]

    def _ring(self, note, level, ch):
        self.spk.setChannelVolume(ch, int(255 * max(0.0, min(1.0, level))))
        self.spk.playRaw(self._bellbuf(note), RATE, False, 1, ch, False)

    async def _poetic(self, kind, period_ms):
        s = self.sound
        up = int(period_ms * s["breath_in_frac"])
        down = period_ms - up
        self.spk.setVolume(s["breath_vol_max"])
        if kind == "drone":
            for which, note, ms, rising in (("in", s["drone_in"], up, True),
                                            ("out", s["drone_out"], down, False)):
                key = ("drone", note)
                if key not in self._noise:
                    self._noise[key] = _tone_loop(note)
                self.spk.setChannelVolume(0, 0)
                self.spk.playRaw(self._noise[key], RATE, False, 1000, 0, True)
                t = 0
                while t < ms and not self.halt:
                    x = t / ms
                    lvl = (0.5 - 0.5 * _cos(x)) if rising else (0.5 + 0.5 * _cos(x))
                    self.spk.setChannelVolume(0, int(255 * lvl))
                    await asyncio.sleep_ms(STEP_MS)
                    t += STEP_MS
            return
        if kind == "bells":
            events = [(0, s["bells_hi"], 1.0), (up, s["bells_lo"], s["bell_out_level"])]
        else:
            ins, outs = s["bell_in"], s["bell_out"]
            events = [(up * i // len(ins), n, 0.6 + 0.4 * i / max(1, len(ins) - 1))
                      for i, n in enumerate(ins)]
            events += [(up + down * i // len(outs), n,
                        s["bell_out_level"] * (1.0 - 0.6 * i / max(1, len(outs))))
                       for i, n in enumerate(outs)]
        for _, n, _l in events:                      # render before the first note
            self._bellbuf(n)
        t0 = time.ticks_ms()
        for i, (at, n, lvl) in enumerate(events):
            while not self.halt:
                wait = at - time.ticks_diff(time.ticks_ms(), t0)
                if wait <= 0:
                    break
                await asyncio.sleep_ms(min(wait, 50))
            if self.halt:
                return
            self._ring(n, lvl, 1 + i % 4)
        while not self.halt and time.ticks_diff(time.ticks_ms(), t0) < period_ms:
            await asyncio.sleep_ms(50)

    def _play_noise(self, bright):
        # loop a noise buffer; switch buffers only when the brightness steps
        if self._cur == bright:
            return
        self._cur = bright
        if bright not in self._noise:
            self._noise[bright] = _noise(bright)
        self.spk.playRaw(self._noise[bright], NOISE_RATE, False, 400, -1, True)

    def _play_tone(self, f):
        # retrigger only when the pitch moved by more than ~1 %
        if self._cur and abs(f - self._cur) < self._cur * 0.01:
            return
        self._cur = f
        self.spk.tone(f, 60000)


def _cos(x):
    import math
    return math.cos(math.pi * x)
