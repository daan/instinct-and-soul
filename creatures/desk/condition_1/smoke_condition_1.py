"""Runs the condition-1 seed against a stubbed body on CPython, at virtual time.

A compressed day: they arrive, type for 15 minutes and leave — a minute
later the desk must go up to 110. They come back, work 12 minutes at it
(kept), leave again — the desk must go down to 85. They come back and
put it back up by hand within two minutes (a no), stay 7 minutes and
leave: a third move. A two-minute visit must NOT earn a move. Evening: the day closes, no reflection.

    python creatures/desk/condition_1/smoke_condition_1.py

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
    wall0 = _real_time.mktime((2026, 10, 1, 8, 0, 0, 3, 274, -1))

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
        self.range_mm = 0.0             # no echo: the empty chair
        self.act_mg = 0.4
        self.touch = 0
        self.h = 850.0
        self.hand = None                # where the desk is travelling to
        self.v = 0.0
        self.pir_last = None            # when the PIR last saw motion
        self.pir_next = None
        self.script = []
        self.log = []
        self.commanded = 0
        self.cmd = None                 # (from, target, t0) of OUR move in flight
        self.result = None

    def present(self):
        return 0 < self.range_mm < 1000

    def step(self, dt):
        while self.script and self.script[0][0] <= CLK.t:
            _, label, fn = self.script.pop(0)
            self.log.append((CLK.t, "=== " + label))
            fn()
        # a person at the desk trips the PIR every 20 s or so
        if self.present():
            if self.pir_next is None or CLK.t >= self.pir_next:
                self.pir_last = CLK.t
                self.pir_next = CLK.t + 20.0
        else:
            self.pir_next = None
        if self.cmd is not None and self.present():
            # the body rule's acting half: a commanded move under a person stops
            self.result = ("interrupted", self.cmd[0], self.h, CLK.t - self.cmd[2])
            self.cmd, self.hand = None, None
            self.log.append((CLK.t, "=== (the body stopped the move: someone within a metre)"))
        if self.hand is None:
            self.v = 0.0
            return
        d = self.hand - self.h
        step = 40.0 * dt
        if abs(d) <= step:
            self.h, self.v, self.hand = self.hand, 0.0, None
            if self.cmd is not None:
                self.result = ("arrived", self.cmd[0], self.h, CLK.t - self.cmd[2])
                self.cmd = None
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
    def peak_mg(self): return max(0.0, random.gauss(WORLD.act_mg, WORLD.act_mg * 0.12))
    def rms_mg(self): return WORLD.act_mg / 4.0
    def floor_mg(self): return 0.3
    def rate_hz(self): return 400
    def age_ms(self): return 0
    def ok(self): return True


class _Range:
    def mm(self): return WORLD.range_mm
    def age_ms(self): return 0
    def ok(self): return True


class _Pir:
    def high(self): return WORLD.pir_last is not None and CLK.t - WORLD.pir_last < 2.0
    def seen(self): return self.high()
    def last_s(self): return None if WORLD.pir_last is None else CLK.t - WORLD.pir_last
    def per_min(self): return 3 if WORLD.present() else 0
    def ok(self): return True


class _Desk:
    """The runtime's face, with the body rule: refused while someone is
    within a metre."""
    def height_mm(self): return WORLD.h
    def speed_mms(self): return WORLD.v
    def moving(self): return abs(WORLD.v) > 0.5
    def commanded(self): return WORLD.cmd is not None
    def target_mm(self): return None if WORLD.cmd is None else WORLD.cmd[1]
    def connected(self): return True
    def kind(self): return "virtual"
    def age_ms(self): return 0

    def move_to(self, mm):
        WORLD.commanded += 1
        if WORLD.present():
            JOURNAL.append((CLK.t, "LOG: refused to move the desk — someone is {:.0f} mm away".format(WORLD.range_mm)))
            return False
        WORLD.cmd = (WORLD.h, float(mm), CLK.t)
        WORLD.hand = float(mm)
        return True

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
def arrive(): WORLD.range_mm = 600.0
def leave(): WORLD.range_mm = 0.0
def typing(): WORLD.act_mg = 20.0
def quiet(): WORLD.act_mg = 6.0      # the real floor: the 0.3 s peak of sensor noise
def hand(mm): return lambda: setattr(WORLD, "hand", float(mm))
def jump(hours): return lambda: setattr(CLK, "t", CLK.t + hours * 3600)

t = 5 * M
WORLD.at(t, "arrives, types", arrive); WORLD.at(t + 0.5 * M, "", typing)
t += 15 * M
WORLD.at(t, "leaves", leave); WORLD.at(t, "", quiet)
# +1 min: left; the desk starts 85 -> 110 ...
WORLD.at(t + 1 * M + 3, "a passer-by crosses the beam for 3 s", lambda: setattr(WORLD, "range_mm", 500.0))
WORLD.at(t + 1 * M + 6, "...and is gone", leave)
# ... stops, and must finish 30 s later
t += 10 * M
WORLD.at(t, "comes back, works 12 min at MY height", arrive); WORLD.at(t + 0.5 * M, "", typing)
t += 12 * M
WORLD.at(t, "leaves again", leave); WORLD.at(t, "", quiet)
# +1 min: the desk should go 110 -> 85
t += 5 * M
WORLD.at(t, "comes back...", arrive)
t += 1.5 * M
WORLD.at(t, "...and puts it back up by hand: a no", hand(1100))
t += 6 * M
WORLD.at(t, "leaves after 7 min: a third move", leave)
t += 2 * M
WORLD.at(t, "back for two minutes", arrive)
t += 2 * M
WORLD.at(t, "leaves (too short: no move expected)", leave)
t += 4 * M
WORLD.at(t, "the clock jumps to evening", jump(14))
T_END = t + 14 * 3600 + 2 * M


async def main():
    with open(os.path.join(HERE, "seed_instinct.py")) as f:
        code = f.read()
    env = {"send": send, "reflect": reflect, "asyncio": _asyncio, "time": _time,
           "math": math, "struct": None, "mem": {}, "IV": 1,
           "Act": _Act(), "Range": _Range(), "Pir": _Pir(), "Desk": _Desk(), "Touch": _Touch(),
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
    if " min(" not in line:
        print("{:>7.0f}s  {}".format(t, line))

text = "\n".join(l for _, l in JOURNAL)
CHECKS = [
    "awake (condition 1: two heights, 85cm and 110cm",
    "desk at 85cm (sitting)",
    "arrived | range 60cm | desk 85cm (sitting)",
    "left — after 15m here | range no echo | desk 85cm (sitting)",
    "moving the desk 85cm → 110cm — they sat 15m and have been away 1m (invite standing; move 1 today)",
    "I raised the desk 85cm → ",
    "(stopped short at ",
    "— I will finish it once the way is clear, if they are still away)",
    "finishing my move ",
    " → 110cm — the way is clear again",
    " → 110cm (arrived, ",
    "back — 10m away — desk at 110cm (I put it there; was 85cm)",
    "they kept my height — standing at 110cm for 10m",
    "moving the desk 110cm → 85cm — they stood 12m and have been away 1m (invite sitting; move 2 today)",
    "I lowered the desk 110cm → 85cm (arrived, 6s;",
    "they moved the desk 85cm → 110cm (present, standing)",
    "...that undid my height ",
    "— a no",
    "moving the desk 110cm → 85cm — they stood 8m and have been away 1m (invite sitting; move 3 today)",
    "left — after 2m here | range no echo | desk 85cm (sitting) — too short a visit to answer",
    "my moves 3: kept 1, undone 1, cut short 1 | their moves 1",
    "no reflection: condition 1 does not think",
]
missing = [c for c in CHECKS if c not in text]
bad = [l for _, l in JOURNAL if l.startswith(("CRASH", "REFLECTION")) or "refused" in l]
mins_ = [l for _, l in JOURNAL if " min(" in l]
print()
if missing or bad or WORLD.commanded != 4:
    for c in missing:
        print("MISSING:", c)
    for c in bad:
        print("BAD:", c)
    if WORLD.commanded != 4:
        print("BAD: the desk was commanded", WORLD.commanded, "times, expected 4 (3 moves, one finished in two goes)")
    sys.exit(1)
print("smoke ok — {} journal lines, {} minute lines, {} checks, 3 moves, 0 reflections".format(
    len(JOURNAL), len(mins_), len(CHECKS)))
