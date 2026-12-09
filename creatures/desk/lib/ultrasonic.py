"""
ultrasonic.py — the M5 Unit Ultrasonic IO (RCWL-9620 in trigger/echo mode)
on Grove Port B: TRIG on G9 (white), ECHO on G8 (yellow). (Port A until
2026-09-28 — TRIG G2, ECHO G1 — swapped with the PIR when the box went
into its Lego fixture, where the wires lie better this way round;
tools/sense_viz.py runs the same layout.)

This is the IO unit, not the I2C one, established on the board on
2026-09-23: its ECHO line idles driven LOW, which made an I2C scan of
its port acknowledge every address and every read return zeros — the old
driver's "found at 0x57, no echo". What the unit actually does:

    trigger      a 10 us high pulse on TRIG
    41.3 ms      later (fixed, measured to +-0.05 ms) ECHO goes high
    width        of that pulse is the round trip: mm = us * 0.343 / 2
                 (11.2 ms = 1.9 m; 4.5 m would be 26 ms)
    nothing      within range: a fixed 46.9 ms pulse (8.0 m), the unit's
                 own "no return" — also what a surface the ping slid off
                 looks like

HOW IT IS READ, AND WHY. The pulse is timed with machine.time_pulse_us,
which blocks but is exact. A pin interrupt was tried first: this
firmware's Pin.irq is the scheduled kind (no hard=True) and its callback
only runs when the VM is sleeping, so beside a busy asyncio task the
rising edge was stamped up to 20 ms late. So the pump does ping(),
sleeps READ_AT_MS (short of the 41 ms start delay), then read(), which
blocks only for the rest of the delay plus the pulse: ~12 ms with
someone at the desk, ~38 ms (the timeout) for the no-return sentinel.
If the sleep overran and the echo is already high, read() does not
time the remainder and call it a distance (that would invent a short
one — a person who is not there): the rise was at START_US exactly, so
it times the rest and adds what it missed, and counts the ping as
`late`. If the line is already low again past the rise, the pulse was
short and is gone: None, why "late", and the pump tries again 200 ms
on. Exact, or nothing.

The unit also needs its line quiet before the next trigger — a ping
sent while the previous pulse is still high is swallowed — so ping()
refuses while ECHO is high (why "busy").

Ranges 20-4500 mm by the datasheet. What comes back outside that is not a
distance, it is the sensor failing to hear an echo — read() collapses it
to 0, this body's one representation of "nothing there". None is a
different thing: no reading this ping (late, or no pulse at all —
unplugged); .why says which.
"""

import time
from machine import Pin, time_pulse_us

TRIG = 9                # Port B, white
ECHO = 8                # Port B, yellow
MIN_MM = 20
MAX_MM = 4500
START_US = 41300        # trigger -> echo rises, measured (41.3 ms +- 0.05)
READ_AT_MS = 20         # sleep this long after ping(), then read(). Was 33,
                        # which left the wake 8 ms to arrive in before the
                        # rise; inside the full runtime (2026-09-30, its
                        # first day there) the wake came later than that on
                        # EVERY ping, so a person's short echo (1-6 ms) was
                        # always missed — "late", the stale reading stood —
                        # while the long no-return sentinel was always
                        # caught: the desk could only ever see nobody. 20
                        # gives the wake 21 ms; read() then blocks for what
                        # is left of the 41 ms plus the pulse.
PULSE_TIMEOUT_MS = 30   # 4.5 m is 26 ms; the 47 ms sentinel outlasts this
US_PER_MM = 2 / 0.343


class Unit:
    def __init__(self, trig=TRIG, echo=ECHO):
        self.trig = Pin(trig, Pin.OUT, value=0)
        # PULL_DOWN so an unplugged unit leaves the line quiet, not floating
        self.echo = Pin(echo, Pin.IN, Pin.PULL_DOWN)
        self._t0 = time.ticks_us()
        self.el_us = 0          # ping -> read() entry on the last ping, microseconds
        self.us = -1            # the last pulse width, or time_pulse_us's -1/-2
        self.why = "no pulse"   # ok / far / near / late / busy / no pulse
        self.late = 0           # pings read after the rise (recovered or lost)

    def ping(self):
        """Send the trigger. Call read() READ_AT_MS later. False if the
        line is still high from the last pulse (then do not read())."""
        if self.echo.value():
            self.why = "busy"
            return False
        self._t0 = time.ticks_us()
        self.trig.value(1)
        time.sleep_us(10)
        self.trig.value(0)
        return True

    def read(self):
        """mm; 0 for nothing in range (the unit's own no-return answer, or
        a reading past the limits); None for no reading — see .why.
        Blocks for the rest of the start delay plus the pulse, at most
        ~PULSE_TIMEOUT_MS + (START_US/1000 - READ_AT_MS)."""
        el = time.ticks_diff(time.ticks_us(), self._t0)
        self.el_us = el         # when the wake actually came: the pump keeps statistics
        if self.echo.value():
            # woke inside the pulse: it rose at START_US, time the rest
            self.late += 1
            rem = time_pulse_us(self.echo, 1, PULSE_TIMEOUT_MS * 1000)
            if rem == -1:
                self.us = -1
                self.why = "far"
                return 0
            us = el - START_US + max(rem, 0)
        elif el > START_US + 500:
            # past the rise and the line is low: a short pulse came and went
            self.late += 1
            self.us = -3
            self.why = "late"
            return None
        else:
            us = time_pulse_us(self.echo, 1, PULSE_TIMEOUT_MS * 1000)
            if us == -2:            # no pulse started: nobody on the line
                self.us = -2
                self.why = "no pulse"
                return None
            if us == -1:            # it outlasted the timeout: the sentinel
                self.us = -1
                self.why = "far"
                return 0
        self.us = us
        mm = us / US_PER_MM
        if mm > MAX_MM:
            self.why = "far"
            return 0
        if mm < MIN_MM:
            self.why = "near"
            return 0
        self.why = "ok"
        return mm

    def read_blocking(self):
        """ping(), the wait, read(), and the line quiet again afterwards:
        one call of up to ~100 ms for boot and the bench."""
        if not self.ping():
            time_pulse_us(self.echo, 1, 60000)      # let the old pulse end
            self.ping()
        time.sleep_ms(READ_AT_MS)
        mm = self.read()
        if self.echo.value():
            time_pulse_us(self.echo, 1, 60000)      # the sentinel's tail
        return mm

    def probe(self):
        """Is a unit answering? One blocking ping; True on any pulse."""
        self.read_blocking()
        return self.why != "no pulse"
