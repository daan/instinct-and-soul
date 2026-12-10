"""Runs the condition-3 seed against a stubbed body on CPython, at virtual time.

A compressed day. They arrive at a sitting desk and work: typing with a
short pause in it, a still stretch, leaning back, typing again — the trace
must show each as one line with its duration. They leave; a minute later
the desk goes up, but a knock on the surface makes the body refuse it once
(busy) and it tries again. They come back to standing and keep it. They
leave while it is standing: nothing to do. A three-minute visit in which
they lower it by hand is too short to answer. They come back, sit, work,
leave: up again, and once the absence reaches 15 minutes "the day so far"
is written. Evening: the day closes. The instinct never calls reflect()
here; the body's day frame does the summoning, which this harness does
not simulate.

    python creatures/desk/condition_3/smoke_condition_3.py

Prints the journal and checks the lines that carry the record."""
import asyncio as _aio
import math
import os
import random
import sys
import time as _real_time

random.seed(7)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
from calc import Calc


class _Clock:
    t = 0.0
    wall0 = _real_time.mktime((2026, 12, 10, 8, 0, 0, 3, 344, -1))

CLK = _Clock()
_WRAP = 1 << 30


class _time:
    @staticmethod
    def ticks_ms():
        return int(CLK.t * 1000) % _WRAP

    @staticmethod
    def ticks_diff(a, b):
        d = (a - b) % _WRAP
        return d - _WRAP if d >= _WRAP // 2 else d

    @staticmethod
    def localtime():
        return _real_time.localtime(CLK.wall0 + CLK.t)


class World:
    def __init__(self):
        self.here = False
        self.range_mm = 0.0
        self.act_mg = 6.0               # the real floor of the 0.3 s peak
        self.touch = 0
        self.h = 770.0
        self.hand = None
        self.v = 0.0
        self.script = []
        self.log = []
        self.commanded = 0
        self.cmd = None
        self.result = None

    def step(self, dt):
        while self.script and self.script[0][0] <= CLK.t:
            _, label, fn = self.script.pop(0)
            if label:
                self.log.append((CLK.t, "=== " + label))
            fn()
        if self.hand is None:
            self.v = 0.0
            return
        d = self.hand - self.h
        step = 30.0 * dt
        if abs(d) <= step:
            self.h, self.v, self.hand = self.hand, 0.0, None
            if self.cmd is not None:
                self.result = ("arrived", self.cmd[0], self.h, CLK.t - self.cmd[2])
                self.cmd = None
        else:
            self.h += step if d > 0 else -step
            self.v = 30.0 if d > 0 else -30.0

    def at(self, t, label, fn):
        self.script.append((t, label, fn))
        self.script.sort(key=lambda s: s[0])


WORLD = World()
JOURNAL = []


def send(msg):
    JOURNAL.append((CLK.t, str(msg)))


def reflect(reason):
    JOURNAL.append((CLK.t, "REFLECTION: " + str(reason)))


class _asyncio:
    @staticmethod
    async def sleep_ms(ms):
        CLK.t += ms / 1000.0
        WORLD.step(ms / 1000.0)
        await _aio.sleep(0)


class _Act:
    def peak_mg(self):
        mg = WORLD.act_mg if WORLD.v == 0 else 40.0      # the motor shakes the surface
        return max(0.0, random.gauss(mg, mg * 0.12))
    def rms_mg(self): return WORLD.act_mg / 4.0
    def floor_mg(self): return 0.3
    def rate_hz(self): return 400
    def age_ms(self): return 0
    def ok(self): return True


class _Range:
    def mm(self): return WORLD.range_mm
    def age_ms(self): return 0
    def ok(self): return True


class _Thermal:
    def warm_px(self): return 100 if WORLD.here else 15
    def max_excess_c(self): return 9.5 if WORLD.here else 4.0
    def centre(self): return (15.0, 12.0)
    def room_c(self): return 20.5
    def delta(self): return 2.5
    def set_delta(self, c): pass
    def age_ms(self): return 300
    def ok(self): return True


class _Pir:
    def high(self): return None
    def seen(self): return False
    def last_s(self): return None
    def per_min(self): return 0
    def ok(self): return False


class _Desk:
    """The runtime's face with the new body rules: refused while the
    surface is busy or outside 740..1130; presence is allowed."""
    _why = None
    def height_mm(self): return WORLD.h
    def speed_mms(self): return WORLD.v
    def moving(self): return abs(WORLD.v) > 0.5
    def commanded(self): return WORLD.cmd is not None
    def target_mm(self): return None if WORLD.cmd is None else WORLD.cmd[1]
    def connected(self): return True
    def kind(self): return "virtual"
    def age_ms(self): return 0
    def busy(self): return WORLD.act_mg > 8.0

    def move_to(self, mm):
        WORLD.commanded += 1
        if not 740 <= mm <= 1130:
            self._why = "limit"
        elif self.busy():
            self._why = "busy"
            JOURNAL.append((CLK.t, "LOG: refused to move the desk — the surface is busy"))
        else:
            self._why = None
            WORLD.cmd = (WORLD.h, float(mm), CLK.t)
            WORLD.hand = float(mm)
        return self._why is None

    def refusal(self): return self._why
    def stop(self): WORLD.hand = None

    def result(self):
        r = WORLD.result
        WORLD.result = None
        return r


class _Touch:
    def pressed(self):
        if WORLD.touch:
            WORLD.touch -= 1
            return True
        return False
    def last_s(self): return None


M = 60.0
def arrive():
    WORLD.here, WORLD.range_mm = True, 600.0
def leave():
    WORLD.here, WORLD.range_mm, WORLD.act_mg = False, 0.0, 6.0
def typing(): WORLD.act_mg = 20.0
def quiet(): WORLD.act_mg = 6.0
def lean(): WORLD.range_mm = 0.0           # warm, but out of the beam
def sit_up(): WORLD.range_mm = 600.0
def hand(mm): return lambda: setattr(WORLD, "hand", float(mm))
def jump(hours): return lambda: setattr(CLK, "t", CLK.t + hours * 3600)

t = 5 * M
WORLD.at(t, "arrives (desk at 77), types", arrive); WORLD.at(t + 10, "", typing)
WORLD.at(t + 4 * M, "a 40 s pause", quiet); WORLD.at(t + 4 * M + 40, "", typing)
WORLD.at(t + 8 * M, "stops typing for 3 min", quiet)
WORLD.at(t + 11 * M, "leans back for a minute", lean)
WORLD.at(t + 12 * M, "sits up and types again", sit_up); WORLD.at(t + 12 * M + 5, "", typing)
t += 16 * M
WORLD.at(t, "leaves", leave)
WORLD.at(t + 1 * M - 2, "a mug put down hard while away: the surface is busy", typing)
WORLD.at(t + 1 * M + 3, "", quiet)
t += 10 * M
WORLD.at(t, "comes back, works 12 min standing", arrive); WORLD.at(t + 20, "", typing)
t += 12 * M
WORLD.at(t, "leaves while it is standing: nothing to do", leave)
t += 5 * M
WORLD.at(t, "comes back for three minutes...", arrive)
WORLD.at(t + 1 * M, "...lowers it by hand", hand(770))
t += 3 * M
WORLD.at(t, "...and leaves: too short a visit to answer", leave)
t += 3 * M
WORLD.at(t, "comes back, sits and works", arrive); WORLD.at(t + 10, "", typing)
t += 8 * M
WORLD.at(t, "leaves: up again, and after 15 min the day so far", leave)
t += 20 * M
WORLD.at(t, "the clock jumps to evening", jump(14))
T_END = t + 14 * 3600 + 2 * M


async def main():
    with open(os.path.join(HERE, "seed_instinct.py")) as f:
        code = f.read()
    env = {"send": send, "reflect": reflect, "asyncio": _asyncio, "time": _time,
           "math": math, "struct": None, "mem": {}, "IV": 1,
           "Act": _Act(), "Range": _Range(), "Thermal": _Thermal(), "Pir": _Pir(),
           "Desk": _Desk(), "Touch": _Touch(),
           "Calc": type("Calc", (), {"Gate": Calc.Gate, "Ema": Calc.Ema,
                                     "Running": Calc.Running, "Ring": Calc.Ring})}
    exec(code, env)
    task = _aio.create_task(env["run"]())
    while CLK.t < T_END and not task.done():
        await _aio.sleep(0)
    if task.done():
        task.result()
    task.cancel()
    try:
        await task
    except _aio.CancelledError:
        pass


_aio.run(main())

for t, line in sorted(JOURNAL + WORLD.log, key=lambda e: e[0]):
    print("{:>7.0f}s  {}".format(t, line))

text = "\n".join(l for _, l in JOURNAL)
CHECKS = [
    "awake (condition 3: up to standing 111cm a minute after they leave, if they were here 5m",
    "arrived | desk 77cm (sitting) | warm 100 px",
    "· typing 4m (mean ",
    "· pause 3",                 # the 40 s pause, its edges blurred by the 3 s average
    "· still 3m (present, not typing)",
    "· leaning back 6",          # ~60 s, until the typing that followed began
    " — then they left",
    "left — after 16m here | desk 77cm (sitting)",
    "my body refused the move to 111cm: busy",
    "moving the desk 77cm → 111cm — they sat 16m and have been away ",
    "── I raised the desk 77cm → 111cm (arrived, ",
    "back — 10m away — desk at 111cm (I put it there; was 77cm)",
    "they kept my height — standing at 111cm for 10m",
    "left — after 12m here | desk 111cm (standing) — already standing, nothing for me to do",
    "── they lowered the desk 111cm → 77cm — they were ",
    "left — after 3m here | desk 77cm (sitting) — too short a visit to answer",
    "moving the desk 77cm → 111cm — they sat 8m and have been away ",
    "the day so far | sat ",
    "my moves 2: kept 1, undone 0, cut short 0, refused 1 | their moves up 0 down 1",
    "day 2026-12-10 closed | sat ",
]
missing = [c for c in CHECKS if c not in text]
bad = [l for _, l in JOURNAL if l.startswith(("CRASH", "REFLECTION"))]
bad += [l for _, l in JOURNAL if "· typing" in l and "08:49" in l]   # the hand-move rang
phantom = [l for _, l in JOURNAL if "· typing" in l and "(mean 7mg)" in l]
print()
if missing or bad or WORLD.commanded != 3:
    for c in missing:
        print("MISSING:", c)
    for c in bad:
        print("BAD:", c)
    if WORLD.commanded != 3:
        print("BAD: the desk was commanded", WORLD.commanded, "times, expected 3 (one refused, two moves)")
    sys.exit(1)
print("smoke ok — {} journal lines, {} trace lines, {} checks, 2 moves + 1 refusal, 0 reflections".format(
    len(JOURNAL), sum(1 for _, l in JOURNAL if " · " in l), len(CHECKS)))
