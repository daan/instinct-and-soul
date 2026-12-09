"""rest.py — the EXPERIMENT'S frame: when an episode begins and ends.

This is not a sense offered to the creature. It belongs to the runtime and
its numbers to the firmware: it defines the episode (the unit of the pebble
experiments), gates instinct swaps to land only at rest, and measures every
episode the SAME way in every condition and version, for the experimenter
(the STAT: line). The creature builds its own sense of being handled, with
its own numbers, from the same raw IMU — and the two may disagree.

    handled  slow |gyro| above HANDLED_DPS, or tremor above TREMOR_HAND
             while the tilt has moved MOVED_DEG from where it lay,
             held HANDLED_HOLD_S. (Tremor alone is not enough: typing on
             the desk shivers it too, and logged false 20 s episodes.)
    rest     no tremor (below TREMOR_TABLE), slow |gyro| below REST_DPS,
             |accel| within REST_G of 1 g, lying on a face (within
             FLAT_DEG), all held REST_HOLD_S
    bump     a handling shorter than MIN_EPISODE_S: not an episode

Tremor is what tells a hand held very still from a table, so rest cannot be
confirmed in a hand. It needs >= 50 Hz sampling: update() at ~100 Hz.

Boundaries are back-dated to where each crossing BEGAN, and the stretch of
lying still while rest is being confirmed is not counted into the episode.

Pure Python: CPython-testable (smoke_pebble.py). Numbers are first guesses
(table ~0.3 dps slow, tremor ~1 dps) — calibrate with the tuner's `restcheck`.
"""

import math
from calc import Tremor

TREMOR_TABLE = 0.5    # dps RMS: below this no living hand is touching (bench 2026-12-03: table noise up to 0.41)
TREMOR_HAND = 0.8     # dps RMS: above this, a hand (still hands read 1.1+)
REST_DPS = 1.5        # slow |gyro| under this can be a table...
REST_G = 0.06         # ...with |a| this close to 1 g...
FLAT_DEG = 35.0       # ...lying on a face (a USB/synth cable props it ~22deg)...
REST_HOLD_S = 4.0     # ...for this long: put down
HANDLED_DPS = 3.0     # slow |gyro| over this (or tremor over TREMOR_HAND)...
HANDLED_HOLD_S = 0.5  # ...for this long: picked up
MOVED_DEG = 3.0       # ...and only once the tilt has left its resting pose
MIN_EPISODE_S = 8.0   # shorter handling is a bump
ACT_TAU_S = 0.5       # slow-|gyro| smoothing
GRAV_TAU_S = 0.3      # gravity smoothing for the face statistics
JOLT_G = 1.0          # |a - 1g| above this: a knock, a drop, a toss
JOLT_GAP_S = 0.3


def face_of(a):
    """("Z+", off_deg): the nearest face and how far from it."""
    i = 0
    if abs(a[1]) > abs(a[i]):
        i = 1
    if abs(a[2]) > abs(a[i]):
        i = 2
    n = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]) or 1.0
    off = math.degrees(math.acos(max(-1.0, min(1.0, abs(a[i]) / n))))
    return "XYZ"[i] + ("+" if a[i] > 0 else "-"), off


def _new_stats():
    return {"t": 0.0, "act": 0.0, "peak": 0.0, "trem": 0.0, "jolts": 0,
            "level": 0.0, "faces": {}}


def _merge(into, s):
    into["t"] += s["t"]
    into["act"] += s["act"]
    into["trem"] += s["trem"]
    into["level"] += s["level"]
    into["jolts"] += s["jolts"]
    into["peak"] = max(into["peak"], s["peak"])
    for f, v in s["faces"].items():
        into["faces"][f] = into["faces"].get(f, 0.0) + v


class Rest:
    def __init__(self):
        self.still = True          # boot assumption: lying on the table
        self.since = None
        self.act = None            # slow |gyro|, dps
        self.tremor = 0.0          # dps RMS
        self.face = None
        self.episodes = 0          # completed episodes (bumps excluded)
        self.last = None
        self._trem = Tremor()
        self._grav = None
        self._rest_grav = None     # smoothed gravity when it was last laid down
        self._cand = None
        self._t = None
        self._ep = None            # stats of the episode in progress
        self._tail = None          # stats accrued while rest is unconfirmed
        self._jolt_t = -1e9

    def _accrue(self, s, dt, a, now):
        s["t"] += dt
        s["act"] += self.act * dt
        s["trem"] += self.tremor * dt
        if self.act > s["peak"]:
            s["peak"] = self.act
        f, off = face_of(self._grav)
        s["faces"][f] = s["faces"].get(f, 0.0) + dt
        if off < FLAT_DEG:
            s["level"] += dt
        am = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
        if abs(am - 1.0) > JOLT_G and now - self._jolt_t > JOLT_GAP_S:
            s["jolts"] += 1
            self._jolt_t = now

    def _moved(self):
        """Degrees between the smoothed gravity now and where it lay."""
        a, b = self._grav, self._rest_grav
        na = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]) or 1.0
        nb = math.sqrt(b[0] * b[0] + b[1] * b[1] + b[2] * b[2]) or 1.0
        c = (a[0] * b[0] + a[1] * b[1] + a[2] * b[2]) / (na * nb)
        return math.degrees(math.acos(max(-1.0, min(1.0, c))))

    def update(self, a, g, now):
        """One accel (g) / gyro (dps) sample at body time `now` (s). Returns
        None, ("handled", t_begin), ("rest", t_end, episode) or
        ("bump", t_end, dur_s)."""
        gm = math.sqrt(g[0] * g[0] + g[1] * g[1] + g[2] * g[2])
        self.tremor = self._trem.update(g, now)
        if self._t is None:
            self.act, self._t, self.since = gm, now, now
            self._grav = list(a)
            self._rest_grav = list(a)
            self.face = face_of(a)[0]
            return None
        dt = max(0.0, now - self._t)
        self._t = now
        self.act += min(1.0, dt / ACT_TAU_S) * (gm - self.act)
        k = min(1.0, dt / GRAV_TAU_S)
        for i in range(3):
            self._grav[i] += k * (a[i] - self._grav[i])

        if self.still:
            # a knock on the desk turns it and shivers it too, but leaves it
            # where it lay: a pick-up must also tilt it (2026-12-05)
            if (self.act > HANDLED_DPS or self.tremor > TREMOR_HAND) \
                    and self._moved() > MOVED_DEG:
                if self._cand is None:
                    self._cand = now
                elif now - self._cand >= HANDLED_HOLD_S:
                    self.still, self.since, self._cand = False, self._cand, None
                    self._ep, self._tail = _new_stats(), None
                    return ("handled", self.since)
            else:
                self._cand = None
            return None

        f, off = face_of(a)
        am = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
        quiet = (self.tremor < TREMOR_TABLE and self.act < REST_DPS
                 and abs(am - 1.0) < REST_G and off < FLAT_DEG)
        if not quiet:
            if self._tail is not None:          # it was not rest after all
                _merge(self._ep, self._tail)
                self._tail = None
            self._cand = None
            self._accrue(self._ep, dt, a, now)
            return None
        if self._cand is None:
            self._cand, self._tail = now, _new_stats()
        self._accrue(self._tail, dt, a, now)
        if now - self._cand < REST_HOLD_S:
            return None

        began, ended = self.since, self._cand
        self.still, self.since, self._cand = True, ended, None
        self._rest_grav = list(self._grav)
        self.face = f
        dur = round(ended - began, 1)
        s, self._ep, self._tail = self._ep, None, None
        if dur < MIN_EPISODE_S:
            return ("bump", ended, dur)
        self.episodes += 1
        t = s["t"] or 1e-9
        faces = sorted(s["faces"].items(), key=lambda kv: -kv[1])
        self.last = {"n": self.episodes, "began": began, "ended": ended,
                     "dur_s": dur, "face": f,
                     "act_mean": round(s["act"] / t, 1),
                     "act_peak": round(s["peak"]),
                     "tremor": round(s["trem"] / t, 2),
                     "jolts": s["jolts"], "level_s": round(s["level"], 1),
                     "faces": ",".join("{}:{:.0f}".format(k, v) for k, v in faces)}
        return ("rest", ended, self.last)
