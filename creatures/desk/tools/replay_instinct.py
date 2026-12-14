"""
replay_instinct.py — run an instinct against RECORDED days, and score it.

HOST side (CPython + numpy). The body is simulated from the rows
tools/ground_truth.py recorded on the real desk:

    Thermal   thermal.csv, one frame a second — warm_px() honours
              set_delta() by recounting the raw frame
    Range     sense.csv mm, 5 a second
    Act       sense.csv act_mg (the 0.3 s peak), 5 a second
    Desk      sense.csv height_mm / move; busy() is the body's own rule
              (main.py: busy band, 3 s, 8/7 mg, 5 s quiet) on busy_mg when
              recorded, act_mg before that
    clock     the recorded host time — localtime() is the day as it was

and the instinct runs on it at virtual time, exactly as on the box (the
same env names). The world cannot be changed by a replay: move_to()
applies the body's rules (busy, limits) and, if accepted, is RECORDED as
an intended move — the desk itself keeps doing what it did that day. A
move the creature made that day shows as a move by someone else.

Scored against the ground truth of the same day:
  presence  the webcam's "desk" (present) vs "none"/"near" (away): every
            camera absence of >= --min-away s — did the instinct write a
            departure ("left") during it, and how late; departures written
            while the camera saw them at the desk (false); arrivals
  agreement the instinct's own present/away state second by second,
            against the camera
  moves     the moves it would have made, and whether the camera saw
            them at the desk at that moment
The instinct's state is read from its journal: a line whose text after
the clock starts with "left" ends a visit, one starting with "arrived" or
"back" begins one. New instincts should keep that convention.

    python tools/replay_instinct.py condition_3/seed_instinct.py
    python tools/replay_instinct.py <instinct.py> --days 20261210,20261211
    python tools/replay_instinct.py <instinct.py> --journal out.txt --from 12:00 --to 13:00

Run from creatures/desk (or give paths). Needs the day folders under
logs/gt/.
"""
import argparse
import asyncio as _aio
import bisect
import csv
import glob
import math
import os
import re
import sys
import time as _real_time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(DESK, "lib"))
from calc import Calc                                    # noqa: E402

GT = os.path.join(DESK, "logs", "gt")
BUSY_MG, BUSY_LOW_MG, BUSY_TAU_S, BUSY_QUIET_S = 8.0, 7.0, 3.0, 5.0     # main.py
HEIGHT_MIN_MM, HEIGHT_MAX_MM = 740, 1130


# ── the recorded day ───────────────────────────────────────────────────────

def _rows(paths):
    out = []
    for p in paths:
        if os.path.exists(p):
            out += list(csv.DictReader(open(p)))
    out.sort(key=lambda r: float(r["host_t"]))
    return out


def _f(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


class Day:
    def __init__(self, day):
        d = os.path.join(GT, day)
        self.name = day
        sen = _rows(sorted(glob.glob(os.path.join(d, "sense.csv.*.old"))) + [os.path.join(d, "sense.csv")])
        sen = [r for r in sen if r.get("why") != "reboot"]
        self.s_t = np.array([float(r["host_t"]) for r in sen])
        self.s_mm = [(_f(r["mm"])) for r in sen]
        self.s_act = np.array([_f(r.get("act_mg"), 0.0) for r in sen])
        bz = [_f(r.get("busy_mg")) for r in sen]
        self.s_busy = np.array([b if b is not None else a for b, a in zip(bz, self.s_act)])
        self.s_h = [_f(r["height_mm"]) for r in sen]
        self.s_move = [r["move"] for r in sen]
        th = _rows([os.path.join(d, "thermal.csv")])
        self.t_t = np.array([float(r["host_t"]) for r in th])
        self.t_med = np.array([float(r["med_c"]) for r in th])
        self.t_warm25 = np.array([int(r["warm25"]) for r in th])
        self.t_hex = [r["frame_hex"] for r in th]
        self._frames = {}
        lab = _rows([os.path.join(d, "labels.csv")])
        self.l_t = np.array([float(r["host_t"]) for r in lab])
        self.l_state = [r["state"] for r in lab]
        inp = _rows([os.path.join(d, "input.csv")])
        self.i_t = np.array([float(r["host_t"]) for r in inp])
        self.i_keys = np.array([int(r["keys"]) for r in inp])
        if not len(self.s_t) or not len(self.t_t):
            raise SystemExit("{}: no sense or thermal rows".format(day))
        self.t0 = max(self.s_t[0], self.t_t[0])
        self.t1 = min(self.s_t[-1], self.t_t[-1])

    def frame(self, i):
        f = self._frames.get(i)
        if f is None:
            f = np.frombuffer(bytes.fromhex(self.t_hex[i]), "<u2").astype(float) / 128 - 64
            if len(self._frames) > 64:
                self._frames.clear()
            self._frames[i] = f
        return f

    def camera(self, t):
        if not len(self.l_t):
            return "?"
        i = bisect.bisect_left(self.l_t, t)
        best = None
        for j in (i - 1, i):
            if 0 <= j < len(self.l_t) and (best is None or abs(self.l_t[j] - t) < abs(self.l_t[best] - t)):
                best = j
        return self.l_state[best] if abs(self.l_t[best] - t) < 2.0 else "?"


# ── the simulated body ─────────────────────────────────────────────────────

class World:
    def __init__(self, day):
        self.day = day
        self.t = day.t0
        self.si = 0                 # index into sense rows
        self.ti = 0                 # index into thermal rows
        self.delta = 2.5
        self.busy_ema = None
        self.busy_state = False
        self.quiet_since = None
        self.last_t = None
        self.refusal = None
        self.intended = []          # (t, from_mm, to_mm, accepted, why)
        self.result = None

    def advance(self, dt):
        self.t += dt
        while self.si + 1 < len(self.day.s_t) and self.day.s_t[self.si + 1] <= self.t:
            self.si += 1
            self._busy_step()
        while self.ti + 1 < len(self.day.t_t) and self.day.t_t[self.ti + 1] <= self.t:
            self.ti += 1

    def _busy_step(self):
        t = self.day.s_t[self.si]
        x = self.day.s_busy[self.si]
        if self.busy_ema is None:
            self.busy_ema, self.last_t = x, t
            return
        dt = min(1.0, max(0.0, t - self.last_t))
        self.last_t = t
        self.busy_ema += (x - self.busy_ema) * min(1.0, dt / BUSY_TAU_S)
        if self.busy_state and self.busy_ema < BUSY_LOW_MG:
            self.busy_state, self.quiet_since = False, t
        elif not self.busy_state and self.busy_ema > BUSY_MG:
            self.busy_state = True

    def too_busy(self):
        if self.busy_state:
            return True
        return self.quiet_since is not None and self.t - self.quiet_since < BUSY_QUIET_S

    def fresh(self, arr_t, i, max_age):
        return len(arr_t) and 0 <= i < len(arr_t) and self.t - arr_t[i] <= max_age


class _time:
    def __init__(self, w):
        self.w = w

    def ticks_ms(self):
        return int(self.w.t * 1000) % (1 << 30)

    def ticks_diff(self, a, b):
        d = (a - b) % (1 << 30)
        return d - (1 << 30) if d >= (1 << 29) else d

    def localtime(self, secs=None):
        lt = _real_time.localtime(self.w.t if secs is None else secs)
        return (lt.tm_year, lt.tm_mon, lt.tm_mday, lt.tm_hour, lt.tm_min, lt.tm_sec,
                lt.tm_wday, lt.tm_yday)

    def time(self):
        return int(self.w.t)


def make_env(w, journal):
    d = w.day

    def send(msg):
        journal.append((w.t, str(msg)))

    def reflect(reason):
        journal.append((w.t, "REFLECTION: " + str(reason)))

    class _asyncio:
        @staticmethod
        async def sleep_ms(ms):
            w.advance(ms / 1000.0)
            await _aio.sleep(0)

        @staticmethod
        async def sleep(s):
            w.advance(float(s))
            await _aio.sleep(0)

    class Act:
        def peak_mg(self):
            return float(d.s_act[w.si]) if w.fresh(d.s_t, w.si, 2.0) else None
        def rms_mg(self): return None
        def floor_mg(self): return None
        def rate_hz(self): return 400
        def age_ms(self): return int((w.t - d.s_t[w.si]) * 1000)
        def ok(self): return True

    class Range:
        def mm(self):
            return d.s_mm[w.si] if w.fresh(d.s_t, w.si, 2.0) else None
        def age_ms(self): return int((w.t - d.s_t[w.si]) * 1000)
        def why(self): return "ok"
        def ok(self): return True

    class Thermal:
        def _ok(self):
            return w.fresh(d.t_t, w.ti, 5.0)
        def warm_px(self):
            if not self._ok():
                return None
            if abs(w.delta - 2.5) < 1e-9:
                return int(d.t_warm25[w.ti])
            return int(((d.frame(w.ti) - d.t_med[w.ti]) > w.delta).sum())
        def max_excess_c(self):
            return float(d.frame(w.ti).max() - d.t_med[w.ti]) if self._ok() else None
        def centre(self):
            if not self._ok():
                return None
            f = d.frame(w.ti)
            idx = np.nonzero(f - d.t_med[w.ti] > w.delta)[0]
            if not len(idx):
                return None
            return (float((idx & 31).mean()), float((idx >> 5).mean()))
        def room_c(self): return float(d.t_med[w.ti]) if self._ok() else None
        def delta(self): return w.delta
        def set_delta(self, c): w.delta = float(c)
        def age_ms(self): return int((w.t - d.t_t[w.ti]) * 1000)
        def ok(self): return True

    class Pir:
        def high(self): return None
        def seen(self): return False
        def last_s(self): return None
        def per_min(self): return 0
        def ok(self): return False

    class Desk:
        def height_mm(self): return d.s_h[w.si]
        def speed_mms(self): return 0.0
        def moving(self): return d.s_move[w.si] in ("1", "2")
        def commanded(self): return False          # the replay cannot move the desk
        def target_mm(self): return None
        def connected(self): return True
        def kind(self): return "replay"
        def age_ms(self): return 0
        def busy(self): return w.too_busy()
        def busy_mg(self): return (float(d.s_busy[w.si]), w.busy_ema or 0.0)

        def move_to(self, mm):
            h = d.s_h[w.si]
            why = None
            if not (HEIGHT_MIN_MM <= mm <= HEIGHT_MAX_MM):
                why = "limit"
            elif w.too_busy():
                why = "busy"
            w.refusal = why
            w.intended.append((w.t, h, float(mm), why is None, why))
            journal.append((w.t, "REPLAY: move_to({:.0f}) {} — {}".format(
                mm, "would start" if why is None else "refused: " + why,
                "camera: " + d.camera(w.t))))
            return why is None

        def refusal(self): return w.refusal
        def stop(self): pass
        def result(self): return None

    class Touch:
        def pressed(self): return False
        def last_s(self): return None

    return {"send": send, "reflect": reflect, "asyncio": _asyncio, "time": _time(w),
            "math": math, "struct": __import__("struct"), "mem": {}, "IV": 1,
            "Act": Act(), "Range": Range(), "Thermal": Thermal(), "Pir": Pir(),
            "Desk": Desk(), "Touch": Touch(),
            "Calc": type("Calc", (), {"OneEuro": getattr(Calc, "OneEuro", None),
                                      "Running": Calc.Running, "Onset": getattr(Calc, "Onset", None),
                                      "Ring": Calc.Ring, "Gate": Calc.Gate, "Ema": Calc.Ema})}


async def run_day(code, day, t_from=None, t_to=None):
    w = World(day)
    if t_from:
        w.advance(max(0.0, t_from - w.t))
    journal = []
    env = make_env(w, journal)
    exec(code, env)
    task = _aio.create_task(env["run"]())
    end = min(day.t1, t_to) if t_to else day.t1
    while w.t < end and not task.done():
        await _aio.sleep(0)
    crashed = None
    if task.done() and task.exception():
        crashed = repr(task.exception())
    task.cancel()
    try:
        await task
    except BaseException:
        pass
    return w, journal, crashed


# ── scoring ────────────────────────────────────────────────────────────────

EV = re.compile(r"^(?:\S+ )?(left|arrived|back)\b")


def visits_from_journal(journal):
    """(t, 'left'|'arrived') from the instinct's own lines."""
    out = []
    for t, line in journal:
        text = line[5:] if line.startswith("LOG: ") else line
        text = re.sub(r"^\d\d:\d\d(–\d\d:\d\d)? +", "", text)
        # "left …", "arrived …", or the person named first: "my person left …"
        m = re.match(r"(?:[a-z]+ ){0,2}?(left|arrived|back)\b", text.lstrip())
        if m:
            out.append((t, "left" if m.group(1) == "left" else "arrived"))
    return out


def camera_runs(day, t0, t1):
    """Runs of camera present/away, small flickers (< 8 s) merged."""
    runs = []
    t = t0
    while t < t1:
        s = day.camera(t)
        if s != "?":
            here = s == "desk"
            if runs and runs[-1][0] == here and t - runs[-1][2] < 8:
                runs[-1][2] = t
            else:
                runs.append([here, t, t])
        t += 1.0
    return runs


def score(day, w, journal, t0, t1, min_away):
    ev = visits_from_journal(journal)
    runs = camera_runs(day, t0, t1)
    hh = lambda t: _real_time.strftime("%H:%M:%S", _real_time.localtime(t))
    lefts = [t for t, k in ev if k == "left"]
    out = []
    # an absence the recording begins with is not a departure anyone could see
    absences = [(a, b) for here, a, b in runs if not here and b - a >= min_away and a > t0 + 10]
    caught = 0
    rows = []
    for a, b in absences:
        hit = [t for t in lefts if a - 60 <= t <= b + 30]     # the camera and the instinct may differ by a minute
        if hit:
            caught += 1
        rows.append("    {}–{} away {:>4.0f}s  {}".format(
            hh(a), hh(b), b - a,
            "left at +{:.0f}s".format(hit[0] - a) if hit else "MISSED"))
    false_left = [t for t in lefts
                  if all(day.camera(t + k) == "desk" for k in (0, 20, 40, 60))]
    # second-by-second agreement of the instinct's own state with the camera
    c0 = next((day.camera(t0 + i) for i in range(60) if day.camera(t0 + i) in ("desk", "none", "near")), None)
    state = None if c0 is None else c0 == "desk"   # before its first edge: what the camera saw
    k, agree, n = 0, 0, 0
    ev_sorted = sorted(ev)
    t = t0
    while t < t1:
        while k < len(ev_sorted) and ev_sorted[k][0] <= t:
            state = ev_sorted[k][1] == "arrived"
            k += 1
        c = day.camera(t)
        if state is not None and c in ("desk", "none"):
            n += 1
            agree += (state == (c == "desk"))
        t += 1.0
    out.append("  camera absences >= {:.0f}s: {} — written as a departure: {} ({:.0f}%)".format(
        min_away, len(absences), caught, 100.0 * caught / len(absences) if absences else 0))
    out += rows
    out.append("  departures written while the camera saw them at the desk: {}{}".format(
        len(false_left), "  (" + ", ".join(hh(t) for t in false_left[:8]) + ")" if false_left else ""))
    out.append("  its own present/away state agrees with the camera: {:.1f}% of {} s".format(
        100.0 * agree / n if n else 0, n))
    if w.intended:
        out.append("  moves it would have made:")
        for t, h, mm, ok, why in w.intended:
            out.append("    {} {} → {:.0f} {} | camera: {}".format(
                hh(t), "?" if h is None else "{:.0f}".format(h), mm,
                "would start" if ok else "refused (" + why + ")", day.camera(t)))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("instinct", help="an instinct file (async def run())")
    ap.add_argument("--days", default=None, help="comma-separated YYYYMMDD (default: every day with thermal.csv)")
    ap.add_argument("--from", dest="t_from", default=None, help="HH:MM to start each day")
    ap.add_argument("--to", dest="t_to", default=None, help="HH:MM to stop each day")
    ap.add_argument("--min-away", type=float, default=60.0, help="shortest camera absence to score, s")
    ap.add_argument("--journal", default=None, help="write the instinct's journal here (all days)")
    a = ap.parse_args()
    code = open(a.instinct).read()
    days = a.days.split(",") if a.days else sorted(
        os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(GT, "*", "thermal.csv")))
    jf = open(a.journal, "w") if a.journal else None
    print("replaying {} on {}".format(a.instinct, ", ".join(days)))
    for name in days:
        day = Day(name)
        def hm(s):
            if not s:
                return None
            h, m = map(int, s.split(":"))
            lt = _real_time.localtime(day.t0)
            return _real_time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, m, 0, 0, 0, -1))
        t_from, t_to = hm(a.t_from), hm(a.t_to)
        c0 = _real_time.time()
        w, journal, crashed = _aio.run(run_day(code, day, t_from, t_to))
        t0 = max(day.t0, t_from or day.t0)
        t1 = min(day.t1, t_to or day.t1)
        print("\n== {} {}–{} ({} journal lines, {:.0f}s to replay){}".format(
            name, _real_time.strftime("%H:%M", _real_time.localtime(t0)),
            _real_time.strftime("%H:%M", _real_time.localtime(t1)), len(journal),
            _real_time.time() - c0, "  CRASHED: " + crashed if crashed else ""))
        for line in score(day, w, journal, t0, t1, a.min_away):
            print(line)
        if jf:
            jf.write("== {}\n".format(name))
            for t, line in journal:
                jf.write("{}  {}\n".format(_real_time.strftime("%H:%M:%S", _real_time.localtime(t)), line))
    if jf:
        jf.close()
        print("\njournal: {}".format(a.journal))


if __name__ == "__main__":
    main()
