"""
main.py — M5Stack CoreS3 "desk" runtime: a sit-stand desk with a mind.

The body sits ON the desk surface, always on USB, always connected — the
live runtime (creatures/robot-rover/2_perception lineage: journal replay,
IV/TIME handshake, mem), not the batch one. Three senses and one actuator:

  Act           the BMI270, taken over from the M5 driver and drained
                through its FIFO by a pump (lib/bmi270.py): surface
                vibration is what typing and mousing look like from here.
                The pump publishes per-block PEAK / RMS / quiet-floor in
                milli-g; what counts as "busy" stays in the seed
  Range         M5 Unit Ultrasonic IO (RCWL-9620, trigger/echo: TRIG G9,
                ECHO G8) on Grove Port B, pointed at where the person's
                body is — owned by the pump, because its echo rises a
                fixed 41 ms after the trigger and has to be caught exactly
                then (lib/ultrasonic.py says how and why)
  Pir           an M5 PIR unit on Grove Port A (signal on G1, the yellow
                wire), tilted 45 degrees in the Lego fixture: MOTION in
                front of the desk, not presence — someone sitting still
                goes quiet on it. Polled here and latched, so a short
                pulse is not lost between two of the instinct's polls
  Touch         the screen, latched here as the one explicit channel (the
                CoreS3 has no physical BtnA; its "buttons" are touch zones)
  Desk          the Linak DPG over BLE (lib/desk.py on lib/idasen.py) — or
                a VIRTUAL desk of the same shape until DESK_KIND is "ble"

THE BODY RULES, which no instinct can rewrite (move_to() checks them, and
says why it refused through Desk.refusal() and a LOG line):
  NEVER WHILE BUSY (MOVE_WHILE_BUSY False): no move starts while the
    surface is busy — typing, mousing — or within BUSY_QUIET_S after it
    went quiet. The person's hard rule (NEXT.md, 2026-12-09). It guards
    the START only: the desk's own motor shakes the surface far harder
    than typing does, so a move in progress cannot be judged by it. The
    paddle stops any move.
  HEIGHT LIMITS: no target outside HEIGHT_MIN_MM..HEIGHT_MAX_MM.
  MOVE_WHILE_PRESENT: lifted (True) since 2026-12-10 — the desk may move
    while someone is there, if they are not busy. False brings back the
    old rule: refused while Range reads someone within SAFE_MM, and a
    move in progress stopped the moment someone appears.

THEIR HAND is not a separate sensor: the desk reports its height whether we
moved it or they did, and Desk.commanded() is the bit that tells the two
apart. The instinct reads height changing with commanded() False as the
paddle — the person speaking.

Runtime provides to instinct code:
  send(msg)        write a journal line (costs nothing, does NOT summon)
  reflect(reason)  ask the soul to think, and say why (the only summons)
  Act              .peak_mg() / .rms_mg() / .floor_mg() / .rate_hz()
                   / .age_ms() / .ok()
  Range            .mm() / .age_ms() / .ok()
  Thermal          .warm_px() / .max_excess_c() / .centre() / .room_c()
                   / .delta() / .set_delta(c) / .age_ms() / .ok()
  Pir              .high() / .seen() / .last_s() / .per_min() / .ok()
                   (no PIR on this body since 2026-12-09: ok() is False)
  Desk             .height_mm() / .speed_mms() / .moving() / .commanded()
                   / .target_mm() / .connected() / .kind() / .age_ms()
                   / .move_to(mm) / .refusal() / .busy() / .stop() / .result()
  Touch            .pressed() / .last_s()
  mem              one dict that survives a rewrite and dies with the power
  IV               this instinct's version
  Calc             OneEuro / Running / Onset / Ring / Gate / Ema
  asyncio, time, struct, math, M5, Speaker

  NOT Imu, and M5.update() is a no-op for instinct code: the runtime owns
  the internal I2C bus (the BMI270 FIFO and the touch controller live on
  it) and the M5 driver's update() would fight it for the bus — the
  imu_viz bench found the two cannot share. Touch is latched here.

  NOT the display either (no Widgets since 2026-09-30): the screen is the
  runtime's — its rotation, its status panel, when it is lit. The
  instinct's senses are the surface, the beam and the warmth in front;
  its voice is the height of the desk.

THERMAL. An M5 Thermal2 (MLX90640, 32x24) took the PIR's place on Grove
Port A on 2026-12-09 (Pir stays in the API and reports ok() False with
PIR_PIN None). The instinct gets NUMBERS about the warmth in front, never
the image and never a verdict: how many pixels stand more than delta above
the room, how far the hottest one does, and where the warm ones lie. What
counts as "someone there" is the seed's (the first day's data put a person
at 34+ pixels above 2.5 C and an empty desk at 21 or fewer: tools/
thermal_eval.py). The runtime also prints the whole frame once a second on
USB as a `TH,` row beside the GT rows, for the host's tools.

GROUND TRUTH ROWS. With TRUTH_ROWS on, the runtime also prints one raw
row every TRUTH_EVERY_MS on USB serial, `GT,t_ms,mm,why,pir,height_mm,
move,act_mg`, for the host's tools/ground_truth.py to stamp and lay beside
a labelled webcam. That is a second, separate channel: the journal and
every instinct update go over WiFi to the spine, so the USB line can stay
with the ground-truth process all day and mpremote is never needed while
the creature lives. The instinct neither sees nor causes these rows.

Device-side libraries flashed to /lib (creatures/desk/lib/*.py):
  calc.py        -> Calc
  bmi270.py      -> the IMU takeover + FIFO drain (pump only)
  ultrasonic.py  -> the RCWL-9620 trigger/echo driver (pump only)
  desk.py        -> BleDesk / VirtualDesk, one face (runtime only)
  idasen.py      -> the Linak BLE protocol, verified on the desk (BleDesk only)
"""

import M5
from M5 import *
import time
import machine

_RESET_CAUSES = {machine.PWRON_RESET: "PWRON", machine.HARD_RESET: "HARD",
                 machine.WDT_RESET: "WDT", machine.DEEPSLEEP_RESET: "DEEPSLEEP",
                 machine.SOFT_RESET: "SOFT"}
_rc = machine.reset_cause()
print("reset cause:", _RESET_CAUSES.get(_rc, _rc))

M5.begin()

DISPLAY_ROTATION = 3    # the box hangs upside down in its Lego fixture
                        # (2026-09-28): landscape, 180 degrees from the
                        # CoreS3's own. Set before anything is drawn; the
                        # runtime never reads touch coordinates, so only
                        # the picture turns. tools/sense_viz.py matches.
try:
    M5.Display.setRotation(DISPLAY_ROTATION)
except Exception as _e:
    print("display: rotation failed ({})".format(_e))

# The supply voltages, read ONCE, here, while the M5 driver still has the
# internal I2C bus to itself. M5.Power talks to the PMIC over that bus, and
# one call to it after the runtime has taken the bus over (further down)
# leaves the runtime's own handle dead: every IMU and touch read then fails
# with error 259, each one stalling the loop, and the range pump — which
# must wake within milliseconds — misses every echo from a person. Found
# 2026-09-30, the first day the runtime ran with a spine attached: the BOOT
# line asked for the battery voltage on connect. A desk is on a cable; the
# voltage at power-on is all the BOOT line needs.
try:
    _VBAT0, _VBUS0 = M5.Power.getBatteryVoltage(), M5.Power.getVBUSVoltage()
except Exception:
    _VBAT0, _VBUS0 = 0, 0

# UIFlow firmware doesn't put /flash/lib on sys.path; our flashed libs land
# there (see robot-rover/2_perception/main.py for the story).
import sys as _sys
if "/flash/lib" not in _sys.path:
    _sys.path.insert(0, "/flash/lib")

# Bail-out: tap the screen during the first 3 s after boot to drop to REPL.
Widgets.fillScreen(0x000000)
Widgets.Label("tap screen for REPL", 8, 10, 1.0, 0xFFFFFF, 0x000000, Widgets.FONTS.DejaVu24)
for _ in range(30):
    M5.update()
    if M5.Touch.getCount() > 0:
        Widgets.fillScreen(0x000000)
        Widgets.Label("REPL", 8, 10, 1.0, 0xFFFF00, 0x000000, Widgets.FONTS.DejaVu24)
        _sys.exit()
    time.sleep(0.1)

import network
import uasyncio as asyncio
import usocket as socket
import ubinascii
import gc
import uos
import struct
import math
from machine import Pin, I2C

from calc import Calc
import ultrasonic
import bmi270
import desk as desklib

# ── Policy (edit HERE) ──────────────────────────────────────────────────────

DESK_KIND = "ble"       # "ble": the real Linak desk over BLE. "virtual": a
                        # desk of the same interface that travels at 40 mm/s
                        # in software, so the seed and the tuner run with no
                        # desk in the room.
DESK_MAC = None         # None: the first advertiser named "Desk ..." (the
                        # DPG advertises no service UUID). Or pin it to one:
                        # "EF:30:xx:xx:xx:xx" from the tuner's `blescan`.
DESK_ADDR_TYPE = 1      # with DESK_MAC only: Linak uses random addresses
DESK_START_MM = 720     # where the virtual desk begins
# The desk only talks to BONDED boards. The first time, hold the Bluetooth
# button on its control box until the LED blinks; the bond is then kept in
# /flash/ble_secrets.json and survives reflashing main.py.

MOVE_WHILE_PRESENT = True    # LIFTED 2026-12-10 (the person's choice): the
                             # desk may move with someone there, as long as
                             # they are not busy (below). False: move_to()
                             # is refused while Range reads someone nearer
                             # than SAFE_MM, and a move in progress stops
                             # when someone appears.
SAFE_MM = 1000               # "someone is at the desk" for the rule above —
                             # deliberately generous; the instinct's own
                             # PRESENT judgment is its own, and tighter

MOVE_WHILE_BUSY = False      # THE HARD RULE: no move STARTS while the surface
                             # is busy (typing, mousing) or within
                             # BUSY_QUIET_S of it. Not the soul's to change
BUSY_HP_SHIFT = 3            # the busy sense hears the surface through its
                             # OWN high-pass, 2**3 samples = 20 ms (~8 Hz):
                             # key clicks are sharp and pass; a lean or a
                             # shift of weight is slow and mostly does not.
                             # (Act's band, 2**7 = 0.3 s, heard leaning as
                             # busy: 2026-12-10, "very sensitive")
BUSY_MG = 8.0                # busy: that band's peak, smoothed over
BUSY_LOW_MG = 7.0            # BUSY_TAU_S, above this; quiet again below the
BUSY_TAU_S = 3.0             # lower edge. MEASURED 2026-12-10 against this
                             # machine's keyboard (tools/ground_truth.py
                             # input.csv, one hour): 3 s smoothing + 5 s quiet
                             # at 8/7 refuses 97% of typing time and 34% of
                             # the pauses (10 s + 10 s: 98% and 61%). Mousing
                             # barely moves the surface: not seen as busy
BUSY_QUIET_S = 5.0           # ...and quiet this long before a move may start

HEIGHT_MIN_MM = 740          # no target outside these. Their heights in the
HEIGHT_MAX_MM = 1130         # new office: sit 758-776, stand 1111 (12-09/10)

DISPLAY_MODE = "debug"  # "debug": link / height / range / act on the panel,
                        # refreshed once a second — a desk has a screen and
                        # nobody minds. "off": dark; a touch wakes a 10 s peek.

HEARTBEAT_INTERVAL = 5
RANGE_EVERY_MS = 200    # one ping every 200 ms (5 Hz) — presence is patient

PIR_PIN = None          # was 1 (Grove Port A, the yellow wire). Since
                        # 2026-12-09 the Thermal2 has Port A: None here, so
                        # Pir.ok() is False. Back to 1 if the PIR returns
PIR_POLL_MS = 20        # the unit holds its output high for over a second,
                        # so this cannot miss a pulse

# ── The day frame (the experiment's, not the soul's) ──────────────────────
# The runtime decides when a part of the day has come and says so in the
# journal — "DAY: Friday 11 December", ONCE a day, in the evening (a midday
# summons was tried 2026-12-10/11 and dropped) — and
# a creature with reflect = "per_daypart" is summoned by
# the spine on exactly those lines. The line carries the calendar and nothing
# the frame concluded about the person: what they did, the soul reads from
# its own senses.
# Fixed here so that every condition and every rewrite thinks at the same
# moments. Its own presence sense, apart from the instinct's: warmth.
DAY_FRAME = True
FRAME_PRESENT_PX = 45       # back: at least this many pixels > 2.5 C above the
FRAME_ARRIVE_S = 5          # room for this long (a person reads ~100 at once)
FRAME_ABSENT_PX = 30        # gone: at most this many, for this long. Between the
FRAME_LEAVE_S = 30          # two nothing changes. Was 25 both ways with a 3 s
                            # hold: on 2026-12-11 the empty desk hovered 21-27
                            # for 20 min after they left (something warm
                            # cooling) and lunch was never announced
DAYPART_AWAY_S = 20 * 60    # the evening = an absence this long...
EVENING_FROM = (17, 0)      # ...that began after this
EVENING_LATEST = (20, 0)    # no evening yet by now, and they are away
                            # DAYPART_AWAY_S: it is the evening anyway — also
                            # on a day they never came (a weekend): the soul
                            # is told so, with the weekday, every DAY: line

TRUTH_ROWS = True       # print one raw sensor row per TRUTH_EVERY_MS on USB
                        # serial for the host's tools/ground_truth.py. Costs
                        # one short print; nothing reads it if no host does
TRUTH_EVERY_MS = 200

THERMAL = True          # the M5 Thermal2 on Grove Port A, logged as TH rows
                        # (needs TRUTH_ROWS). Not an instinct sense yet
THERMAL_SCL = 1         # Port A, verified with test/CORES3/test_thermal
THERMAL_SDA = 2         # 2026-12-09. SoftI2C: hardware I2C(1) is the M5
                        # driver's, and I2C(0) is the runtime's internal bus
THERMAL_RATE = 2        # reg 0x0B: 2 = 2 Hz per subpage = one full frame a
                        # second, which is all the TH rows send

ACT_ODR_HZ = 400        # the IMU's sample rate. imu_viz used 800; a key
                        # tap is a few ms long, so 400 still sees it, at
                        # half the bytes and half the Python per second
ACT_BLOCK_MS = 50       # the pump drains the FIFO this often: one block
ACT_HP_SHIFT = 7        # gravity tracker time constant, 2**7 samples ≈
                        # 0.3 s at 400 Hz — what "vibration" is measured
                        # against. Raise it with the rate.
ACT_PEAK_BLOCKS = 6     # Act.peak_mg() is the largest block peak over
                        # this many blocks (0.3 s): a tap is not missed
                        # between two of the instinct's polls
ACT_FLOOR_BLOCKS = 80   # Act.floor_mg(): the quietest block RMS in 4 s

# ── mem: what an instinct carries across its own rewrites ───────────────────
# ONE plain dict, module scope: it outlives every hot-swap and a resumed
# session, and is cleared by a NEW session and by the power. Item assignment writes into it; only copying a value into a local
# loses it. Declare defaults with mem.setdefault(...) at the top of run().
# On a desk that is plugged in permanently this can span weeks — which is
# exactly why the seed keeps a DAY ledger inside it and closes the day.
MEM = {}
_mem_shape = None


def _announce_mem_shape():
    global _mem_shape
    keys = sorted(MEM.keys())
    if _mem_shape is not None:
        gained = [k for k in keys if k not in _mem_shape]
        if gained:
            send("LOG: my memory changed shape — gained {}".format(gained))
    _mem_shape = keys


# ── Grove Port B: the ultrasonic unit ────────────────────────────────────────
# The IO unit (trigger/echo), TRIG on G9, ECHO on G8 — established on the
# board 2026-09-23 (on Port A then; moved to B on 2026-09-28 with the Lego
# fixture, lib/ultrasonic.py has the pins). Its ECHO line idles driven
# low, which is why the old I2C probe of its port "found 0x57" at every
# address and read zeros for as long as it ran. One blocking ping at boot
# says whether a unit is on the line at all; the tuner's `scan` recipe
# shows the same, live.

_us = None
_range_present = False
try:
    _us = ultrasonic.Unit()
    _mm = _us.read_blocking()
    _range_present = _us.why != "no pulse"
    print("range: ultrasonic IO unit on Port B (trig=G{} echo=G{}): first ping {} ({})".format(
        ultrasonic.TRIG, ultrasonic.ECHO,
        "no pulse" if _mm is None else "{:.0f} mm".format(_mm), _us.why))
except Exception as _e:
    print("range: Port B setup failed ({})".format(_e))
if not _range_present:
    print("range: NO pulse on G{} — is the unit on Port B? Range.mm() will be None".format(
        ultrasonic.ECHO))

# ── Grove Port A: the PIR unit ───────────────────────────────────────────────
# One digital line, high while the unit sees warm motion and for its own
# hold time after (1.4 s and up on the bench). PULL_DOWN so an unplugged
# port reads a steady 0 rather than floating — which also means a missing
# unit cannot be told from a still room; ok() only says the pin is set up.

_pir_pin = None
if PIR_PIN is not None:
    try:
        _pir_pin = Pin(PIR_PIN, Pin.IN, Pin.PULL_DOWN)
        print("pir: reading G{} on Port A, now {}".format(PIR_PIN, _pir_pin.value()))
    except Exception as _e:
        print("pir: Port A setup failed ({})".format(_e))
_pir = {"ok": _pir_pin is not None, "high": False, "seen": False, "row": False,
        "t_high": None, "rises": []}


class _Pir:
    """Motion in front of the desk. NOT presence: a person sitting still
    reads low, and someone walking past reads high. The unit is tilted 45
    degrees in its fixture, so what it reaches is this aim's, to be learned."""

    def high(self):
        """The line right now. None without the sensor."""
        return _pir["high"] if _pir["ok"] else None

    def seen(self):
        """True if it was high at any moment since you last asked —
        consumed on read, so a slow poll does not miss a short pulse."""
        f = _pir["seen"]
        _pir["seen"] = False
        return f

    def last_s(self):
        """Seconds since it was last high, or None if never since power-on.
        Not consumed."""
        if _pir["t_high"] is None:
            return None
        return max(0.0, time.ticks_diff(time.ticks_ms(), _pir["t_high"]) / 1000.0)

    def per_min(self):
        """Rises in the last 60 s: how restless the space in front is."""
        return len(_pir["rises"])

    def ok(self):
        return _pir["ok"]


Pir = _Pir()

# ── Grove Port A: the Thermal2 unit (logged, not sensed) ────────────────────
# Its onboard MCU exposes the MLX90640 at 0x32 (protocol: test/STICKS3/
# test_thermal). A full 768-byte read blocks ~24 ms on SoftI2C (measured
# 2026-12-09), which inside the ultrasonic's echo window would cost the
# ping — so the range pump calls thermal_poll() right AFTER its own read,
# in the idle ~140 ms before the next ping. With no ultrasonic, a task of
# its own polls instead.

THERMAL_ADDR = 0x32
_thermal = {"ok": False, "frame": None, "have": [False, False], "fresh": False,
            "med": 0, "t_ms": 0, "errors": 0, "frames": 0,
            "gc_n": 0, "gc_sum": 0, "gc_max": 0,
            # the percept, recomputed once per full frame (thermal_percept)
            "delta": 2.5, "warm": 0, "max_ex": 0.0, "cx": None, "cy": None}
_th_ctrl = bytearray(2)         # preallocated: the thermal path allocates as
_th_med = bytearray(2)          # little as it can, and collects the rest
_th_buf = bytearray(768)        # itself (thermal_emit) — see there
if THERMAL:
    try:
        from machine import SoftI2C
        _i2c_th = SoftI2C(scl=Pin(THERMAL_SCL), sda=Pin(THERMAL_SDA), freq=400000)
        if THERMAL_ADDR in _i2c_th.scan():
            _i2c_th.writeto_mem(THERMAL_ADDR, 0x0B, bytes([THERMAL_RATE]))
            _i2c_th.writeto_mem(THERMAL_ADDR, 0x6E, b"\x00")      # arm data-ready
            _thermal["frame"] = bytearray(1536)     # 768 x u16 LE, row-major
            _thermal["ok"] = True
            print("thermal: Thermal2 at 0x32 on Port A (scl=G{} sda=G{})".format(
                THERMAL_SCL, THERMAL_SDA))
        else:
            print("thermal: no 0x32 on Port A")
    except Exception as _e:
        print("thermal: Port A setup failed ({})".format(_e))


def thermal_poll():
    """One look at the unit: if a subpage is ready, read it into the frame.
    Blocking (~1 ms idle, ~25 ms with data); call it only between pings."""
    th = _thermal
    try:
        _i2c_th.readfrom_mem_into(THERMAL_ADDR, 0x6E, _th_ctrl)
        if not (_th_ctrl[0] & 0x01):
            return
        sub = _th_ctrl[1] & 1
        _i2c_th.readfrom_mem_into(THERMAL_ADDR, 0x70, _th_med)
        _i2c_th.readfrom_mem_into(THERMAL_ADDR, 0x80, _th_buf)
        _i2c_th.writeto_mem(THERMAL_ADDR, 0x6E, b"\x00")
    except Exception as e:
        th["errors"] += 1
        if th["errors"] % 50 == 1:
            print("thermal: read error #{} ({})".format(th["errors"], e))
        return
    fr = th["frame"]
    buf = _th_buf
    for i in range(384):        # chessboard subpage -> its pixels, byte-wise
        y = i >> 4
        d = ((y << 5) + ((i & 15) << 1) + ((y & 1) != sub)) << 1
        fr[d] = buf[i << 1]
        fr[d + 1] = buf[(i << 1) + 1]
    th["have"][sub] = True
    th["med"] = _th_med[0] | (_th_med[1] << 8)
    if sub == 1 and th["have"][0]:
        th["fresh"] = True              # a full frame: both halves, newest last
        th["t_ms"] = time.ticks_ms()
        thermal_percept()


def thermal_percept():
    """Reduce the full frame to the instinct's numbers. ~768 steps of
    Python, once a second, in the same gap as the read."""
    th = _thermal
    fr = th["frame"]
    med = th["med"]
    thr = med + int(th["delta"] * 128)
    hi = 0
    n = sx = sy = 0
    for i in range(768):
        v = fr[i << 1] | (fr[(i << 1) + 1] << 8)
        if v > hi:
            hi = v
        if v > thr:
            n += 1
            sx += i & 31
            sy += i >> 5
    th["warm"] = n
    th["max_ex"] = (hi - med) / 128
    if n:
        th["cx"] = sx / n
        th["cy"] = sy / n
    else:
        th["cx"] = th["cy"] = None


class _Thermal:
    """The warmth in front of the desk: the Thermal2's 32x24 image, reduced
    once a second to a few numbers. A warm thing is not a person — a mug, a
    laptop, a screen and sunlight are warm too; deciding is yours."""

    def warm_px(self):
        """Pixels (of 768) more than delta() C above the room. None without
        the sensor or before the first full frame."""
        return _thermal["warm"] if _thermal["ok"] and _thermal["t_ms"] else None

    def max_excess_c(self):
        """How far the hottest pixel stands above the room, in C."""
        return _thermal["max_ex"] if _thermal["ok"] and _thermal["t_ms"] else None

    def centre(self):
        """(x, y) mean position of the warm pixels, x 0..31, y 0..23 as the
        unit sees them (the box hangs upside down in its fixture: the unit's
        top is the room's bottom). None when no pixel is warm."""
        if _thermal["cx"] is None:
            return None
        return (_thermal["cx"], _thermal["cy"])

    def room_c(self):
        """The room: the frame's median temperature, C."""
        return _thermal["med"] / 128 - 64 if _thermal["ok"] and _thermal["t_ms"] else None

    def delta(self):
        return _thermal["delta"]

    def set_delta(self, c):
        """The margin above the room that makes a pixel warm (default 2.5 C).
        Takes effect from the next frame."""
        _thermal["delta"] = float(c)

    def age_ms(self):
        """How stale the numbers are; a new frame comes once a second."""
        return time.ticks_diff(time.ticks_ms(), _thermal["t_ms"]) if _thermal["t_ms"] else None

    def ok(self):
        return _thermal["ok"]


Thermal = _Thermal()

# ── The internal bus: the BMI270 taken over, the touch controller read raw ──
# scl=11 / sda=12 is the CoreS3's internal I2C: IMU at 0x69, the FT6336
# touch controller at 0x38, the AXP2101 PMIC at 0x34. The M5 driver keeps
# its own handle on the same wires; imu_viz ran beside it for an afternoon
# with a few NACKs a minute, each one a skipped block. What does NOT
# survive is M5.update() — so the runtime never calls it after this point
# (the REPL bail-out above is before), and instinct code gets a no-op.
# Nor does it survive M5.Power (the PMIC is on this bus): that is why the
# supply voltages are read once at the top. Anything else of the M5
# driver's that reaches this bus — display brightness on this board goes
# through the PMIC too — has to be assumed to do the same.

i2c_int = None
_act = {"ok": False, "peak": 0.0, "rms": 0.0, "floor": None, "rate": 0,
        "t_ms": 0, "errors": 0}
# the body's own busy sense, for the hard rule — kept apart from whatever the
# instinct calls "working", which is the soul's to tune
_busy = {"ema": 0.0, "busy": False, "quiet_since": None, "peak": 0.0}
try:
    i2c_int = I2C(0, scl=Pin(11), sda=Pin(12), freq=400000)
    print("act: BMI270 taken over:", bmi270.setup(i2c_int, ACT_ODR_HZ),
          "at {} Hz".format(ACT_ODR_HZ))
    _act["ok"] = True
except Exception as _e:
    print("act: BMI270 NOT taken over ({}) — Act.peak_mg() will be None, "
          "touch falls back to M5.update()".format(_e))
    i2c_int = None


def _reopen_bus(why=None):
    """Take the internal bus back after something of the M5 driver's used
    it. MEASURED on the board (2026-09-30, one call at a time, the IMU's
    chip id read after each):
        kills our handle (every read then fails, error 259):
            machine.RTC().datetime(<set>)   — the clock chip is on this bus
            M5.Power.*                      — so is the PMIC
            M5.Display.setBrightness()      — the backlight goes through it
            M5.update()
        harmless: time.localtime(), RTC().datetime() read, Widgets labels,
            Speaker.stop(), bluetooth and WLAN coming up
    and opening I2C(0) again recovers it every time, with the IMU's
    configuration and FIFO untouched. So: call this after any of the
    first kind. The act pump also calls it on its own after a few failed
    reads, for whatever is not on the list yet."""
    global i2c_int
    if i2c_int is None:
        return
    try:
        i2c_int = I2C(0, scl=Pin(11), sda=Pin(12), freq=400000)
        if why:
            print("bus: re-opened after {}".format(why))
    except Exception as e:
        print("bus: re-open failed ({})".format(e))


class _Act:
    """The surface as a drum. Every number is milli-g of high-passed
    acceleration (gravity and slow tilt removed, ~0.3 s), so a still desk
    reads well under 1 mg whatever way up the box sits."""

    def peak_mg(self):
        """The largest peak in the last ~0.3 s: one key tap shows here.
        None without the sensor."""
        return _act["peak"] if _act["ok"] else None

    def rms_mg(self):
        """RMS over the last block (50 ms): the hum, not the taps."""
        return _act["rms"] if _act["ok"] else None

    def floor_mg(self):
        """The quietest block RMS in the last ~4 s: what THIS surface
        reads with nothing happening — the reference for everything else.
        None until 4 s have passed."""
        return _act["floor"] if _act["ok"] else None

    def rate_hz(self):
        """Samples the pump actually got last second (should be ~ACT_ODR_HZ)."""
        return _act["rate"]

    def age_ms(self):
        return time.ticks_diff(time.ticks_ms(), _act["t_ms"])

    def ok(self):
        return _act["ok"]


Act = _Act()

# ── The senses and the actuator, in the shape of M5's own modules ───────────
# Module-level state the pump/tasks write and instincts only read.

_range = {"mm": None, "t_ms": 0, "ok": _range_present, "errors": 0,
          "why": "no pulse", "late": 0}


class _Range:
    """The presence beam: millimetres to the nearest thing in front of the
    unit. 0 = no echo (nothing within ~4.5 m, or a surface the ping slid
    off); None = no sensor."""

    def mm(self):
        return _range["mm"] if _range["ok"] else None

    def age_ms(self):
        return time.ticks_diff(time.ticks_ms(), _range["t_ms"])

    def ok(self):
        return _range["ok"]

    def why(self):
        """The last ping, for logs: ok / far (the unit heard nothing back)
        / near / late (the runtime missed the echo; the reading stood) /
        no pulse (the unit is not answering)."""
        return _range["why"]


_desk = (desklib.BleDesk(DESK_MAC, DESK_ADDR_TYPE) if DESK_KIND == "ble"
         else desklib.VirtualDesk(DESK_START_MM))
_desk._log = print


def _someone_near():
    mm = _range["mm"]
    return _range["ok"] and mm is not None and 0 < mm < SAFE_MM


def _too_busy():
    """The hard rule's test: busy now, or not yet quiet for BUSY_QUIET_S.
    Without the IMU there is no way to know: refuse."""
    if not _act["ok"]:
        return True
    if _busy["busy"]:
        return True
    q = _busy["quiet_since"]
    return q is not None and time.ticks_diff(time.ticks_ms(), q) < BUSY_QUIET_S * 1000


_refusal = [None]


class _Desk:
    """The instinct's handle on the desk: everything idasen offers to read,
    plus move_to()/stop() filtered through the body rule."""

    def height_mm(self):
        return _desk.height_mm()

    def speed_mms(self):
        return _desk.speed_mms()

    def moving(self):
        return _desk.moving()

    def commanded(self):
        return _desk.commanded()

    def target_mm(self):
        return _desk.target_mm()

    def connected(self):
        return _desk.connected()

    def kind(self):
        return _desk.kind()

    def age_ms(self):
        return _desk.age_ms()

    def move_to(self, mm):
        """Begin travelling to mm. Returns True if the move was accepted,
        False if the body refused it — say why with refusal() — or the desk
        is not connected. Every refusal by a body rule is also journalled,
        so a refused move is never silent."""
        why = None
        if not (HEIGHT_MIN_MM <= mm <= HEIGHT_MAX_MM):
            why = "limit"
            send("LOG: refused to move the desk to {:.0f} mm — outside {}..{} mm".format(
                mm, HEIGHT_MIN_MM, HEIGHT_MAX_MM))
        elif not MOVE_WHILE_BUSY and _too_busy():
            why = "busy"
            send("LOG: refused to move the desk — the surface is busy "
                 "({:.1f} mg smoothed; a move waits for {:.0f} s of quiet)".format(
                     _busy["ema"], BUSY_QUIET_S))
        elif not MOVE_WHILE_PRESENT and _someone_near():
            why = "present"
            send("LOG: refused to move the desk — someone is {:.0f} mm away".format(
                _range["mm"]))
        if why is None and not _desk.move_to(mm):
            why = "link"
        _refusal[0] = why
        return why is None

    def refusal(self):
        """Why the last move_to() returned False: "busy" (the hard rule:
        they are typing or were within BUSY_QUIET_S), "limit" (target
        outside the body's height range), "present" (only if that rule is
        back on), "link" (the desk did not take it); None after a move
        that was accepted."""
        return _refusal[0]

    def busy(self):
        """The body's own judgment for its hard rule: True while a move
        would be refused as busy. Your own sense of "working" is yours."""
        return _too_busy()

    def busy_mg(self):
        """What the busy rule hears: (peak now, smoothed) in mg, in its own
        sharp band (key clicks, not leaning). For tuning and logs."""
        return (_busy["peak"], _busy["ema"])

    def stop(self):
        _desk.stop()

    def result(self):
        """The outcome of the LAST commanded move, consumed on read:
        (how, from_mm, at_mm, seconds) with how in arrived / interrupted
        (paddle, obstacle, or a stop) / not_started / busy (they were
        moving it by hand) / lost (link) / failed, or None if nothing has
        finished since you last asked."""
        r = _desk.last_result
        _desk.last_result = None
        return r


Range = _Range()
Desk = _Desk()

# ── Touch: the one explicit channel ────────────────────────────────────────
# Latched here at update()'s cadence, so a tap cannot fall between two of
# the instinct's polls and never survives a rewrite as a stale callback.
_touch_flag = False
_touch_last = None
_touch_down = False


class _Touch:
    def pressed(self):
        """True once per tap, consumed on read."""
        global _touch_flag
        f = _touch_flag
        _touch_flag = False
        return f

    def last_s(self):
        """Seconds since the last tap, or None if none since power-on.
        Not consumed."""
        if _touch_last is None:
            return None
        return max(0.0, time.ticks_diff(time.ticks_ms(), _touch_last) / 1000.0)


Touch = _Touch()


_TOUCH_ADDR = 0x38      # FT6336: TD_STATUS at 0x02, low nibble = touches
_tbuf = bytearray(5)


def _poll_touch():
    global _touch_flag, _touch_last, _touch_down
    try:
        if i2c_int is not None:
            i2c_int.readfrom_mem_into(_TOUCH_ADDR, 0x02, _tbuf)
            down = (_tbuf[0] & 0x0F) > 0
        else:
            M5.update()
            down = M5.Touch.getCount() > 0
    except Exception:
        return
    if down and not _touch_down:
        _touch_flag = True
        _touch_last = time.ticks_ms()
    _touch_down = down


# ── The perception pump: the ultrasonic unit, and the body rule ────────────
# ping, sleep READ_AT_MS, read: the read blocks ~12 ms with someone at the
# desk and ~38 ms for the unit's no-return sentinel (the empty desk, most
# of the day), at 5 Hz. A late wake is recovered or dropped by the driver,
# never misread; "no pulse" five times in a row is the unit gone.

# ── DIAGNOSTIC (2026-12-09): who holds the loop when a ping wakes late ─────
# Each task stamps itself when it resumes; a range wake that comes late
# (> LATE_DIAG_MS after the ping) records the last stamp — the task that ran
# last without yielding — and whether a GC ran meanwhile (free memory went
# UP between ping and wake). Still "ping" = no stamped task ran: the BLE
# desk, the instinct, or MicroPython itself. Summarised in the range line.
LATE_DIAG_MS = 30
_mk = ["", 0]
_late_who = {}


def _mark(name):
    _mk[0] = name
    _mk[1] = time.ticks_ms()


async def range_pump():
    global _range
    if not _range["ok"]:
        return
    fails = 0
    # How punctual the wake is, said once a minute on serial: the whole
    # driver rests on read() being entered before the echo rises at 41 ms.
    st_n = st_late = st_sum = st_max = 0
    while True:
        t0 = time.ticks_ms()
        try:
            if not _us.ping():                      # the line is still high
                await asyncio.sleep_ms(50)
                continue
            _mark("ping")
            await asyncio.sleep_ms(ultrasonic.READ_AT_MS)
            _wk = time.ticks_diff(time.ticks_ms(), t0)
            if _wk > LATE_DIAG_MS:
                _who = _mk[0]
                _seg = time.ticks_diff(time.ticks_ms(), _mk[1])
                c = _late_who.get(_who)
                if c is None:
                    _late_who[_who] = [1, _wk, _seg]
                else:
                    c[0] += 1
                    if _wk > c[1]:
                        c[1] = _wk
                    if _seg > c[2]:
                        c[2] = _seg
            mm = _us.read()
            _range["why"] = _us.why
            _range["late"] = _us.late
            st_n += 1
            st_sum += _us.el_us
            if _us.el_us > st_max:
                st_max = _us.el_us
            if _us.why == "late":
                st_late += 1
            if st_n >= 300:
                print("range: {} pings, {} lost to a late wake; read() entered {:.1f} ms after "
                      "the ping on average, {:.1f} at worst (the echo rises at {:.1f})".format(
                          st_n, st_late, st_sum / st_n / 1000, st_max / 1000,
                          ultrasonic.START_US / 1000))
                if _late_who:
                    print("range: wakes >{} ms by last task (n, worst wake ms, its run ms): {}".format(
                        LATE_DIAG_MS, " ".join("{}={}".format(k, v) for k, v in _late_who.items())))
                    _late_who.clear()
                st_n = st_late = st_sum = st_max = 0
            if mm is None:
                if _us.why == "no pulse":
                    fails += 1
                    _range["errors"] += 1
                    if fails == 5:
                        print("range: no pulse 5 pings in a row — is the unit still on Port B?")
                    await asyncio.sleep_ms(1000)
                    continue
                # "late": nothing to publish this ping; the last reading stands
            else:
                _range["mm"] = mm
                _range["t_ms"] = time.ticks_ms()
                fails = 0
        except Exception as e:
            fails += 1
            _range["errors"] += 1
            if fails == 5:
                print("range: 5 errors in a row ({})".format(e))
            await asyncio.sleep_ms(1000)
            continue
        # THE BODY RULE, the acting half: a commanded move under a person
        # who just appeared is stopped here, not left to the instinct.
        if not MOVE_WHILE_PRESENT and _desk.commanded() and _someone_near():
            _desk.stop()
            send("LOG: stopped the desk at {:.0f} mm — someone came within {:.0f} mm".format(
                _desk.height_mm() or 0, _range["mm"]))
        if _thermal["ok"]:
            thermal_poll()              # after the echo, never during it —
            thermal_emit()              # the 3 KB print too (blocks for ms)
        if _stat["want"]:
            _mark("display")
            _draw_stats()               # 70-85 ms of SPI: here, never mid-ping
        await asyncio.sleep_ms(max(0, RANGE_EVERY_MS - time.ticks_diff(time.ticks_ms(), t0)))


# ── The PIR pump: poll the line, latch what the instinct and the rows need ──

async def pir_pump():
    if not _pir["ok"]:
        return
    was = False
    rises = _pir["rises"]
    while True:
        now = time.ticks_ms()
        h = _pir_pin.value() == 1
        if h:
            _pir["t_high"] = now
            _pir["seen"] = True         # the instinct's latch (Pir.seen())
            _pir["row"] = True          # the ground-truth row's own latch
            if not was:
                rises.append(now)
        while rises and time.ticks_diff(now, rises[0]) > 60000:
            rises.pop(0)
        _pir["high"] = h
        was = h
        await asyncio.sleep_ms(PIR_POLL_MS)


# ── The day frame: the evening, announced in the journal ──────────────────

_day = {"present": None, "since": None, "cand": None, "cand_t": 0,
        "left_wall": None, "yday": None, "lunch": False, "evening": False}


_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")


def _hm(h_m):
    """(hour, minute) -> minutes since midnight."""
    return h_m[0] * 60 + h_m[1]


async def day_pump():
    if not DAY_FRAME:
        return
    while True:
        await asyncio.sleep_ms(1000)
        try:
            _day_step()
        except Exception as e:          # the frame must not die silently: it
            print("day: error:", e)     # did once (2026-12-10, no lunch)


def _day_step():
    d = _day
    if True:
        if not _clock_set:
            return                      # no wall clock yet: no parts of a day
        now = time.ticks_ms()
        lt = time.localtime()
        if lt[7] != d["yday"]:
            d["yday"] = lt[7]
            d["lunch"] = d["evening"] = False
        if _thermal["ok"] and _thermal["t_ms"]:
            w = _thermal["warm"]
            here = True if w >= FRAME_PRESENT_PX else (False if w <= FRAME_ABSENT_PX else None)
        elif _range["ok"]:
            here = _someone_near()      # no camera: the beam, generously
        else:
            return
        if d["present"] is None:
            if here is None:
                return
            d["present"] = here
            d["left_wall"] = None if here else time.time()
            return
        if here is not None and here != d["present"]:
            hold = FRAME_ARRIVE_S if here else FRAME_LEAVE_S
            if d["cand"] != here:
                d["cand"], d["cand_t"] = here, now
            elif time.ticks_diff(now, d["cand_t"]) >= hold * 1000:
                d["present"], d["cand"] = here, None
                d["left_wall"] = None if here else time.time() - hold
        elif here is not None:
            d["cand"] = None            # back on the current side: the crossing gave up
        if d["present"] or d["left_wall"] is None:
            return
        away = time.time() - d["left_wall"]
        if away < DAYPART_AWAY_S:
            return
        left = time.localtime(int(d["left_wall"]))
        left_today = left[7] == lt[7] and left[0] == lt[0]
        what = None
        if not d["evening"] and ((left_today and _hm(left[3:5]) >= _hm(EVENING_FROM))
                                   or _hm(lt[3:5]) >= _hm(EVENING_LATEST)):
            what = d["evening"] = "evening"
        if what:
            # The CALENDAR only — never what the frame concluded about them
            # (when they left, whether they came): that is the soul's to read
            # from its own senses. The person's rule, 2026-12-11.
            send("DAY: {} {} {}".format(_WEEKDAYS[lt[6]], lt[2], _MONTHS[lt[1] - 1]))


# ── The thermal rows: the whole frame once a second, for the host ─────────
# Printed from the range pump's idle gap like the read: printed from a task
# of its own, the line landed between ping and echo often enough to lose
# ~5% of pings to a late wake (2026-12-09, 15 of 300 a minute vs 0 before).
# TH,t_ms,med_raw,<3072 hex chars> — 768 little-endian u16 raw pixels,
# row-major 32x24 as the unit sees it (not flipped for the fixture);
# degC = raw / 128 - 64. med_raw is the unit's own frame median. Read by
# tools/ground_truth.py into thermal.csv. Without the ultrasonic (whose pump
# otherwise drives thermal_poll), this task polls the unit itself.

def thermal_emit():
    """Print the frame if a new full one arrived. Blocking; between pings."""
    th = _thermal
    if not (th["fresh"] and TRUTH_ROWS):
        return
    th["fresh"] = False
    th["frames"] += 1
    print("TH,{},{},{}".format(th["t_ms"], th["med"],
                               ubinascii.hexlify(th["frame"]).decode()))
    # The ~7 KB that line just made is garbage; collect it NOW, in the gap
    # after the echo, rather than let an automatic collection land between
    # a ping and its read — which lost ~4% of pings to a late wake on
    # 2026-12-09 until this was here. A long collection only delays the
    # next ping; it cannot cost a reading.
    t = time.ticks_us()
    gc.collect()
    t = time.ticks_diff(time.ticks_us(), t)
    th["gc_n"] += 1
    th["gc_sum"] += t
    if t > th["gc_max"]:
        th["gc_max"] = t
    if th["gc_n"] >= 60:
        print("thermal: {} frames, {} read errors; gc.collect {:.1f} ms avg, {:.1f} max; "
              "now warm {} px (>{} C) max +{:.1f} C room {:.1f} C".format(
                  th["frames"], th["errors"], th["gc_sum"] / th["gc_n"] / 1000, th["gc_max"] / 1000,
                  th["warm"], th["delta"], th["max_ex"], th["med"] / 128 - 64))
        th["gc_n"] = th["gc_sum"] = th["gc_max"] = 0


async def thermal_pump():
    if not _thermal["ok"]:
        return
    if TRUTH_ROWS:
        print("TH# t_ms,med_raw,frame_hex (768 x u16 LE, 32x24 row-major, C = raw/128-64)")
    if _range["ok"]:
        return                          # the range pump polls and prints
    while True:
        thermal_poll()
        thermal_emit()
        await asyncio.sleep_ms(100)


# ── Ground-truth rows: the raw senses on USB serial, for the host ──────────
# GT,t_ms,mm,why,pir,height_mm,move,act_mg,busy_mg — one line per TRUTH_EVERY_MS.
#   mm      Range's last reading; 0 = no echo; empty = no sensor
#   pir     1 if the line was high at any moment since the previous row
#   move    0 still, 1 the desk is moving by THEIR hand, 2 by ours
#   act_mg  Act's 0.3 s peak
#   busy_mg the busy rule's own band (BUSY_HP_SHIFT), its 0.3 s peak
# Read by tools/ground_truth.py, which stamps each with the host clock.
# t_ms is ticks_ms(): it wraps every 12.4 days, which the host sees as a
# restart. Every other line this runtime prints is left as it is; the
# "GT," prefix is what tells a row from the rest.

async def truth_pump():
    if not TRUTH_ROWS:
        return
    print("GT# t_ms,mm,why,pir,height_mm,move,act_mg,busy_mg")
    while True:
        await asyncio.sleep_ms(TRUTH_EVERY_MS)
        _mark("truth")
        mm = _range["mm"] if _range["ok"] else None
        h = _desk.height_mm()
        p = ""
        if _pir["ok"]:
            p = 1 if _pir["row"] else 0
            _pir["row"] = False
        print("GT,{},{},{},{},{},{},{},{}".format(
            time.ticks_ms(),
            "" if mm is None else "{:.0f}".format(mm),
            _range["why"] if _range["ok"] else "absent",
            p,
            "" if h is None else "{:.0f}".format(h),
            2 if _desk.commanded() else (1 if _desk.moving() else 0),
            "{:.1f}".format(_act["peak"]) if _act["ok"] else "",
            "{:.1f}".format(_busy["peak"]) if _act["ok"] else ""))


# ── The activity pump: drain the IMU's FIFO, keep peak / RMS / floor ───────
# One burst read per block; per sample a fixed-point gravity tracker and
# the squared magnitude of what is left. imu_viz's arithmetic, minus the
# screen. The block statistics are what the instinct reads; the samples
# themselves never leave this function.

async def act_pump():
    if not _act["ok"]:
        return
    buf = bytearray(bmi270.FRAME * 128)     # 128 frames = 320 ms at 400 Hz;
                                            # a late block does not lose data
    S = ACT_HP_SHIFT
    B = BUSY_HP_SHIFT
    fx = fy = fz = None
    bpeaks = [0.0] * ACT_PEAK_BLOCKS
    lsb = bmi270.LSB_PER_G
    ex = ey = ez = None
    peaks = [0.0] * ACT_PEAK_BLOCKS
    pi = 0
    floors = []
    n_s = 0
    t_rate = time.ticks_ms()
    fails = 0
    while True:
        await asyncio.sleep_ms(ACT_BLOCK_MS)
        _mark("act")
        try:
            n = bmi270.read_fifo(i2c_int, buf)
        except OSError as e:
            _act["errors"] += 1
            fails += 1
            if fails == 3:
                # three in a row is not the odd NACK: something took the bus
                _reopen_bus("{} failed reads ({})".format(fails, e))
            elif fails % 20 == 0:
                print("act: {} bus errors in a row ({}) — the IMU has gone quiet".format(fails, e))
                _reopen_bus()
            continue
        fails = 0
        if n == 0:
            continue
        pk2 = 0
        bk2 = 0
        ss = 0
        cnt = 0
        for off in range(0, n, bmi270.FRAME):
            ax, ay, az = struct.unpack_from("<hhh", buf, off)
            if ex is None:
                ex, ey, ez = ax << S, ay << S, az << S
            if fx is None:
                fx, fy, fz = ax << B, ay << B, az << B
            fx += ax - (fx >> B)
            fy += ay - (fy >> B)
            fz += az - (fz >> B)
            bx = ax - (fx >> B)
            by = ay - (fy >> B)
            bz = az - (fz >> B)
            b2 = bx * bx + by * by + bz * bz
            if b2 > bk2:
                bk2 = b2
            ex += ax - (ex >> S)
            cx = ax - (ex >> S)
            ey += ay - (ey >> S)
            cy = ay - (ey >> S)
            ez += az - (ez >> S)
            cz = az - (ez >> S)
            m2 = cx * cx + cy * cy + cz * cz
            ss += m2
            if m2 > pk2:
                pk2 = m2
            cnt += 1
        peak = math.sqrt(pk2) / lsb * 1000.0
        rms = math.sqrt(ss / cnt) / lsb * 1000.0
        peaks[pi] = peak
        bpeaks[pi] = math.sqrt(bk2) / lsb * 1000.0
        pi = (pi + 1) % ACT_PEAK_BLOCKS
        floors.append(rms)
        if len(floors) > ACT_FLOOR_BLOCKS:
            floors.pop(0)
        now = time.ticks_ms()
        _act["peak"] = max(peaks)
        # the hard rule's sense: smoothed peak with hysteresis
        _busy["peak"] = max(bpeaks)
        _busy["ema"] += (_busy["peak"] - _busy["ema"]) * (ACT_BLOCK_MS / 1000.0 / BUSY_TAU_S)
        if _busy["busy"]:
            if _busy["ema"] < BUSY_LOW_MG:
                _busy["busy"] = False
                _busy["quiet_since"] = time.ticks_ms()
        elif _busy["ema"] > BUSY_MG:
            _busy["busy"] = True
        _act["rms"] = rms
        if len(floors) >= ACT_FLOOR_BLOCKS:
            _act["floor"] = min(floors)
        _act["t_ms"] = now
        n_s += cnt
        if time.ticks_diff(now, t_rate) >= 1000:
            _act["rate"] = n_s
            n_s = 0
            t_rate = now


# ── Config ─────────────────────────────────────────────────────────────────

try:
    import wifi as _w
    MODE = _w.MODE
    AP_SSID, AP_PASS, AP_CHANNEL = _w.AP_SSID, _w.AP_PASS, _w.AP_CHANNEL
    STA_SSID, STA_PASS = _w.STA_SSID, _w.STA_PASS
    SPINE_HOST_AP, SPINE_HOST_STA = _w.SPINE_HOST_AP, _w.SPINE_HOST_STA
    SPINE_PORT = _w.SPINE_PORT
    CONFIG_SOURCE = "wifi.py"
except ImportError:
    MODE = "sta"
    AP_SSID, AP_PASS, AP_CHANNEL = "desk", "desk1234", 6
    STA_SSID, STA_PASS = "Lee", "coffeepot"
    SPINE_HOST_AP, SPINE_HOST_STA = "192.168.4.2", "10.0.0.2"
    SPINE_PORT = 8765
    CONFIG_SOURCE = "defaults"

# ── Display helper ─────────────────────────────────────────────────────────

def show(lines):
    Widgets.fillScreen(0x000000)
    y = 10
    for line in lines:
        Widgets.Label(line, 8, y, 1.0, 0xFFFFFF, 0x000000, Widgets.FONTS.DejaVu24)
        y += 32

# ── WiFi ───────────────────────────────────────────────────────────────────

def start_ap(ssid, password, channel=6, timeout_s=5):
    ap = network.WLAN(network.AP_IF)
    ap.active(True)
    if password:
        ap.config(essid=ssid, password=password, channel=channel)
    else:
        ap.config(essid=ssid, channel=channel)
    for _ in range(timeout_s * 10):
        if ap.active():
            break
        time.sleep(0.1)
    if not ap.active():
        raise OSError("ap: failed to start")
    ip = ap.ifconfig()[0]
    print("ap: ssid={} ip={}".format(ssid, ip))
    return ip


def connect_sta(ssid, password, timeout_s=10):
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        print("sta: connecting to", ssid)
        wlan.connect(ssid, password)
        for _ in range(timeout_s * 10):
            if wlan.isconnected():
                break
            time.sleep(0.1)
    if not wlan.isconnected():
        raise OSError("sta: failed to connect to {}".format(ssid))
    ip = wlan.ifconfig()[0]
    print("sta: connected, ip =", ip)
    return ip

# ── Minimal WebSocket client ───────────────────────────────────────────────

class WebSocket:
    def __init__(self, sock):
        self._sock = sock
        self._sock.setblocking(False)
        self._reader = asyncio.StreamReader(self._sock)

    @staticmethod
    def connect(host, port, path="/"):
        ai = socket.getaddrinfo(host, port)[0]
        sock = socket.socket(ai[0], socket.SOCK_STREAM)
        sock.connect(ai[-1])

        key = ubinascii.b2a_base64(uos.urandom(16)).strip()
        request = (
            "GET {} HTTP/1.1\r\n"
            "Host: {}:{}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Key: {}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        ).format(path, host, port, key.decode())
        sock.send(request.encode())

        # ONE byte at a time: a bulk recv can swallow the start of the first
        # frame when the server sends immediately (diagnosed 2026-07-13).
        response = b""
        sock.setblocking(True)
        while b"\r\n\r\n" not in response:
            chunk = sock.recv(1)
            if not chunk:
                raise OSError("ws: handshake failed (closed)")
            response += chunk
        if b"101" not in response.split(b"\r\n")[0]:
            raise OSError("ws: handshake failed: " + response[:80].decode())
        return WebSocket(sock)

    async def recv(self):
        # A loop, not recursion, across pings: the spine's library pings
        # every 20 s and a desk hears little else for hours, so answering a
        # ping with `return await self.recv()` nested one frame per ping
        # and hit MicroPython's stack limit after ~50 of them — the link
        # dropped every 1003 s all day (2026-10-01: "recv error: maximum
        # recursion depth", then a BOOT line with wake=reconnect).
        while True:
            header = await self._reader.readexactly(2)
            opcode = header[0] & 0x0F
            if opcode == 0x8:
                return None
            length = header[1] & 0x7F
            if length == 126:
                length = int.from_bytes(await self._reader.readexactly(2), "big")
            elif length == 127:
                length = int.from_bytes(await self._reader.readexactly(8), "big")
            payload = await self._reader.readexactly(length)
            if opcode == 0x9:
                self._send_frame(0xA, payload, mask=True)
                continue
            if opcode == 0x1:
                return payload.decode()
            return payload

    def send(self, text):
        data = text.encode() if isinstance(text, str) else text
        self._send_frame(0x1, data, mask=True)

    def _send_frame(self, opcode, data, mask=False):
        frame = bytearray()
        frame.append(0x80 | opcode)
        length = len(data)
        mask_bit = 0x80 if mask else 0
        if length < 126:
            frame.append(mask_bit | length)
        elif length < 65536:
            frame.append(mask_bit | 126)
            frame += length.to_bytes(2, "big")
        else:
            frame.append(mask_bit | 127)
            frame += length.to_bytes(8, "big")
        if mask:
            mask_key = uos.urandom(4)
            frame += mask_key
            masked = bytearray(len(data))
            for i in range(len(data)):
                masked[i] = data[i] ^ mask_key[i % 4]
            frame += masked
        else:
            frame += data
        self._sock.setblocking(True)
        self._sock.send(frame)
        self._sock.setblocking(False)

    def close(self):
        try:
            self._send_frame(0x8, b"", mask=True)
        except:
            pass
        try:
            self._sock.close()
        except:
            pass

# ── Instinct runtime ───────────────────────────────────────────────────────

ws = None
current_task = None

instinct_version = 0
_pending_iv = None
_clock_set = False
_connects = 0
_link_down_ms = None

JOURNAL = []            # (t_ms, line) — UNSYNCED lines only
JOURNAL_MAX = 400

_MARKERS = ("LOG:", "REFLECTION:", "CRASH:", "UPDATE:", "NO UPDATE:",
            "FAILED REFLECTION:", "OPERATOR:", "BOOT:", "MEM:", "IV:", "DAY:", "STAT:")


def _typed(msg):
    msg = str(msg)
    for m in _MARKERS:
        if msg.startswith(m):
            return msg
    return "LOG: " + msg


def send(msg, urgent=False):
    """Write one line to the journal. Does NOT summon the soul."""
    _mark("instinct")
    msg = _typed(msg)
    JOURNAL.append((time.ticks_ms(), msg))
    if len(JOURNAL) > JOURNAL_MAX:
        del JOURNAL[:JOURNAL_MAX // 4]
    try:
        if ws:
            ws.send(msg)
            JOURNAL.pop()
    except Exception as e:
        print("send: error:", e)


def reflect(reason):
    """Ask the soul to think, and say WHY — the only summons."""
    send("REFLECTION: " + str(reason), urgent=True)


async def _flush_journal(sock):
    """Replay unsynced lines with their ORIGINAL timestamps. No FLUSH-END
    (that token drives the batch handshake and would earn a NAP)."""
    n = asks = 0
    while JOURNAL:
        t_ms, line = JOURNAL[0]
        sock.send("J:{}:{}".format(t_ms, line))
        JOURNAL.pop(0)
        n += 1
        if line.startswith("REFLECTION:"):
            asks += 1
        if n % 20 == 0:
            await asyncio.sleep_ms(50)
    if n:
        print("flushed {} journal lines ({} asks)".format(n, asks))
    if asks:
        reflect("the link was down: {} lines replayed, {} earlier request(s) "
                "to think folded into this one".format(n, asks))


class _M5Proxy:
    """M5 for instinct code, with update() made harmless: the runtime owns
    the internal bus, and every creature's instinct habitually calls
    M5.update() at the top of its loop. Everything else passes through."""

    def update(self):
        pass

    def __getattr__(self, name):
        return getattr(M5, name)


INSTINCT_ENV = {
    "send": send,
    "reflect": reflect,
    "asyncio": asyncio,
    "time": time,
    "struct": struct,
    "math": math,
    "M5": _M5Proxy(),
    "Speaker": Speaker,
    # no Widgets: the display is the runtime's, not the instinct's
    "mem": MEM,
    "Act": Act,
    "Range": Range,
    "Thermal": Thermal,
    "Pir": Pir,
    "Desk": Desk,
    "Touch": Touch,
    # Calc, narrowed to what a desk can use: Gate (the seed's presence sense
    # keeps its edge in one), Running/Ema (levels and learned heights), Ring
    # (bounded windows), OneEuro/Onset (invitations, not dependencies).
    "Calc": type("Calc", (), {"OneEuro": Calc.OneEuro,
                              "Running": Calc.Running,
                              "Onset": Calc.Onset,
                              "Ring": Calc.Ring,
                              "Gate": Calc.Gate,
                              "Ema": Calc.Ema}),
}

DEFAULT_INSTINCT = """
async def run():
    while True:
        send("state=idle")
        await asyncio.sleep(5)
"""

async def run_instinct(code):
    env = dict(INSTINCT_ENV)
    env["IV"] = instinct_version
    try:
        exec(code, env)
    except Exception as e:
        send("CRASH:exec:{}".format(e))
        print("instinct: exec error:", e)
        return
    if "run" not in env:
        send("CRASH:no run() defined")
        return
    try:
        await env["run"]()
    except asyncio.CancelledError:
        raise
    except Exception as e:
        send("CRASH:{}".format(e))
        print("instinct: crash:", e)


async def swap_instinct(code):
    global current_task
    _announce_mem_shape()
    if current_task:
        current_task.cancel()
        try:
            await current_task
        except asyncio.CancelledError:
            pass
    # A cancelled instinct may have a move open. The desk keeps travelling
    # only while the reference input is refreshed (BLE) — and the virtual
    # desk would happily finish it — so: a fresh instinct starts from a
    # stopped desk, and the outcome is journalled by whoever asks next.
    _desk.stop()
    current_task = asyncio.create_task(run_instinct(code))
    print("instinct: swapped ({} bytes)".format(len(code)))


last_session_id = None

async def session_start_cleanup():
    global current_task, _mem_shape
    if current_task:
        current_task.cancel()
        try:
            await current_task
        except asyncio.CancelledError:
            pass
        current_task = None
    _desk.stop()
    Widgets.fillScreen(0x000000)
    try:
        Speaker.stop()
    except Exception:
        pass
    # A NEW session starts with an empty mem. mem outlives rewrites within a
    # session (and a resumed one: the spine then sends the old session id),
    # but a fresh start — a new condition on this body — must not inherit
    # the last one's state (2026-12-14: condition_4 woke with condition_3's).
    MEM.clear()
    _mem_shape = None
    print("session: cleaned up, mem cleared")


DISPLAY_OFF_AFTER_S = 30

_stat = {"lbls": None, "txt": None, "want": False}


def _draw_stats():
    """The debug panel: six lines, each redrawn only when its text changed.
    Called from the range pump's gap (or heartbeat, without the ultrasonic)."""
    _stat["want"] = False
    if _stat["lbls"] is None:
        Widgets.fillScreen(0x000000)
        _stat["lbls"] = [Widgets.Label("", 8, 10 + 32 * i, 1.0, 0xFFFFFF,
                                       0x000000, Widgets.FONTS.DejaVu24)
                         for i in range(6)]
        _stat["txt"] = [None] * 6
    h = _desk.height_mm()
    mm = _range["mm"]
    lines = (
        "desk  v{}  {}".format(instinct_version, "ws up" if ws else "ws DOWN"),
        "height {}  {}".format(
            "?" if h is None else "{:.0f}mm".format(h),
            ("-> {:.0f}".format(_desk.target_mm()) if _desk.commanded()
             else ("moving" if _desk.moving() else ""))),
        "desk {} {}".format(_desk.kind(), "linked" if _desk.connected() else "NO LINK"),
        "range {}  {}".format(
            "absent" if not _range["ok"] else
            "no echo" if mm == 0 else
            "?" if mm is None else "{:.0f}mm".format(mm),
            ("pir " + ("HIGH" if _pir["high"] else "low")) if _pir["ok"] else
            ("warm {}px".format(_thermal["warm"])
             if _thermal["ok"] else "pir -")),
        "{}".format("{:02d}:{:02d}".format(*time.localtime()[3:5]) if _clock_set
                    else "up {}s".format(time.ticks_ms() // 1000)),
        "act absent" if not _act["ok"] else
        "act {:.1f}mg floor {} {}Hz".format(
            _act["peak"],
            "?" if _act["floor"] is None else "{:.1f}".format(_act["floor"]),
            _act["rate"]))
    txt = _stat["txt"]
    for i in range(6):
        if lines[i] != txt[i]:
            _stat["lbls"][i].setText(lines[i])
            txt[i] = lines[i]


async def heartbeat():
    display_on_until = time.ticks_ms() + DISPLAY_OFF_AFTER_S * 1000
    display_lit = True
    last_stat = 0
    last_hb = 0
    while True:
        _mark("touch")
        _poll_touch()
        if DISPLAY_MODE == "debug":
            if not display_lit:
                try:
                    M5.Display.setBrightness(80)
                    _reopen_bus()   # the backlight goes through the PMIC, on our bus
                except Exception:
                    pass
                display_lit = True
            if time.ticks_diff(time.ticks_ms(), last_stat) > 1000:
                # Drawn by the range pump in its gap after the echo, not
                # here: a redraw takes 70-85 ms, and started inside the
                # 20 ms after a ping it cost that ping (2026-12-09, ~10 a
                # minute — the whole of the late-wake losses). With no
                # ultrasonic there is no window to protect: draw here.
                if _range["ok"]:
                    _stat["want"] = True
                else:
                    _draw_stats()
                last_stat = time.ticks_ms()
        else:
            _stat["lbls"] = None
            if _touch_flag and not display_lit:
                # peek, without consuming the tap — that is the instinct's
                try:
                    M5.Display.setBrightness(80)
                    _reopen_bus()   # the backlight goes through the PMIC, on our bus
                except Exception:
                    pass
                h = _desk.height_mm()
                show(["desk", "height {}".format("?" if h is None else "{:.0f}mm".format(h)),
                      "ws " + ("up" if ws else "down")])
                display_on_until = time.ticks_ms() + 10 * 1000
                display_lit = True
            if display_lit and time.ticks_ms() > display_on_until:
                Widgets.fillScreen(0x000000)
                try:
                    M5.Display.setBrightness(0)
                    _reopen_bus()   # the backlight goes through the PMIC, on our bus
                except Exception:
                    pass
                display_lit = False
        await asyncio.sleep(0.05)
        _mark("heartbeat")
        if time.ticks_diff(time.ticks_ms(), last_hb) > HEARTBEAT_INTERVAL * 1000:
            last_hb = time.ticks_ms()
            try:
                if ws:
                    ws.send("HEARTBEAT")
            except:
                pass


def _set_clock(msg):
    """TIME:<unix_s>:<gmtoff_s> — the laptop's clock, via the spine. The
    desk lives by the hour (day close, quiet hours), so this matters more
    here than on any wearable."""
    global _clock_set
    try:
        u, off = msg[5:].split(":")
        epoch_off = 946684800 if time.gmtime(0)[0] == 2000 else 0
        local = int(u) + int(off) - epoch_off
        tm = time.gmtime(local)
        machine.RTC().datetime((tm[0], tm[1], tm[2], tm[6], tm[3], tm[4], tm[5], 0))
        _reopen_bus()       # setting the clock writes the clock chip, on OUR bus
        _clock_set = True
        print("clock: {:02d}:{:02d}".format(tm[3], tm[4]))
    except Exception as e:
        print("clock: set failed:", e)


def _boot_line(reason, down_s=None):
    clock = (" clock={:02d}:{:02d}".format(*time.localtime()[3:5])
             if _clock_set else "")
    # NOT M5.Power here: it would take the internal bus from the runtime
    # (see _VBAT0 at the top). The values are the ones read at power-on.
    vbat, vbus = _VBAT0, _VBUS0
    h = _desk.height_mm()
    return ("BOOT: cause={} uptime={}s vbat={}mV vbus={}mV mode={} keepalive={} "
            "iv={} desk={}:{}:{} range={} pir={} thermal={} act={} wake={}".format(
                _RESET_CAUSES.get(_rc, _rc), time.ticks_ms() // 1000, vbat, vbus,
                "live", HEARTBEAT_INTERVAL, instinct_version,
                _desk.kind(), "linked" if _desk.connected() else "unlinked",
                "?" if h is None else "{:.0f}mm".format(h),
                "ok" if _range["ok"] else "absent",
                "G{}".format(PIR_PIN) if _pir["ok"] else "absent",
                "ok" if _thermal["ok"] else "absent",
                "{}hz".format(ACT_ODR_HZ) if _act["ok"] else "absent", reason)
            + ("" if down_s is None else " down={}s".format(down_s))
            + clock)


async def _handle_msg(msg):
    global last_session_id, instinct_version, _pending_iv
    if msg == "NAP":
        print("ignoring NAP (live runtime)")
        return
    if msg.startswith("SESSION:"):
        sid = msg[len("SESSION:"):]
        if last_session_id is not None and last_session_id != sid:
            await session_start_cleanup()
            instinct_version = 0
        last_session_id = sid
        print("session: {}".format(sid))
        return
    if msg.startswith("IV:"):
        _pending_iv = int(msg[3:])
        return
    if msg.startswith("TIME:"):
        _set_clock(msg)
        return
    if msg.startswith("DESK:"):
        # The pretend paddle: DESK:<mm> moves the VIRTUAL desk as a hand
        # would (the tuner's `hand` command). Recognised before the exec
        # fallback, or it would run as instinct code. On a real desk there
        # is a real paddle; say so rather than pretend.
        try:
            mm = float(msg[5:])
        except ValueError:
            print("desk: bad DESK payload", msg)
            return
        if _desk.kind() == "virtual":
            _desk.hand(mm)
        else:
            send("LOG: a pretend hand was offered ({:.0f} mm) but this desk is real".format(mm))
        return
    if _pending_iv is not None:
        instinct_version = _pending_iv
        _pending_iv = None
    await swap_instinct(msg)


async def ws_listener():
    global ws, _connects
    print("ws: connecting to {}:{}".format(SPINE_HOST, SPINE_PORT))
    ws = WebSocket.connect(SPINE_HOST, SPINE_PORT)
    print("ws: connected")
    if _connects == 0:
        ws.send(_boot_line("poweron"))
    else:
        down = (0 if _link_down_ms is None
                else max(0, time.ticks_diff(time.ticks_ms(), _link_down_ms) // 1000))
        ws.send(_boot_line("reconnect", down_s=down))
    _connects += 1
    await _flush_journal(ws)
    while True:
        try:
            msg = await ws.recv()
        except Exception as e:
            print("ws: recv error:", e)
            break
        _mark("ws")
        if msg is None:
            print("ws: closed by server")
            break
        await _handle_msg(msg)


async def main():
    await swap_instinct(DEFAULT_INSTINCT)
    asyncio.create_task(heartbeat())
    # Senses and the desk link run regardless of WiFi/spine state.
    asyncio.create_task(range_pump())
    asyncio.create_task(pir_pump())
    asyncio.create_task(thermal_pump())
    asyncio.create_task(act_pump())
    asyncio.create_task(_desk.task())
    asyncio.create_task(truth_pump())
    asyncio.create_task(day_pump())
    while True:
        try:
            await ws_listener()
        except Exception as e:
            print("ws: error:", e)
        globals()["_link_down_ms"] = time.ticks_ms()
        print("ws: reconnect in 3s")
        await asyncio.sleep(3)


# ── Entry point ────────────────────────────────────────────────────────────

if MODE == "ap":
    SPINE_HOST = SPINE_HOST_AP
    show(["mode: AP", "ssid: " + AP_SSID, "starting..."])
    try:
        ip = start_ap(AP_SSID, AP_PASS, AP_CHANNEL)
    except Exception as e:
        show(["AP failed:", str(e)])
        raise
    show(["AP: " + AP_SSID, "ip: " + ip, "spine: " + SPINE_HOST])
elif MODE == "sta":
    SPINE_HOST = SPINE_HOST_STA
    show(["mode: STA", "ssid: " + STA_SSID, "connecting..."])
    # Retry forever rather than raise: a crash here makes UIFlow reboot the
    # board in a loop whenever the network is down. A desk is unattended.
    while True:
        try:
            ip = connect_sta(STA_SSID, STA_PASS)
            break
        except Exception as e:
            show(["STA failed:", str(e)[-24:], "retrying..."])
            time.sleep(5)
    show(["STA: " + STA_SSID, "ip: " + ip, "spine: " + SPINE_HOST])
else:
    show(["bad MODE: " + str(MODE)])
    raise ValueError("MODE must be 'ap' or 'sta'")

asyncio.run(main())
