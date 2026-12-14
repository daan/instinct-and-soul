"""Runs the condition-4 seed against a simulated body on CPython, at virtual time.

A Monday in which the desk really moves (the replay of recorded days cannot):

  07:50  the desk is at sitting height from the evening before; nobody here
  08:10  rule 1: away 20 min, so standing           (the morning starts standing)
  08:40  my person arrives, stands, types
  09:45  they lower it by hand and sit, typing      (a change of posture: the hour restarts)
  10:50  they leave for 3 min                       rule 2: an hour sitting, so standing
  10:53  back; at 10:54 they lower it again         (undone: within 5 min of arriving)
  10:55  a nudge 76 -> 78 cm                         (no new hour)
  11:30  away 2 min                                  (sitting 35 min: nothing)
  12:00  lunch, 40 min                               rule 2 at 12:01: sitting an hour, so standing;
                                                     rule 1 at 12:20: already standing
  12:40  back, stands; 13:40 lowers it               (kept: an hour after arriving)
  14:45  a mug put down hard as they leave           rule 2 refused by the body: busy
  17:20  they leave for the day                      the day line 15 min later

    python creatures/desk/condition_4/smoke_condition_4.py
"""
import asyncio as _aio
import math
import os
import random
import sys
import time as _real_time

random.seed(4)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
from calc import Calc


class _Clock:
    t = 0.0
    wall0 = _real_time.mktime((2026, 12, 14, 7, 50, 0, 0, 348, -1))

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
    def localtime(secs=None):
        lt = _real_time.localtime(CLK.wall0 + CLK.t if secs is None else secs)
        return (lt.tm_year, lt.tm_mon, lt.tm_mday, lt.tm_hour, lt.tm_min, lt.tm_sec,
                lt.tm_wday, lt.tm_yday)


class World:
    def __init__(self):
        self.here = False
        self.act = 6.0
        self.h = 770.0
        self.target = None
        self.v = 0.0
        self.mine = None            # (from, to, t0) of a commanded move
        self.result = None
        self.script = []
        self.log = []
        self.commands = []

    def step(self, dt):
        while self.script and self.script[0][0] <= CLK.t:
            _, label, fn = self.script.pop(0)
            if label:
                self.log.append((CLK.t, "=== " + label))
            fn()
        if self.target is None:
            self.v = 0.0
            return
        d = self.target - self.h
        step = 30.0 * dt
        if abs(d) <= step:
            self.h, self.v, self.target = self.target, 0.0, None
            if self.mine:
                self.result = ("arrived", self.mine[0], self.h, CLK.t - self.mine[2])
                self.mine = None
        else:
            self.h += step if d > 0 else -step
            self.v = 30.0 if d > 0 else -30.0

    def at(self, hm, label, fn):
        h, m = map(int, hm.split(":"))
        lt = _real_time.localtime(CLK.wall0)
        t = _real_time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, m, 0, 0, 0, -1)) - CLK.wall0
        self.script.append((t, label, fn))
        self.script.sort(key=lambda s: s[0])


W = World()
JOURNAL = []


def send(msg):
    JOURNAL.append((CLK.t, str(msg)))


def reflect(reason):
    JOURNAL.append((CLK.t, "REFLECTION: " + str(reason)))


class _asyncio:
    @staticmethod
    async def sleep_ms(ms):
        CLK.t += ms / 1000.0
        W.step(ms / 1000.0)
        await _aio.sleep(0)


class _Act:
    def peak_mg(self):
        mg = 40.0 if W.v else W.act
        return max(0.0, random.gauss(mg, mg * 0.1))
    def rms_mg(self): return None
    def floor_mg(self): return None
    def rate_hz(self): return 400
    def age_ms(self): return 0
    def ok(self): return True


class _Range:
    def mm(self): return 700.0 if W.here else 0.0
    def age_ms(self): return 0
    def ok(self): return True


class _Thermal:
    def warm_px(self): return 120 if W.here else 15
    def max_excess_c(self): return 9.0 if W.here else 4.0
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
    _why = None
    def height_mm(self): return W.h
    def speed_mms(self): return W.v
    def moving(self): return abs(W.v) > 0.5
    def commanded(self): return W.mine is not None
    def target_mm(self): return None if W.mine is None else W.mine[1]
    def connected(self): return True
    def kind(self): return "virtual"
    def age_ms(self): return 0
    def busy(self): return W.act > 8.0
    def busy_mg(self): return (W.act, W.act)

    def move_to(self, mm):
        W.commands.append((CLK.t, mm))
        if not 740 <= mm <= 1130:
            self._why = "limit"
        elif self.busy():
            self._why = "busy"
        else:
            self._why = None
            W.mine = (W.h, float(mm), CLK.t)
            W.target = float(mm)
        return self._why is None

    def refusal(self): return self._why
    def stop(self): W.target = None

    def result(self):
        r = W.result
        W.result = None
        return r


class _Touch:
    def pressed(self): return False
    def last_s(self): return None


def arrive(): W.here = True
def leave(): W.here, W.act = False, 6.0
def typing(): W.act = 20.0
def quiet(): W.act = 6.0
def hand(mm): return lambda: setattr(W, "target", float(mm))

W.at("08:40", "arrives, stands, types", lambda: (arrive(), typing()))
W.at("09:45", "lowers it by hand and sits", hand(770))
W.at("10:50", "leaves for 3 min", leave)
W.at("10:53", "back", lambda: (arrive(), typing()))
W.at("10:54", "lowers it again (undone)", hand(760))
W.at("10:55", "a nudge 76 -> 78 cm", hand(780))
W.at("11:30", "away 2 min", leave)
W.at("11:32", "back", lambda: (arrive(), typing()))
W.at("12:00", "lunch, 40 min", leave)
W.at("12:40", "back, stands", lambda: (arrive(), typing()))
W.at("13:40", "lowers it (kept an hour)", hand(770))
W.at("14:44", "a mug put down hard", typing)
W.at("14:45", "leaves for 3 min", lambda: (setattr(W, "here", False)))
W.at("14:47", "", quiet)          # still ringing when rule 2 decides at 14:46
W.at("14:48", "back", lambda: (arrive(), typing()))
W.at("17:20", "leaves for the day", leave)
T_END = _real_time.mktime((2026, 12, 14, 18, 30, 0, 0, 0, -1)) - CLK.wall0


async def main():
    code = open(os.path.join(HERE, "seed_instinct.py")).read()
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

for t, line in sorted(JOURNAL + W.log, key=lambda e: e[0]):
    if not line.startswith("      "):
        print(line)

text = "\n".join(l for _, l in JOURNAL)
CHECKS = [
    "Monday 14 December",
    "I move the desk 77 cm → 112 cm · my person left at 07:50 · rule 1: away 20 min, so standing",
    "my person arrived — desk 112 cm (my height, since 08:10)",
    "my person lowered the desk 112 cm → 77 cm",
    "rule 2: sitting at the desk 6",
    "my person arrived — desk 112 cm (my height, since 10:51)",
    "after arriving at my height, back to sitting",
    "my person raised the desk 76 cm → 78 cm",
    "rule 2: sitting at the desk",
    "my body blocked the move to 112 cm: busy",
    "the day: first here 08:40",
    "I raised 4: kept 2, undone 1, blocked 1 · I lowered 0: kept 0, undone 0, blocked 0",
]
missing = [c for c in CHECKS if c not in text]
nudge_reset = [l for _, l in JOURNAL if "11:31" in l and "I move" in l]
bad = [l for _, l in JOURNAL if l.startswith(("CRASH", "REFLECTION"))] + nudge_reset
print()
if missing or bad:
    for c in missing:
        print("MISSING:", c)
    for c in bad:
        print("BAD:", c)
    sys.exit(1)
print("smoke ok — {} journal lines, {} commands to the desk".format(len(JOURNAL), len(W.commands)))
