"""
haptic.py — the wrist's voice: a DRV2605L driving an LRA (Pimoroni Haptic Buzz).

Wiring on the M5StickS3: SDA = G1, SCL = G2 (NOT the Grove port), addr 0x5A.
Bench-verified 2026-11-17: device id 7, LRA auto-calibration OK, resonance
~165-195 Hz (read back from LRA_PERIOD while playing).

Two ways to make a sensation — mechanisms only, no meanings:

  play(*steps)      the chip's own library (ROM 6, LRA): up to 8 steps, each an
                    effect id (1..123) or wait(ms); the chip plays it alone
  async env(points) real-time amplitude (RTP): a piecewise-linear envelope
                    [(ms, level 0..1), ...] streamed in 10 ms steps — swells,
                    breaths, beats at any tempo

Calibration is lost at power-off, so begin() recalibrates every boot (<1 s).
"""
import time

ADDR = 0x5A

# registers
_STATUS, _MODE, _RTP, _LIB, _SEQ, _GO = 0x00, 0x01, 0x02, 0x03, 0x04, 0x0C
_RATED, _CLAMP, _FEEDBACK, _CTRL3, _PERIOD = 0x16, 0x17, 0x1A, 0x1D, 0x22

# modes
M_INTERNAL, M_RTP, M_CAL, M_STANDBY = 0x00, 0x05, 0x07, 0x40

STEP_MS = 10          # RTP envelope resolution
FLOOR = 0.12          # below ~this an LRA in RTP is barely felt (first guess)


def wait(ms):
    """A pause inside a library sequence (10 ms units, max 1270 ms)."""
    return 0x80 | max(1, min(127, int(ms) // 10))


class Haptic:
    def __init__(self, i2c, addr=ADDR):
        self.i2c, self.addr = i2c, addr
        self.ok = False
        self.hz = None
        self._level = 0.0

    # ── low level ──────────────────────────────────────────────────────
    def _w(self, reg, val):
        self.i2c.writeto_mem(self.addr, reg, bytes([val & 0xFF]))

    def _r(self, reg):
        return self.i2c.readfrom_mem(self.addr, reg, 1)[0]

    # ── life cycle ─────────────────────────────────────────────────────
    def begin(self):
        """LRA, closed loop, auto-calibrate. Returns True if calibration passed."""
        if self.addr not in self.i2c.scan():
            return False
        self._w(_MODE, 0x00)
        self._w(_FEEDBACK, 0xB6)                     # LRA, TI default brake/gains
        self._w(_CTRL3, (self._r(_CTRL3) & 0xFE) | 0x08)  # closed loop; RTP unsigned
        self._w(_MODE, M_CAL)
        self._w(_GO, 1)
        t0 = time.ticks_ms()
        while self._r(_GO) & 1 and time.ticks_diff(time.ticks_ms(), t0) < 2000:
            time.sleep_ms(10)
        self.ok = not (self._r(_STATUS) & 0x08)
        self._w(_MODE, M_INTERNAL)
        self._w(_LIB, 6)                             # the LRA library
        return self.ok

    def sleep(self):
        self.stop()
        self._w(_MODE, M_STANDBY)

    # ── library sequences ──────────────────────────────────────────────
    def play(self, *steps):
        """Fire-and-forget: effect ids and wait(ms), at most 8."""
        self.stop()
        self._w(_MODE, M_INTERNAL)
        steps = steps[:8]
        for i, s in enumerate(steps):
            self._w(_SEQ + i, s)
        if len(steps) < 8:
            self._w(_SEQ + len(steps), 0)
        self._w(_GO, 1)

    def busy(self):
        return bool(self._r(_GO) & 1)

    def resonance(self):
        """Hz while the motor runs (closed loop), else the last reading."""
        p = self._r(_PERIOD)
        if p:
            self.hz = 1e6 / (p * 98.46)
        return self.hz

    # ── real-time amplitude ────────────────────────────────────────────
    def level(self, x):
        """Hold an amplitude 0..1 until changed (RTP). 0 = silent."""
        x = 0.0 if x <= 0 else min(1.0, x)
        if self._r(_MODE) != M_RTP:
            self._w(_GO, 0)
            self._w(_MODE, M_RTP)
        self._w(_RTP, int(x * 255))
        self._level = x

    def stop(self):
        self._w(_GO, 0)
        if self._level:
            self._w(_RTP, 0)
            self._level = 0.0
        self._w(_MODE, M_INTERNAL)

    def _steps(self, points):
        # [(ms, level), ...] piecewise linear from the current level
        last_t, last_x = 0, self._level
        for t, x in points:
            n = max(1, (t - last_t) // STEP_MS)
            for i in range(1, n + 1):
                yield last_x + (x - last_x) * i / n
            last_t, last_x = t, x

    async def env(self, points, scale=1.0):
        """Stream an envelope; cooperative (other tasks run between steps)."""
        import asyncio
        for x in self._steps(points):
            self.level(x * scale)
            await asyncio.sleep_ms(STEP_MS)
        self.stop()

    def env_blocking(self, points, scale=1.0):
        for x in self._steps(points):
            self.level(x * scale)
            time.sleep_ms(STEP_MS)
        self.stop()
