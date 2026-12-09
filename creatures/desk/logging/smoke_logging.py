"""Runs the logging seed against a stubbed body on CPython, at virtual time.

A compressed morning: someone arrives and types for 20 minutes, reads
for 5 (surface quiet), moves the desk up by hand, types 10 more, taps
the screen, leaves; the clock jumps to evening and the day closes. The
desk must never be commanded.

    python creatures/desk/logging/smoke_logging.py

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
    wall0 = _real_time.mktime((2026, 9, 17, 8, 0, 0, 3, 260, -1))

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
        self.range_mm = 2000.0
        self.act_mg = 0.4
        self.touch = 0
        self.h = 720.0
        self.hand = None
        self.v = 0.0
        self.script = []
        self.log = []
        self.commanded = 0

    def step(self, dt):
        while self.script and self.script[0][0] <= CLK.t:
            _, label, fn = self.script.pop(0)
            self.log.append((CLK.t, "=== " + label))
            fn()
        if self.hand is None:
            self.v = 0.0
            return
        d = self.hand - self.h
        step = 40.0 * dt
        if abs(d) <= step:
            self.h, self.v, self.hand = self.hand, 0.0, None
        else:
            self.h += step if d > 0 else -step
            self.v = 40.0 if d > 0 else -40.0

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
    def peak_mg(self): return max(0.0, random.gauss(WORLD.act_mg, WORLD.act_mg * 0.3))
    def rms_mg(self): return WORLD.act_mg / 4.0
    def floor_mg(self): return 0.3
    def rate_hz(self): return 400
    def age_ms(self): return 0
    def ok(self): return True


class _Range:
    def mm(self): return WORLD.range_mm
    def age_ms(self): return 0
    def ok(self): return True


class _Desk:
    def height_mm(self): return WORLD.h
    def speed_mms(self): return WORLD.v
    def moving(self): return abs(WORLD.v) > 0.5
    def commanded(self): return False
    def target_mm(self): return None
    def connected(self): return True
    def kind(self): return "virtual"
    def age_ms(self): return 0
    def move_to(self, mm): WORLD.commanded += 1; return False
    def stop(self): pass
    def result(self): return None


class _Touch:
    def pressed(self):
        if WORLD.touch:
            WORLD.touch -= 1
            return True
        return False
    def last_s(self): return None


M = 60.0
def arrive(): WORLD.range_mm = 600.0
def leave(): WORLD.range_mm = 0.0        # no echo: the empty chair
def typing(): WORLD.act_mg = 15.0
def quiet(): WORLD.act_mg = 0.4
def hand(mm): return lambda: setattr(WORLD, "hand", float(mm))
def tap(): WORLD.touch += 1
def jump(hours): return lambda: setattr(CLK, "t", CLK.t + hours * 3600)

t = 5 * M
WORLD.at(t, "arrives", arrive)
WORLD.at(t + 0.5 * M, "types", typing)
t += 20 * M
WORLD.at(t, "reads (surface quiet)", quiet)
t += 5 * M
WORLD.at(t, "raises the desk by hand", hand(1100))
WORLD.at(t + 0.5 * M, "types again", typing)
t += 10 * M
WORLD.at(t, "a tap", tap)
t += 1 * M
WORLD.at(t, "leaves", leave)
WORLD.at(t, "...and the surface goes quiet", quiet)
t += 5 * M
WORLD.at(t, "the clock jumps to evening", jump(14))
T_END = t + 14 * 3600 + 2 * M


async def main():
    with open(os.path.join(HERE, "seed_instinct.py")) as f:
        code = f.read()
    env = {"send": send, "reflect": reflect, "asyncio": _asyncio, "time": _time,
           "math": math, "struct": None, "mem": {}, "IV": 1,
           "Act": _Act(), "Range": _Range(), "Desk": _Desk(), "Touch": _Touch(),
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
    "awake (logging condition",
    "desk at 72cm (sitting)",
    "arrived | range 60cm | desk 72cm (sitting)",
    "working — act ",
    "min(1m) | present 100% | working 100% busy 100% | range 60-60cm (echo 100%)",
    "idle — after ",
    "desk 72cm → 110cm — their hand (",
    ", present, standing)",
    "tap on my screen",
    "left — after 36m here | range no echo | desk 110cm (standing)",
    "day 2026-09-17 closed | present 37m over 1 visit(s) (longest 36m), first 08:05, last left 08:42 | working 3",
    "no reflection: this instinct only writes",
]
missing = [c for c in CHECKS if c not in text]
bad = [l for _, l in JOURNAL if l.startswith(("CRASH", "REFLECTION")) or "MY hand" in l]
mins = [l for _, l in JOURNAL if " min(" in l]
print()
if missing or bad or WORLD.commanded:
    for c in missing:
        print("MISSING:", c)
    for c in bad:
        print("BAD:", c)
    if WORLD.commanded:
        print("BAD: the desk was commanded", WORLD.commanded, "times")
    sys.exit(1)
print("smoke ok — {} journal lines, {} minute lines, {} checks, 0 moves, 0 reflections".format(
    len(JOURNAL), len(mins), len(CHECKS)))
