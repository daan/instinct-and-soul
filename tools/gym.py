"""gym.py — a synthetic person plays the pebble's secret game, no hardware.

The soul's instinct runs for real on a simulated body (virtual clock, a rigid
body with an IMU, a synth that records what it is told to play, the body's own
episode frame from lib/rest.py). A synthetic person holds it and searches the
way a person does: it HEARS the ticks and keeps whatever movement sounds
warmer. After each episode the real reflection loop runs with a real model,
and the new instinct is swapped in — exactly the device's life, minus hands.

    .venv/bin/python tools/gym.py creatures/pebble/secret_trace \
        --llm opus --person follower --rounds 30 --label opus-follower-1

    --llm none          no model: the seed plays every round (a dry run)
    --instinct FILE     start from this instinct instead of the seed
    --person follower   hill-climbs on the heard ticks (modelled on the
                        sessions of 2026-12-08: brisk, slow to slow down,
                        leaves ~5 s after a find, patient ~1-2 min when warm)
             child      lively, cannot hold still or go slowly, imprecise,
                        gives up after ~25 s cold / 1 min warm
             careful    slow and exact, rarely fast, very patient
             chance     ignores the ticks: tries things at random
             quitter    puts it down after ~15 s whatever happens

Sessions land in sim_out/gym/<label>/logs/ (gitignored), in the spine's own
format, so the same analysis reads them. A one-line-per-round summary is
printed and saved as summary.tsv beside the logs.
"""
import argparse
import asyncio
import math
import os
import random
import re
import shutil
import signal
import sys
import time as real_time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from instinct_and_soul.llm import load_llm                       # noqa: E402
from instinct_and_soul.reflection import Creature, ReflectionLoop  # noqa: E402

TWO_PI = 2 * math.pi
DEG = math.pi / 180.0
BODY_DT = 0.01                      # the body ticks at 100 Hz
WALL_LIMIT_S = 40                   # an instinct that never yields is hung

_MARKERS = ("LOG:", "REFLECTION:", "CRASH:", "UPDATE:", "NO UPDATE:",
            "FAILED REFLECTION:", "OPERATOR:", "BOOT:", "MEM:", "IV:",
            "EPISODE:", "SWAP:", "STAT:")


def typed(msg):
    msg = str(msg)
    return msg if msg.startswith(_MARKERS) else "LOG: " + msg


# ── small vector maths ──────────────────────────────────────────────────────
def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def norm(a):
    return math.sqrt(dot(a, a))


def unit(a):
    n = norm(a) or 1.0
    return (a[0] / n, a[1] / n, a[2] / n)


def angle_deg(a, b):
    return math.degrees(math.acos(max(-1.0, min(1.0, dot(unit(a), unit(b))))))


def rotate(v, axis, ang):
    """Rodrigues: v turned by ang (rad) about the unit axis."""
    c, s = math.cos(ang), math.sin(ang)
    k = cross(axis, v)
    d = dot(axis, v) * (1 - c)
    return (v[0] * c + k[0] * s + axis[0] * d,
            v[1] * c + k[1] * s + axis[1] * d,
            v[2] * c + k[2] * s + axis[2] * d)


FACES = {"Z+": (0, 0, 1), "Z-": (0, 0, -1), "X+": (1, 0, 0), "X-": (-1, 0, 0),
         "Y+": (0, 1, 0), "Y-": (0, -1, 0)}
TILTS = {"Z+/Y+": unit((0, 1, 1)), "Z+/X+": unit((1, 0, 1)),
         "Z+/X-": unit((-1, 0, 1)), "Z+/Y-": unit((0, -1, 1))}
POSES = dict(FACES, **TILTS)
AXES = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}
# This person is brisk: slow speeds are in the repertoire but reached for less.
SPEEDS = (0, 15, 30, 60, 100, 150, 220)
SPEED_W = (3, 1, 1, 2, 3, 3, 2)
PERIODS = (0.6, 1.0, 1.6, 2.4)

# Who is holding it. Each differs in what they CAN do, not only in strategy:
#   speed_w   how readily each speed in SPEEDS is reached for
#   wobble    dps of unintended movement on top of anything they do
#   aim_deg   how far off a pose they land
#   cold/warm seconds of patience when it sounds cold / close
#   slow      can they deliberately slow down when stuck near warm
#   follow    do they listen to the ticks at all
PROFILES = {
    # the sessions of 2026-12-08: brisk, slow to slow down, patient when warm
    "follower": dict(speed_w=(3, 1, 1, 2, 3, 3, 2), wobble=0, aim_deg=4,
                     cold=45, warm=125, slow=True, follow=True),
    # a seven-year-old: lively, cannot hold still or go slowly, imprecise,
    # gives up sooner
    "child":    dict(speed_w=(1, 0, 1, 2, 4, 4, 4), wobble=18, aim_deg=14,
                     cold=25, warm=60, slow=False, follow=True),
    # a careful adult: slow and exact, rarely fast, very patient
    "careful":  dict(speed_w=(4, 4, 3, 2, 1, 0, 0), wobble=0, aim_deg=2,
                     cold=60, warm=180, slow=True, follow=True),
    "chance":   dict(speed_w=(3, 1, 1, 2, 3, 3, 2), wobble=0, aim_deg=4,
                     cold=45, warm=45, slow=False, follow=False),
    "quitter":  dict(speed_w=(3, 1, 1, 2, 3, 3, 2), wobble=0, aim_deg=4,
                     cold=15, warm=15, slow=False, follow=True),
}


# ── the world: one rigid pebble, a clock, a synth that listens ─────────────
class World:
    def __init__(self, seed):
        self.t = 0.0
        self.rng = random.Random(seed)
        self.up = (0.0, 0.0, 1.0)        # world-up in body axes = accel at rest
        self.R = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
        #          ^ body -> world; its columns are the body axes in the world
        self.lin = (0.0, 0.0, 0.0)       # linear acceleration, g, body axes
        self.on_note = None              # a listener, e.g. the viewer's sound
        self._n = 0
        self.w = (0.0, 0.0, 0.0)         # body angular velocity, dps
        self.in_hand = False
        self.notes = []                  # (t, ch, note, ms, vel) as played
        self.lines = []                  # (t, line) the instinct sent

    def step(self, w_cmd, dt):
        """Advance the body by dt under commanded body rates (dps)."""
        r = self.rng
        if self.in_hand:                 # a living hand shivers at ~10 Hz
            tr = (1.5 * math.sin(TWO_PI * 10 * self.t),
                  1.0 * math.sin(TWO_PI * 9 * self.t + 1), 0.0)
            n = 0.2
        else:                            # a table: bias and sensor noise only
            tr, n, w_cmd = (0.2, 0.0, 0.0), 0.05, (0.0, 0.0, 0.0)
        self.w = tuple(w_cmd[i] + tr[i] + r.gauss(0, n) for i in range(3))
        sp = norm(w_cmd)
        if sp > 1e-6:                    # R <- R . Rot(axis, angle)
            ax, ang, R = unit(w_cmd), sp * DEG * dt, self.R
            cols = [rotate(e, ax, ang) for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
            self.R = [[dot(R[i], cols[j]) for j in range(3)]
                      for i in range(3)]
            self._n += 1
            if self._n % 500 == 0:       # keep it a rotation
                c = [[self.R[i][j] for i in range(3)] for j in range(3)]
                x = unit(c[0])
                y = unit(tuple(c[1][i] - dot(c[1], x) * x[i] for i in range(3)))
                z = cross(x, y)
                self.R = [[x[i], y[i], z[i]] for i in range(3)]
            self.up = unit(tuple(self.R[2]))     # world-up seen from the body
        self.t += dt

    def accel(self):
        r = self.rng
        return tuple(self.up[i] + self.lin[i] + r.gauss(0, 0.003)
                     for i in range(3))

    def heard(self, since):
        return [n for n in self.notes if n[0] >= since]


# ── the synthetic person ───────────────────────────────────────────────────
class Person:
    """A generator-driven hand. `drive()` yields body rates every body tick
    and reads back nothing but what a person has: the sound, and (for the
    found tune) the knowledge that something was found."""

    def __init__(self, world, kind, rng):
        self.w, self.kind, self.rng = world, kind, rng
        self.p = PROFILES[kind]
        self.found_at = None             # set by the gym when a find is logged
        self.ever_ticked = False
        self.report = {}

    # -- primitives ---------------------------------------------------------
    def _goto(self, target, speed=150.0, max_s=2.5):
        t0 = self.w.t
        aim = self.p["aim_deg"]
        if aim > 4:                      # lands near the pose, not on it
            r = self.rng
            target = unit(rotate(target, unit((r.gauss(0, 1), r.gauss(0, 1),
                                               r.gauss(0, 1))),
                                 r.uniform(0.3, 1.0) * aim * DEG))
        while self.w.t - t0 < max_s:
            if angle_deg(self.w.up, target) < 4.0:
                return
            n = cross(self.w.up, target)
            if norm(n) < 1e-3:           # opposite: any perpendicular axis
                n = cross(self.w.up, (1, 0, 0) if abs(self.w.up[0]) < 0.9
                          else (0, 1, 0))
            n = unit(n)
            yield (-speed * n[0], -speed * n[1], -speed * n[2])

    def _move(self, cand, dur):
        t0 = self.w.t
        a = AXES[cand["axis"]]
        s = float(cand["speed"])
        wb = self.p["wobble"]
        while self.w.t - t0 < dur:
            if s <= 0:
                v = (0.0, 0.0, 0.0)
            elif cand["osc"]:
                if wb:                   # and no steady rhythm either
                    ph = getattr(self, "_ph", 0.0) + BODY_DT / (
                        cand["period"] * (1.0 + 0.5 * math.sin(0.9 * self.w.t)))
                    self._ph = ph
                else:
                    ph = (self.w.t - t0) / cand["period"]
                k = s * 1.571 * math.sin(TWO_PI * ph)
                v = (k * a[0], k * a[1], k * a[2])
            else:
                v = (s * a[0], s * a[1], s * a[2])
            if wb:                       # fidgeting: never truly still
                t = self.w.t
                v = (v[0] + wb * math.sin(TWO_PI * 1.3 * t),
                     v[1] + wb * math.sin(TWO_PI * 0.9 * t + 1.0),
                     v[2] + wb * math.sin(TWO_PI * 1.7 * t + 2.0))
            yield v

    def _warmth(self, since):
        """What the ear makes of the last stretch: ticks are short notes whose
        pitch IS the warmth; slow notes with no ticks mean 'yes, keep it'."""
        heard = self.w.heard(since)
        ticks = [(n[2] - 60) / 24.0 for n in heard if n[1] == 2]
        if ticks:                        # channel 2 is the fixed hint voice
            self.ever_ticked = True
            return max(0.0, min(1.0, sum(ticks) / len(ticks))), True
        if any(n[1] != 2 and n[3] < 2000 for n in heard):
            return 1.0, False            # no ticks but notes: on it / reward
        return None, False

    def _random_cand(self):
        r = self.rng
        return {"pose": r.choice(list(POSES)), "axis": r.choice("xyz"),
                "speed": r.choices(SPEEDS, self.p["speed_w"])[0],
                "osc": r.random() < 0.5,
                "period": r.choice(PERIODS)}

    def _mutate(self, c, slow_bias):
        r = self.rng
        c = dict(c)
        dim = r.choices(("pose", "axis", "speed", "osc", "period"),
                        (3, 2, 3, 1, 1))[0]
        if dim == "pose":
            c["pose"] = r.choice([p for p in POSES if p != c["pose"]])
        elif dim == "axis":
            c["axis"] = r.choice([a for a in "xyz" if a != c["axis"]])
        elif dim == "speed":
            if slow_bias and r.random() < 0.6:
                lower = [s for s, k in zip(SPEEDS, self.p["speed_w"])
                         if s < c["speed"] and k]
                c["speed"] = r.choice(lower) if lower else c["speed"]
            else:
                c["speed"] = r.choices(SPEEDS, self.p["speed_w"])[0]
        elif dim == "osc":
            c["osc"] = not c["osc"]
        else:
            c["period"] = r.choice(PERIODS)
        return c

    # -- one hold -----------------------------------------------------------
    def hold(self):
        w, r = self.w, self.rng
        t0 = w.t
        self.found_at = None
        self.ever_ticked = False
        rep = self.report = {"tries": 0, "best_w": 0.0, "gave_up": False,
                             "free_play": False, "finds": 0}
        w.in_hand = True
        # the pick-up: a brisk flip, as in every trace of 2026-12-08
        yield from self._move({"axis": "x", "speed": 150, "osc": False,
                               "period": 1.0}, 1.5)
        if self.kind == "quitter":
            yield from self._move(self._random_cand(), 3.0)
            end = t0 + r.uniform(12, 18)
            while w.t < end:
                c = self._random_cand()
                yield from self._goto(POSES[c["pose"]])
                yield from self._move(c, 3.0)
            yield from self._put_down()
            return

        best, best_w, stale = None, -1.0, 0
        cand = {"pose": "Z+", "axis": "x", "speed": 0, "osc": False,
                "period": 1.0}
        while True:
            t_try = w.t
            yield from self._goto(POSES[cand["pose"]])
            yield from self._move(cand, 3.0)
            wv, ticking = self._warmth(w.t - 1.5)
            rep["tries"] += 1
            # 'on it': the slow notes climb — keep doing exactly this
            hold_on = 0
            while wv == 1.0 and not ticking and hold_on < 3 \
                    and self.found_at is None:
                yield from self._move(cand, 1.5)
                wv, ticking = self._warmth(w.t - 1.5)
                hold_on += 1
            if self.found_at is not None:
                rep["finds"] += 1
                # stays ~5 s after a find (4 of 4 in the real session), unless
                # the ticks start again and curiosity wins half the time
                yield from self._move(cand, r.uniform(3.0, 5.0))
                again, ticking = self._warmth(w.t - 1.5)
                if ticking and r.random() < 0.5 and w.t - t0 < 150:
                    self.found_at = None
                    best, best_w, stale = None, -1.0, 0
                    cand = self._random_cand()
                    continue
                break
            if not self.ever_ticked and w.t - t0 > 8.0:
                rep["free_play"] = True      # nothing to hunt: just play
                end = w.t + r.uniform(8, 20)
                while w.t < end:
                    c = self._random_cand()
                    yield from self._goto(POSES[c["pose"]])
                    yield from self._move(c, 2.0)
                break
            wv = wv or 0.0
            if not self.p["follow"]:
                cand = self._random_cand()
            else:
                if wv > best_w + 0.03:
                    best, best_w, stale = cand, wv, 0
                else:
                    stale += 1
                rep["best_w"] = max(rep["best_w"], wv)
                # mostly refine what sounds best; sometimes tumble afresh
                if best is None or r.random() < (0.12 if best_w > 0.6 else 0.3):
                    cand = self._random_cand()
                else:
                    cand = self._mutate(best, slow_bias=(self.p["slow"]
                                                         and best_w >= 0.7
                                                         and stale >= 3))
            # patience: ~45 s when cold, ~2 min when it sounds close
            limit = self.p["cold"] if best_w < 0.5 else self.p["warm"]
            if w.t - t0 > limit:
                rep["gave_up"] = True
                break
            del t_try
        yield from self._put_down()

    def _put_down(self):
        # this person stands it on its end about half the time
        yield from self._goto(FACES["Y+"] if self.rng.random() < 0.5
                              else FACES["Z+"], speed=120.0)
        yield from self._move({"axis": "x", "speed": 0, "osc": False,
                               "period": 1.0}, 0.4)
        self.w.in_hand = False


# ── the body the instinct lives in ─────────────────────────────────────────
class RoundOver(Exception):
    pass


class Gym:
    def __init__(self, args, creature_dir):
        self.args = args
        self.world = World(args.seed)
        self.person = Person(self.world, args.person, random.Random(args.seed + 1))
        sys.path.insert(0, os.path.join(creature_dir, "lib"))
        import calc as calc_mod
        import rest as rest_mod
        self.Calc, self.rest_mod = calc_mod.Calc, rest_mod
        self.rest = rest_mod.Rest()
        self.mem = {}
        self.iv = 1
        self.driver = None               # the person's current generator
        self.pickup_at = None
        self.round_done_at = None
        self.paused = asyncio.Event()
        self.paused.set()
        self.out = []                    # typed lines of this round
        self.t_epoch = real_time.time()
        self.round_finds = []
        self.wall0 = real_time.time()

    # -- what the instinct sees --------------------------------------------
    def now(self):
        return self.t_epoch + self.world.t

    def send(self, msg):
        line = typed(msg)
        self.out.append(line)
        m = re.search(r"OUTCOME .*?found", line)
        if m and "not found" not in line:
            self.person.found_at = self.world.t
            self.round_finds.append(line)
        self.emit(line)

    def emit(self, line):
        if line.startswith("STAT:"):
            self.loop.add_stat(line)
        else:
            self.loop.add_message(line)
        if self.args.verbose:
            print("   {:7.1f}s {}".format(self.world.t, line[:150]))

    def env(self):
        gym, world = self, self.world

        class FakeTime:
            @staticmethod
            def ticks_ms():
                return int(world.t * 1000)

            @staticmethod
            def ticks_diff(a, b):
                return a - b

            @staticmethod
            def ticks_add(a, b):
                return a + b

            @staticmethod
            def time():
                return gym.now()

            @staticmethod
            def localtime(*_):
                lt = real_time.localtime(gym.now())
                return tuple(lt[:8])

        class FakeAsyncio:
            CancelledError = asyncio.CancelledError

            @staticmethod
            async def sleep_ms(ms):
                steps = max(1, int(round(ms / 1000.0 / BODY_DT)))
                for _ in range(steps):
                    gym.body_tick()
                gym.wall0 = real_time.time()
                await asyncio.sleep(0)
                if not gym.paused.is_set():
                    await gym.paused.wait()

            @staticmethod
            async def sleep(s):
                await FakeAsyncio.sleep_ms(s * 1000)

            @staticmethod
            def create_task(coro):
                return asyncio.get_event_loop().create_task(coro)

        class Imu:
            @staticmethod
            def getAccel():
                return world.accel()

            @staticmethod
            def getGyro():
                return world.w

        class Synth:
            def note(self, ch, n, ms=200, vel=80):
                world.notes.append((world.t, ch, n, ms, vel))
                if world.on_note:
                    world.on_note(ch, n, ms, vel)

            def note_on(self, ch, n, vel=80):
                world.notes.append((world.t, ch, n, 9999, vel))

            def __getattr__(self, name):
                return lambda *a, **k: None

        return {"send": self.send,
                "reflect": lambda r: self.send("REFLECTION: " + str(r)),
                "asyncio": FakeAsyncio, "time": FakeTime, "math": math,
                "M5": None, "Imu": Imu, "Synth": Synth(), "mem": self.mem,
                "IV": self.iv, "Calc": self.Calc}

    # -- one 10 ms tick of body, person and episode frame --------------------
    def body_tick(self):
        w = self.world
        if real_time.time() - self.wall0 > WALL_LIMIT_S:
            raise RuntimeError("the loop did not yield for {}s (hung)".format(
                WALL_LIMIT_S))
        cmd = (0.0, 0.0, 0.0)
        if self.driver is None and self.pickup_at is not None \
                and w.t >= self.pickup_at:
            self.driver = self.person.hold()
            self.pickup_at = None
        if self.driver is not None:
            try:
                cmd = next(self.driver)
            except StopIteration:
                self.driver = None
        w.step(cmd, BODY_DT)
        if len(w.notes) > 4000:
            del w.notes[:2000]
        ev = self.rest.update(w.accel(), w.w, w.t)
        if ev is not None:
            if ev[0] == "handled":
                self.emit("EPISODE: picked up")
            elif ev[0] == "bump":
                self.emit("EPISODE: a bump — {:.0f}s, back at rest".format(ev[2]))
                self.emit("STAT: bump dur={} v={}".format(ev[2], self.iv))
                self.round_done_at = w.t + 2.0
            else:
                ep = ev[2]
                self.emit("EPISODE: #{} ends — {:.0f}s handled, now at rest on "
                          "{}".format(ep["n"], ep["dur_s"], ep.get("face", "?")))
                self.emit("STAT: episode " + " ".join(
                    "{}={}".format(k, v) for k, v in ep.items()))
                self.round_done_at = w.t + 2.0
        if self.round_done_at is not None and w.t >= self.round_done_at \
                and self.driver is None:
            self.round_done_at = None
            self.paused.clear()          # the instinct waits here for the soul

    # -- the session ---------------------------------------------------------
    async def run(self):
        args = self.args
        creature = Creature(self.creature_path)
        if args.instinct:
            with open(args.instinct) as f:
                creature.seed_instinct = f.read()
        if args.llm == "none":
            llm, info, cap = None, {"llm": None, "model": "none"}, 0
        else:
            llm, info = load_llm(args.llm)
            cap = None
        pending = {}

        async def deploy(code, iv):
            pending["code"], pending["iv"] = code, iv

        self.loop = ReflectionLoop(creature, llm, llm_info=info,
                                   provenance="gym:" + args.person,
                                   on_instinct_deploy=deploy,
                                   max_reflections=cap, journal_triggers=False,
                                   now=self.now)
        self.iv = self.loop.instinct_version
        code = self.loop.current_instinct
        rows = []
        print("gym: {} | person={} | llm={} | {} rounds | session {}".format(
            creature.name, args.person, info.get("model"), args.rounds,
            self.loop.session_id))
        task = None
        for rnd in range(1, args.rounds + 1):
            crash = None
            if task is None:
                env = self.env()
                try:
                    exec(code, env)
                    task = asyncio.get_event_loop().create_task(env["run"]())
                except Exception:
                    crash = traceback.format_exc(limit=3)
            self.out, self.round_finds = [], []
            self.person.report = {}
            t_round = self.world.t
            # the person comes 50-70 s after the last put-down: one call first
            self.pickup_at = self.world.t + self.person.rng.uniform(50, 70)
            self.wall0 = real_time.time()
            self.paused.set()
            if crash is None:
                while self.paused.is_set() and not task.done():
                    await asyncio.sleep(0)
                    if self.world.t - t_round > 420:      # nothing happened
                        break
                if task.done():
                    e = task.exception() if not task.cancelled() else None
                    crash = "".join(traceback.format_exception(
                        type(e), e, e.__traceback__, limit=-3)) if e else \
                        "run() returned"
                    task = None
            if crash is not None:
                self.driver, self.world.in_hand = None, False
                self.loop.add_crash("CRASH:" + crash.strip().splitlines()[-1])
            rep = self.person.report
            secret = next((l.split("ACTION", 1)[1].strip() for l in self.out
                           if "INTENT secret" in l), "-")
            hold = next((l for l in self.out if "HOLD #" in l), "")
            dur = re.search(r"HOLD #\d+: (\d+)s", hold)
            found = [re.search(r"found after (\d+)s", l) for l in self.round_finds]
            row = [rnd, self.iv, dur.group(1) if dur else "-",
                   ",".join(m.group(1) for m in found if m) or
                   ("free" if rep.get("free_play") else
                    "gave-up" if rep.get("gave_up") else
                    "CRASH" if crash else "-"),
                   "{:.2f}".format(rep.get("best_w", 0.0)), rep.get("tries", 0),
                   secret[:90]]
            rows.append(row)
            print("r{:<3} v{:<3} hold {:>4}s  found {:<10} best_w {}  tries {:<3} {}"
                  .format(*row), flush=True)
            # the soul is summoned when the episode ends
            if cap != 0:
                self.loop.add_reflect_request(
                    "episode ended" if crash is None else "crashed")
                if self.loop.needs_reflection():
                    await self.loop.reflect()
            if "code" in pending:
                code, new_iv = pending.pop("code"), pending.pop("iv")
                if task is not None:
                    task.cancel()
                    try:
                        await task
                    except (asyncio.CancelledError, Exception):
                        pass
                    task = None
                self.emit("SWAP: v{} -> v{} live, at rest".format(self.iv, new_iv))
                self.iv = new_iv
            elif crash is not None:
                task = None              # run the same code again next round
        if task is not None:
            task.cancel()
        out_dir = os.path.dirname(creature.logs_dir)
        with open(os.path.join(out_dir, "summary.tsv"), "a") as f:
            f.write("# session {} person={} llm={}\n".format(
                self.loop.session_id, args.person, info.get("model")))
            for r in rows:
                f.write("\t".join(str(x) for x in r) + "\n")
        u = self.loop.session_usage
        print("done: {} reflections, {} in / {} out tokens".format(
            u["reflections"], u["input_tokens_total"]
            + u.get("cache_read_input_tokens_total", 0), u["output_tokens_total"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("creature")
    ap.add_argument("--llm", default="none")
    ap.add_argument("--person", default="follower",
                    choices=sorted(PROFILES))
    ap.add_argument("--rounds", type=int, default=10)
    ap.add_argument("--label", default=None)
    ap.add_argument("--instinct", default=None)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    src = os.path.abspath(args.creature)
    label = args.label or "{}-{}-{}".format(os.path.basename(src), args.llm,
                                            args.person)
    dst = os.path.join(ROOT, "sim_out", "gym", label)
    os.makedirs(dst, exist_ok=True)
    for name in ("character.md", "embodiment.md", "seed_experience.md",
                 "seed_instinct.py", "creature.toml"):
        shutil.copyfile(os.path.realpath(os.path.join(src, name)),
                        os.path.join(dst, name))
    gym = Gym(args, os.path.realpath(src))
    gym.creature_path = dst
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(
        RuntimeError("wall-clock limit")))
    asyncio.run(gym.run())


if __name__ == "__main__":
    main()
