"""smoke_pebble.py — the episode frame (lib/rest.py) and the seed on CPython.

Scripted life: on the table (a call is due at 45 s); picked up at 55 s and
held VERY still and level for 20 s — tremor only, the case where stillness
alone would wrongly read as rest — then played with, held again, put down at
95 s; a 3 s bump at 130 s. Checks:

  * the frame sees ONE episode (the still hold does not split it) + one bump
  * STAT: lines for both, with the experimenter's fields
  * the seed's own hand sense finds the same hold, and binds the call's
    outcome to the pickup
  * the seed does not call reflect() (the spine summons per episode)

    python creatures/pebble/_shared/smoke_pebble.py
"""
import asyncio
import math
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
import calc  # noqa: E402
import rest as rest_mod  # noqa: E402

CLOCK = [0.0]
TWO_PI = 2 * math.pi


def script(t):
    """(accel g, gyro dps) at time t."""
    r = random.Random(int(t * 1000))
    n = lambda s: r.gauss(0.0, s)  # noqa: E731
    if 130 <= t < 133:                                   # the bump
        return ((0.2, 0.1, 1.1), (15.0 + n(5), n(5), n(5)))
    if 122 <= t < 123:                                   # a knock on the desk:
        k = 14.0 * math.sin(TWO_PI * 15 * t)             # it rings, it does not
        return ((n(0.01), n(0.01), 1.0 + n(0.03)),       # tilt (2026-12-05)
                (k + n(1), 0.5 * k + n(1), n(1)))
    if 105 <= t < 120:                                   # typing on the desk:
        k = 2.0 * math.sin(TWO_PI * 12 * t)              # shivers, no tilt —
        return ((n(0.004), n(0.004), 1.0 + n(0.004)),    # must NOT be an
                (0.2 + k + n(0.3), n(0.3), n(0.3)))      # episode (2026-12-03)
    if t < 55 or t >= 95:                                # the table
        return ((n(0.002), n(0.002), 1.0 + n(0.002)),
                (0.2 + n(0.05), n(0.05), n(0.05)))       # bias + noise
    if t < 75:                                           # held still, level
        trem = 1.5 * math.sin(TWO_PI * 10 * t)   # still hands on the bench read 1.1+ (2026-12-03)
        return ((0.08 + n(0.003), 0.05, 0.995 + n(0.003)),
                (trem + n(0.2), 1.0 * math.sin(TWO_PI * 9 * t + 1) + n(0.2),
                 n(0.2)))
    if t < 85:                                           # played with
        w = math.sin(t * 6.0)
        return ((0.8 * w, 0.5, 0.5 + 0.9 * abs(w)), (150 * w, 60, 40))
    return ((0.3, 0.2, 0.93), (5 + n(2), 4 + n(2), n(2)))  # held again


class FakeTime:
    @staticmethod
    def ticks_ms():
        return int(CLOCK[0] * 1000)

    @staticmethod
    def localtime():
        return (2000, 1, 1, 0, 0, 0, 0, 0)


class Stop(Exception):
    pass


END_S = 150.0
REST = rest_mod.Rest()
LOG, REFLECTS = [], []


def tick_body():
    """What main.py's body() does with each frame event."""
    a, g = script(CLOCK[0])
    ev = REST.update(a, g, CLOCK[0])
    if ev is None:
        return
    if ev[0] == "handled":
        LOG.append("EPISODE: picked up")
    elif ev[0] == "bump":
        LOG.append("EPISODE: a bump — {:.0f}s".format(ev[2]))
        LOG.append("STAT: bump dur={}".format(ev[2]))
    else:
        ep = ev[2]
        LOG.append("EPISODE: #{n} ends — {dur_s}s, at rest on {face}".format(**ep))
        LOG.append("STAT: episode n={n} dur={dur_s} act_mean={act_mean} "
                   "act_peak={act_peak} tremor={tremor} jolts={jolts} "
                   "level={level_s} faces={faces}".format(**ep))


class FakeAsyncio:
    CancelledError = asyncio.CancelledError

    @staticmethod
    async def sleep_ms(ms):
        steps = max(1, int(ms // 10))             # body at 100 Hz
        for _ in range(steps):
            CLOCK[0] += ms / 1000.0 / steps
            tick_body()
        if CLOCK[0] > END_S:
            raise Stop()
        await asyncio.sleep(0)

    @staticmethod
    async def sleep(s):
        await FakeAsyncio.sleep_ms(s * 1000)


class Imu:
    @staticmethod
    def getAccel():
        return script(CLOCK[0])[0]

    @staticmethod
    def getGyro():
        return script(CLOCK[0])[1]


class Synth:
    def __getattr__(self, name):
        return lambda *a: None


def main():
    env = {
        "send": lambda m: LOG.append(str(m)),
        "reflect": lambda r: (REFLECTS.append(r), LOG.append("REFLECTION: " + r)),
        "asyncio": FakeAsyncio, "time": FakeTime, "math": math,
        "M5": None, "Imu": Imu, "Synth": Synth(),
        "mem": {}, "IV": 1, "Calc": calc.Calc,
    }
    # another condition's seed can be smoked: smoke_pebble.py <seed.py>
    with open(sys.argv[1] if len(sys.argv) > 1
              else os.path.join(HERE, "seed_instinct.py")) as f:
        src = f.read()
    # the scripted life below expects the first call at 45 s, whatever the
    # seed under test says
    src = re.sub(r"CALL_AFTER_S = [\d.]+", "CALL_AFTER_S = 45.0", src, count=1)
    exec(src, env)
    try:
        asyncio.run(env["run"]())
    except Stop:
        pass
    for line in LOG:
        print("  " + line)

    ends = [l for l in LOG if re.match(r"EPISODE: #\d+ ends", l)]
    assert len(ends) == 1, ends                      # the still hold did not split it
    assert REST.last["dur_s"] > 35, REST.last
    assert any(l.startswith("EPISODE: a bump") for l in LOG)
    stats = [l for l in LOG if l.startswith("STAT:")]
    assert len(stats) == 2 and "tremor=" in stats[0], stats
    holds = [l for l in LOG if l.startswith("HOLD #")]
    assert len(holds) == 2, holds                    # the seed felt both
    assert any(re.search(r"held 1[01]s after the call", l) for l in LOG), \
        "call outcome did not bind to the pickup"
    assert not REFLECTS, REFLECTS
    print("\nOK — 1 episode + 1 bump in the frame, STAT for both, "
          "the seed felt both holds, call outcome bound, no reflect()")


if __name__ == "__main__":
    main()
