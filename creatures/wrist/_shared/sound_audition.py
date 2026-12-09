"""
Tune the chirp and the breath by ear, on the speaker. Nothing is written
to the device; the knobs live in lib/voice.py (SOUND) — copy what you like
there before flashing.

  cd creatures/wrist/_shared
  M="../../../.venv/bin/mpremote mount ."
  $M run sound_audition.py                                  # demo of both
  $M exec "import sound_audition as a; a.chirp()"
  $M exec "import sound_audition as a; a.chirp(chirp_f0=3600, chirp_f1=2400, chirp_n=3)"
  $M exec "import sound_audition as a; a.breaths()"         # all 5 breath styles
  $M exec "import sound_audition as a; a.breath(6, breath_kind='wind')"   # 6/min
  $M exec "import sound_audition as a; a.breath(12, n=3, breath_kind='sigh', breath_tone_hz=400)"
  $M exec "import sound_audition as a; a.show()"            # current knobs
  $M exec "import sound_audition as a; a.programs()"        # audition GM instruments
  $M exec "import sound_audition as a; a.breath(6, breath_style='pad', pad_prog=91)"
"""
import sys

sys.path.insert(0, "lib")
import asyncio  # noqa: E402
import M5  # noqa: E402

M5.begin()
from voice import Voice  # noqa: E402

_v = None
SYNTH = True            # False: tune the built-in speaker instead


def _voice(kw):
    global _v
    if _v is None:
        _v = Voice(hap=None, synth=SYNTH)   # never the haptic here
        _v.verbose = True
    _v.tune(sound=kw)
    return _v


def show():
    v = _voice({})
    for k, val in sorted((v.syn if v.synth else v.sound).items()):
        print("  %-18s %r" % (k, val))


def chirp(n=1, gap_ms=800, **kw):
    v = _voice(kw)

    async def go():
        for i in range(n):
            await v.chirp()
            await asyncio.sleep_ms(gap_ms)
    asyncio.run(go())
    v.stop()


def breath(per_min=6, n=1, **kw):
    v = _voice(kw)

    async def go():
        for i in range(n):
            print("breath %d/%d at %s/min (%.1f s), style %s" % (
                i + 1, n, per_min, 60.0 / per_min,
                v.syn["breath_style"] if v.synth else v.sound["breath_kind"]))
            await v.breath(60.0 / per_min)
    asyncio.run(go())
    v.stop()


STYLES = ("motif", "pad", "bells")                 # synth
KINDS = ("chimes", "bells", "drone")               # speaker (also: air hiss wind hum sigh)


def breaths(per_min=12, n=2, **kw):
    """Every breath style in turn, n breaths each."""
    if SYNTH:
        for k in STYLES:
            print("== breath_style=%r" % k)
            kw["breath_style"] = k
            breath(per_min, n, **kw)
        return
    for k in KINDS:
        print("== breath_kind=%r" % k)
        kw["breath_kind"] = k
        breath(per_min, n, **kw)


def program(prog, notes=(67, 72, 76, 79), ms=500, vel=75):
    """Audition any GM program (0-based) with a little phrase."""
    v = _voice({})

    async def go():
        sy = v.synth
        sy.program(5, prog)
        sy.control_change(5, 121, 0)
        sy.control_change(5, 91, 60)
        from voice import note_name
        for n in notes:
            print("  ", note_name(n))
            sy.note(5, n, ms, vel)
            await asyncio.sleep_ms(ms)
        await asyncio.sleep_ms(1200)
    asyncio.run(go())


def programs(progs=(8, 9, 10, 11, 12, 14, 108, 112, 88, 89, 91, 92), **kw):
    for p in progs:
        from voice import prog_name
        print("program", p, prog_name(p))
        program(p, **kw)


def beat(bpm=60, seconds=8, **kw):
    """Chirps at a heart tempo, as 'chirp' mode does."""
    chirp(n=int(seconds * bpm / 60), gap_ms=max(0, int(60000 / bpm) - 250), **kw)


if __name__ == "__main__":
    print("chirp x3"); chirp(3)
    print("chirps at 60 bpm"); beat(60, 5)
    breaths(12, 1)
    show()
