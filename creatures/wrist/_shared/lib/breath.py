"""
breath.py — stage 1 breathing: from the heart's own sway (RSA).

Breathing in quickens the heart (RR shortens), breathing out slows it.
Fed one RR per beat, this follows that sway and reports a breathing
period. Crude on purpose — stage 2 is the H10's chest accelerometer.

    b = Breath()
    b.push(rr_ms, t_ms)
    b.per_min      -> breaths/min or None (needs ~3 breaths)
    b.phase        -> "in" | "out" | None   (RR shortening = in)
    b.sway_ms      -> how deep the sway is (small = estimate is weak)

Numbers are first guesses; check them against a session where you count
your own breaths.
"""

FAST_S = 0.8        # smooths beat-to-beat noise
SLOW_S = 20.0       # the baseline the sway is measured against
AMP_S = 15.0        # how fast the typical sway depth adapts
HYST = 0.25         # crossing threshold, fraction of typical sway
MIN_HYST_MS = 3.0
MIN_S, MAX_S = 2.0, 20.0     # plausible breath periods


def _alpha(dt, tau):
    return 1.0 if tau <= 0 else min(1.0, dt / tau)


class Breath:
    def __init__(self):
        self.fast = self.slow = None
        self.amp = 10.0
        self.t = None
        self.state = 0              # +1 above (out), -1 below (in)
        self.last_up = None
        self.periods = []
        self.per_min = None
        self.phase = None
        self.sway_ms = 0.0
        self.prev_d = 0.0
        self.prev_dd = 0.0

    def push(self, rr, t_ms):
        t = t_ms / 1000.0
        if rr < 250 or rr > 2000:   # artefact / missed beat
            return
        if self.fast is None:
            self.fast = self.slow = float(rr)
            self.t = t
            return
        dt = max(0.05, t - self.t)
        self.t = t
        self.fast += (rr - self.fast) * _alpha(dt, FAST_S)
        self.slow += (rr - self.slow) * _alpha(dt, SLOW_S)
        d = self.fast - self.slow
        self.amp += (abs(d) - self.amp) * _alpha(dt, AMP_S)
        self.sway_ms = self.amp
        self.phase = "in" if d < self.prev_d else "out"
        self.prev_dd = self.prev_d
        self.prev_d = d
        h = max(MIN_HYST_MS, HYST * self.amp)
        if self.state <= 0 and d > h:
            self.state = 1                  # RR lengthening past baseline
            # when, between the last beat and this one, d crossed zero
            pd, tc = self.prev_dd, t
            if d != pd:
                tc = t - dt * max(0.0, min(1.0, d / (d - pd)))
            if self.last_up is not None:
                p = tc - self.last_up
                if MIN_S <= p <= MAX_S:
                    self.periods = (self.periods + [p])[-5:]
                    if len(self.periods) >= 3:
                        s = sorted(self.periods)
                        self.per_min = 60.0 / s[len(s) // 2]
            self.last_up = tc
        elif self.state >= 0 and d < -h:
            self.state = -1
        if self.last_up is not None and t - self.last_up > 2 * MAX_S:
            self.per_min = None             # lost it
            self.periods = []
