"""Live range + PIR view for the M5Stack CoreS3 (UIFlow2 MicroPython).

Standalone experiment, the sibling of imu_viz.py: the M5 ultrasonic unit
on Grove Port B and a PIR unit on Grove Port A, both drawn live so the
beam can be aimed and the PIR's reach and hold time seen while you walk
about — and, with a card in the slot, both written to CSV on the SD card
so a working day can be looked at afterwards.

THE UNIT ON THIS DESK IS THE IO ONE (trigger/echo), not the I2C one —
established 2026-09-23 on the board: its ECHO wire (yellow) idles
driven low, which makes an I2C scan of its port "find" every address and
every read return zeros; as trigger/echo (TRIG = white) it reads
the wall at 1.92 m, steady. Its echo pulse begins 41 ms after the
trigger, so the echo timeout is 100 ms, not the HC-SR04's 30. RANGE_MODE
and ECHO_TIMEOUT_US below record that.

Wiring (CoreS3 Grove pins, test/CORES3/API.md — the port COLOURS on a
given board have been seen to disagree with those notes, so everything
below goes by GPIO number and lets the sensor show which pins it is on).
Since 2026-09-28 the two units sit the other way round from before (the
range unit was on Port A): the wires lie better this way in the Lego
fixture. The runtime (lib/ultrasonic.py, main.py) uses the same layout.
    Port B  G8 / G9     the distance sensor: echo on G8 (yellow),
                        trigger on G9 (white)
    Port A  G1 / G2     the PIR unit, held at a 45 degree tilt by the
                        fixture; both wires are read and shown, the one
                        that moves with you is the signal
    Port C  G17 / G18   nothing

THE SCREEN IS UPSIDE DOWN in the Lego fixture that holds the M5 unit, so
the display runs at ROTATION 3 (landscape, 180 degrees from the CoreS3's
default). Touch follows the rotation, so the thirds below are left /
middle / right as you look at the box in the fixture.

RANGE_MODE chooses the driver. "echo" (the default here) drives the
range port as trigger/echo (RCWL-9620 in IO mode, HC-SR04 style). "i2c"
is for the M5 Unit Ultrasonic I2C (RCWL-9620 @0x57, which this desk does
not have): Port B and Port A are scanned in both pin orders, and if
nothing answers it keeps scanning every 2 s and says so in red. "auto"
tries i2c and falls back to echo. A scan that returns (nearly) every
address is a bus with SDA held low — an IO unit's echo wire, or a short
— and counts as NOT found, so "auto" lands on echo for this unit. A
reading of nothing is shown as WHY — "> 4.5 m" when the unit itself
reported no return, "no pulse" when the echo line never moved — with the
raw value beside it, so an out-of-range reading and a unit that is not
talking look different.

Screen:
    top bar      what was found where; the SD file and its row count
                 while logging, "no SD" in red when there is no card
    range        the reading in mm (big) — or why there is none: "> 4.5 m"
                 is the unit's own answer (nothing in range, or a surface
                 the ping slid off), "no pulse" / "no data" in red means
                 the unit did not answer at all; the shortest / longest of
                 the last 10 s, counts of each; a bar against the PRESENT
                 threshold (amber = someone in the beam); a strip chart
                 of distance, one column per ping (5 Hz, ~64 s across)
    pir          MOTION / still (big), both pins raw, seconds since the
                 last rise, the last high's length (the unit's hold),
                 rises in the last minute; a strip on the same timeline
                 as the range chart, amber wherever the PIR was high

Touch:  left third = PRESENT threshold down 50 mm, right third = up,
        middle = stop / start logging. With a card: closes the current
        file and the next start opens a new one. Without: toggles the
        same rows over serial.

Logging: one row per ping (5 Hz) to /sd/sense_NNN.csv, a new NNN per
        run, started at boot when a card mounts (LOG_SD). Columns:
            t_ms     ms since the tool started
            mm       distance, 0 = nothing in range
            why      ok / far / near / no pulse / no data
            pir      1 if the PIR was high at any moment since the last row
            pir_g1   the two wires, raw, at the moment of the row
            pir_g2
        A "#" header line records the wiring, the tilt and the clock
        (real only if something set the RTC before this run — the runtime
        does, so `resume` after a spine session keeps it).

Commands over serial (one per line on stdin; the host's ground_truth.py
        has a prompt for them, or `mpremote repl` does). Every reply is
        one line starting with "# " so a CSV reader skips it:
            display on | off | auto   screen backlight (the rows keep flowing);
                                  auto, the default: lit while someone is
                                  in the beam or the PIR is high, dark
                                  (brightness 0) a minute after the last
                                  sign of them; a touch wakes it. Each
                                  change prints "# display lit|dark"
            log on | off          the SD file (off closes it, on opens a new one)
            serial on | off       the rows over USB
            present <mm>          the PRESENT threshold, as the touch does
            status                one line: range, pir, thresholds, files
            help

Run:    mpremote connect /dev/ttyACM0 resume run tools/sense_viz.py
Fetch:  mpremote connect /dev/ttyACM0 resume cp :/sd/sense_001.csv .
"""

import os
import re
import select
import sys
import time

import M5
from M5 import Lcd, Touch, Widgets
from machine import Pin, SoftI2C, time_pulse_us
try:
    from machine import SDCard
except ImportError:         # a firmware without the SD driver: the view still runs
    SDCard = None

# ---- Grove ports, by GPIO (yellow, white) ------------------------------------
PORT_A = (1, 2)
PORT_B = (8, 9)
PORT_C = (17, 18)

# ---- Port B: the distance sensor ------------------------------------------
RANGE_PORT = PORT_B      # echo on the yellow wire, trigger on the white
RANGE_MODE = "echo"      # "echo": the Ultrasonic IO unit (trigger/echo) —
                         #        THIS desk's unit, verified 2026-09-23 (then on
                         #        Port A, trig G2 / echo G1; now Port B)
                         # "i2c": the M5 Unit Ultrasonic I2C — keep scanning until
                         #        it answers at 0x57, never fall back
                         # "auto": i2c if it answers at boot, else echo
STUCK_BUS_N = 16         # a scan with this many hits is SDA held low, not devices
US_ADDR = 0x57           # RCWL-9620 over I2C
US_WAIT_MS = 120         # datasheet minimum between trigger and read
US_MIN_MM, US_MAX_MM = 20, 4500
ECHO_TIMEOUT_US = 100000 # MEASURED: this unit raises ECHO a fixed 41.3 ms after
                         # the trigger, THEN the width is the distance (11.2 ms
                         # = 1.9 m; 4.5 m would be 26 ms). The HC-SR04 habit of a
                         # 30 ms timeout never sees the pulse start (-2).
                         # With nothing in range it sends a fixed 46.9 ms
                         # (8.0 m), which the 4.5 m ceiling turns into 0.
PING_MS = 200            # one ping per column (5 Hz, as the runtime)

# ---- Port A: the PIR ---------------------------------------------------------
PIR_PINS = PORT_A        # both wires read; the one that moves with you is it
PIR_TILT_DEG = 45        # how the fixture holds it (since 2026-09-28): the
                         # lens looks down-and-out at 45 degrees, so the reach
                         # and hold read here are for THAT aim, not a flat one
PIR_POLL_MS = 10

# ---- thresholds and scales ---------------------------------------------------
PRESENT_MM = 1000        # the runtime's SAFE_MM; touch left/right moves it
THRESH_STEP = 50
FULL_MM = 2500           # bar and chart reach full scale here
STAT_WIN = 50            # pings (~10 s) for the min/max readout

# ---- logging -------------------------------------------------------------------
LOG_SD = True            # open /sd/sense_NNN.csv at boot when a card mounts
LOG_SERIAL = True        # the same rows over USB serial, for the host's
                         # tools/ground_truth.py; on at boot since 2026-09-28
                         # (the middle touch toggles this when there is no card)
LOG_FLUSH_MS = 1000      # how often the file is flushed to the card
SD_MOUNT = "/sd"
SD_PINS = dict(slot=3, width=1, sck=36, miso=35, mosi=37, cs=4)   # CoreS3 TF slot.
                         # The card shares SCK/MISO/MOSI with the screen; slot 3
                         # is the controller the screen is on, and mounting there
                         # leaves the screen alive (tools/sd_probe.py, 2026-09-28)
LOG_COLUMNS = "t_ms,mm,why,pir," + ",".join("pir_g%d" % p for p in PIR_PINS)

# ---- screen ------------------------------------------------------------------
ROTATION = 3             # 180 degrees from the CoreS3's own landscape: the
                         # box hangs upside down in the Lego fixture
BRIGHTNESS = 80          # backlight when lit (0..255); dark is brightness 0
DISPLAY_MODE = "auto"    # "auto": lit while someone is here — in the beam nearer
                         # than PRESENT, or the PIR high — and dark
                         # DISPLAY_IDLE_S after the last sign of them; a touch on
                         # a dark screen wakes it and does nothing else.
                         # "on" / "off": fixed. The host's `display ...` sets it.
DISPLAY_IDLE_S = 60
W, H = 320, 240
TOP_H = 16
TOP_SPLIT = 190          # left of this: where the range unit is; right: the log
R_Y0 = 18                # range block
R_BAR_Y, R_BAR_H = 72, 10
R_CH_Y0, R_CH_Y1 = 86, 134
P_Y0 = 140               # pir block
P_CH_Y0, P_CH_Y1 = 200, 236
BG, GRID, TXT, DIM = 0x000000, 0x202830, 0xFFFFFF, 0x8A97A8
AMBER, OK, BLUE, RED = 0xE0A030, 0x3CC46A, 0x60A0FF, 0xFF5050


def text(s, x, y, font, color, bg=BG, right=False):
    Lcd.setFont(font)
    Lcd.setTextColor(color, bg)
    if right:
        Lcd.drawRightString(s, x, y)
    else:
        Lcd.drawString(s, x, y)


# ---- the distance sensor, found not assumed ---------------------------------

class RangeI2C:
    """The RCWL-9620 unit: trigger, wait, read. Non-blocking in two steps."""
    name = "I2C"

    def __init__(self, i2c, port, scl, sda):
        self.i2c = i2c
        self.where = "0x57 on Port %s scl=G%d sda=G%d" % (port, scl, sda)
        self.raw = b""

    def trigger(self):
        self.i2c.writeto(US_ADDR, b"\x01")

    def read(self):
        d = self.i2c.readfrom(US_ADDR, 3)
        self.raw = d
        self.dec = ((d[0] << 16) | (d[1] << 8) | d[2]) / 1000.0
        if self.dec < US_MIN_MM or self.dec > US_MAX_MM:
            return 0
        return self.dec

    def raw_str(self):
        return "raw %02x %02x %02x" % tuple(self.raw) if len(self.raw) == 3 else "raw -"

    def why(self):
        """Why the last reading was 0: 'far' (the unit heard nothing, or
        a surface the ping slid off), 'near', or 'no data'."""
        if len(self.raw) != 3 or self.dec == 0:
            return "no data"
        return "near" if self.dec < US_MIN_MM else "far"


class RangeMissing:
    """No unit answered. Every read() is a rescan (both ports, both pin
    orders) that raises until the unit shows up; main() swaps it in."""
    name = "missing"

    def __init__(self):
        self.where = "NO UNIT at 0x57 — scanning"
        self.found = None
        self.last = ""

    def trigger(self):
        pass

    def read(self):
        self.found, self.last = scan_i2c()
        raise OSError(self.last)

    def raw_str(self):
        return self.last

    def why(self):
        return "no unit"


class RangeEcho:
    """Trigger/echo: a 10 us pulse out, the echo's width back. Blocks
    ~41 ms + the width per ping (up to ECHO_TIMEOUT_US with no echo) —
    fine for a bench tool."""
    name = "echo"

    def __init__(self, trig, echo):
        self.trig = Pin(trig, Pin.OUT, value=0)
        self.echo = Pin(echo, Pin.IN)
        self.where = "trig=G%d echo=G%d" % (trig, echo)
        self.us = -1
        self.dec = 0

    def trigger(self):
        pass

    def raw_str(self):
        return "echo %d us" % self.us

    def read(self):
        self.us = -1
        self.trig.value(1)
        time.sleep_us(10)
        self.trig.value(0)
        us = time_pulse_us(self.echo, 1, ECHO_TIMEOUT_US)
        self.us = us
        if us < 0:              # -2: no pulse started, -1: it never ended
            self.dec = 0
            return 0
        self.dec = us * 0.343 / 2
        if self.dec < US_MIN_MM or self.dec > US_MAX_MM:
            return 0
        return self.dec

    def why(self):
        """Why the last reading was 0. 'far' is the unit's own answer (a
        fixed 46.9 ms pulse = 8 m: nothing within 4.5 m, or a surface the
        ping slid off); 'no pulse' is no echo line activity at all —
        wiring or timing, not distance."""
        if self.us < 0:
            return "no pulse"
        return "near" if self.dec < US_MIN_MM else "far"


def scan_i2c():
    """Both ports, both pin orders. Returns (RangeI2C or None, summary)."""
    parts = []
    hit = None
    for port, pins in (("B", PORT_B), ("A", PORT_A)):
        for scl, sda in ((pins[1], pins[0]), (pins[0], pins[1])):
            try:
                bus = SoftI2C(scl=Pin(scl), sda=Pin(sda), freq=100000)
                found = bus.scan()
                if len(found) >= STUCK_BUS_N:
                    parts.append("%s/scl%d:SDA-LOW(%d)" % (port, scl, len(found)))
                    continue
                parts.append("%s/scl%d:%s" % (port, scl, ",".join("%02x" % a for a in found) or "-"))
                if US_ADDR in found and hit is None:
                    hit = RangeI2C(bus, port, scl, sda)
            except Exception as e:
                parts.append("%s/scl%d:%s" % (port, scl, e))
    summary = " ".join(parts)
    print("i2c scan:", summary)
    return hit, summary


def find_range():
    if RANGE_MODE != "echo":
        rng, _ = scan_i2c()
        if rng is not None:
            print("range: RCWL-9620 found,", rng.where)
            return rng
        if RANGE_MODE == "i2c":
            print("range: no RCWL-9620 at 0x57 on Port B or A — will keep scanning")
            return RangeMissing()
        print("range: no RCWL-9620 at 0x57 — driving G%d/G%d as trigger/echo" % RANGE_PORT)
    return RangeEcho(RANGE_PORT[1], RANGE_PORT[0])


# ---- the SD card ---------------------------------------------------------------

class SdLog:
    """CSV rows on the card, one file per logging run: /sd/sense_NNN.csv.
    Mounts the card once; start() opens the next unused NNN, stop() closes
    it. Without a card every call is a no-op and .mounted says so."""

    def __init__(self):
        self.f = None
        self.name = None
        self.rows = 0
        self.mounted = self._mount()

    def _mount(self):
        try:
            os.stat(SD_MOUNT)           # the firmware may have mounted it already
            print("sd: %s was already mounted" % SD_MOUNT)
            return True
        except OSError:
            pass
        if SDCard is None:
            print("sd: this firmware has no machine.SDCard — rows go over serial only, if at all")
            return False
        try:
            os.mount(SDCard(**SD_PINS), SD_MOUNT)
            print("sd: mounted via machine.SDCard slot=%d — it shares SPI pins 36/35/37 with the "
                  "screen; if the screen is dark from here on, that is why" % SD_PINS["slot"])
            return True
        except Exception as e:
            print("sd: no card (%s) — rows go over serial only, if at all" % e)
            return False

    def start(self, header):
        if not self.mounted or self.f is not None:
            return False
        n = 0
        for nm in os.listdir(SD_MOUNT):
            if nm.startswith("sense_") and nm.endswith(".csv"):
                try:
                    n = max(n, int(nm[6:-4]))
                except ValueError:
                    pass
        self.name = "sense_%03d.csv" % (n + 1)
        try:
            self.f = open(SD_MOUNT + "/" + self.name, "w")
        except OSError as e:
            print("sd: open failed:", e)
            self.f = None
            return False
        self.rows = 0
        self.f.write("# " + header + "\n")
        self.f.write(LOG_COLUMNS + "\n")
        self.flush()
        print("sd: logging to %s/%s" % (SD_MOUNT, self.name))
        return True

    def write(self, line):
        if self.f is None:
            return
        try:
            self.f.write(line + "\n")
            self.rows += 1
        except OSError as e:
            print("sd: write failed (%s) — card gone? stopping" % e)
            self.f = None

    def flush(self):
        if self.f is None:
            return
        try:
            self.f.flush()
            os.sync()
        except Exception:
            pass

    def stop(self):
        if self.f is None:
            return
        self.flush()
        self.f.close()
        self.f = None
        print("sd: closed %s (%d rows)" % (self.name, self.rows))


# ---- commands from the host ------------------------------------------------------

_stdin_poll = select.poll()
_stdin_poll.register(sys.stdin, select.POLLIN)
_cmd_buf = ""


def read_cmd():
    """One complete line from USB serial, else None. Never blocks: bytes
    are taken one at a time while poll(0) says there are some, so a
    fragment without its newline (seen once at boot: a piece of the
    board's own output echoed back) waits in the buffer instead of
    stalling the loop in readline()."""
    global _cmd_buf
    while _stdin_poll.poll(0):
        c = sys.stdin.read(1)
        if not c:
            break
        if c == "\n":
            line, _cmd_buf = _cmd_buf.strip(), ""
            if line:
                return line
        elif len(_cmd_buf) < 200:
            _cmd_buf += c
    return None


def drain_stdin():
    """Throw away whatever is waiting at boot."""
    global _cmd_buf
    while _stdin_poll.poll(0):
        if not sys.stdin.read(1):
            break
    _cmd_buf = ""


def display(on):
    try:
        Lcd.setBrightness(BRIGHTNESS if on else 0)
    except Exception as e:
        print("# display: setBrightness failed:", e)


def log_header(rng):
    t = time.localtime()
    clock = ("%04d-%02d-%02d %02d:%02d:%02d" % t[:6]) if t[0] >= 2020 else "unset"
    return "sense_viz range=%s(%s) pir=G%d,G%d tilt=%ddeg ping_ms=%d rotation=%d clock=%s" % (
        rng.name, rng.where, PIR_PINS[0], PIR_PINS[1], PIR_TILT_DEG, PING_MS, ROTATION, clock)


# ---- drawing -----------------------------------------------------------------

def draw_top(rng):
    Lcd.fillRect(0, 0, TOP_SPLIT, TOP_H, BG)
    text("range %s %s" % (rng.name, rng.where), 2, 2, Widgets.FONTS.DejaVu9,
         RED if rng.name == "missing" else DIM)


_log_shown = [None]


def draw_log_state(sd, serial_on):
    if sd.f is not None:
        s, c = "SD %s %d" % (sd.name[6:9], sd.rows), AMBER
    elif serial_on:
        s, c = "LOG serial", AMBER
    elif sd.mounted:
        s, c = "SD idle", DIM
    else:
        s, c = "no SD", RED
    if s == _log_shown[0]:
        return
    _log_shown[0] = s
    Lcd.fillRect(TOP_SPLIT, 0, W - TOP_SPLIT, TOP_H, BG)
    text(s, W - 2, 2, Widgets.FONTS.DejaVu9, c, right=True)


def draw_static(rng):
    Lcd.fillScreen(BG)
    draw_top(rng)
    text("range (mm)", 2, R_Y0, Widgets.FONTS.DejaVu9, DIM)
    text("last 10 s", 200, R_Y0, Widgets.FONTS.DejaVu9, DIM)
    Lcd.drawLine(0, R_CH_Y1 + 1, W, R_CH_Y1 + 1, GRID)
    text("pir  G%d / G%d (port A, tilted %d deg)" % (PIR_PINS[0], PIR_PINS[1], PIR_TILT_DEG),
         2, P_Y0, Widgets.FONTS.DejaVu9, DIM)
    text("high = amber", W - 2, P_CH_Y0 - 11, Widgets.FONTS.DejaVu9, DIM, right=True)


def draw_range_bar(mm, present_mm):
    x0, w = 2, W - 4
    Lcd.fillRect(x0, R_BAR_Y, w, R_BAR_H, GRID)
    if mm > 0:
        fill = int(min(1.0, mm / FULL_MM) * w)
        Lcd.fillRect(x0, R_BAR_Y, fill, R_BAR_H, AMBER if mm < present_mm else OK)
    xt = x0 + int(min(1.0, present_mm / FULL_MM) * w)
    Lcd.drawLine(xt, R_BAR_Y - 2, xt, R_BAR_Y + R_BAR_H + 2, TXT)


def chart_y(mm):
    if mm <= 0:
        return None
    return R_CH_Y1 - int(min(1.0, mm / FULL_MM) * (R_CH_Y1 - R_CH_Y0))


def draw_column(x, mm, prev_mm, pir_hi, present_mm):
    # range: a line from the previous reading, no-echo as a red tick at the top
    Lcd.drawLine(x, R_CH_Y0, x, R_CH_Y1, BG)
    Lcd.drawPixel(x, chart_y(present_mm), GRID)
    y = chart_y(mm)
    if y is None:
        Lcd.drawLine(x, R_CH_Y0, x, R_CH_Y0 + 3, RED)
    else:
        yp = chart_y(prev_mm)
        if yp is None:
            yp = y
        Lcd.drawLine(x, min(y, yp), x, max(y, yp), AMBER if mm < present_mm else OK)
    # pir: a solid band while high
    Lcd.drawLine(x, P_CH_Y0, x, P_CH_Y1, AMBER if pir_hi else GRID)
    xn = (x + 1) % W
    Lcd.drawLine(xn, R_CH_Y0, xn, R_CH_Y1, GRID)
    Lcd.drawLine(xn, P_CH_Y0, xn, P_CH_Y1, BG)


NO_READING = {"far": "> 4.5 m", "near": "< 2 cm", "no pulse": "no pulse", "no data": "no data"}


def draw_range_text(rng, mm, stats, far, nodata, errors, present_mm):
    Lcd.fillRect(0, R_Y0 + 10, W, R_BAR_Y - R_Y0 - 14, BG)
    if rng.name == "missing":
        text("no unit", 2, R_Y0 + 18, Widgets.FONTS.DejaVu24, RED)
        text(rng.raw_str()[:60], 2, R_Y0 + 44, Widgets.FONTS.DejaVu9, RED)
        return
    if mm > 0:
        text("%5.0f" % mm, 2, R_Y0 + 10, Widgets.FONTS.DejaVu40, AMBER if mm < present_mm else TXT)
    else:
        why = rng.why()
        text(NO_READING.get(why, why), 2, R_Y0 + 18, Widgets.FONTS.DejaVu24,
             DIM if why in ("far", "near") else RED)
    text("PRESENT < %d" % present_mm, 130, R_Y0 + 12, Widgets.FONTS.DejaVu9, DIM)
    text("far %d  nodata %d  err %d" % (far, nodata, errors), 130, R_Y0 + 24, Widgets.FONTS.DejaVu9,
         RED if nodata or errors else DIM)
    text(rng.raw_str(), 130, R_Y0 + 36, Widgets.FONTS.DejaVu9, DIM)
    good = [v for v in stats if v > 0]
    if good:
        text("min %4.0f" % min(good), 200, R_Y0 + 12, Widgets.FONTS.DejaVu12, TXT)
        text("max %4.0f" % max(good), 200, R_Y0 + 28, Widgets.FONTS.DejaVu12, TXT)
        text("%2d%% echo" % (100 * len(good) // len(stats)), W - 2, R_Y0 + 12,
             Widgets.FONTS.DejaVu12, DIM, right=True)


def draw_pir_text(hi, raw, since_ms, hold_ms, per_min):
    Lcd.fillRect(0, P_Y0 + 10, W, P_CH_Y0 - P_Y0 - 22, BG)
    text("MOTION" if hi else "still", 2, P_Y0 + 10, Widgets.FONTS.DejaVu24, AMBER if hi else DIM)
    text(pins_str(raw), 118, P_Y0 + 12, Widgets.FONTS.DejaVu12, AMBER if any(raw) else DIM)
    text("last rise %s" % ("never" if since_ms is None else "%.1f s ago" % (since_ms / 1000)),
         130, P_Y0 + 28, Widgets.FONTS.DejaVu9, DIM)
    text("hold %s" % ("-" if hold_ms is None else "%.1f s" % (hold_ms / 1000)),
         W - 2, P_Y0 + 12, Widgets.FONTS.DejaVu12, TXT, right=True)
    text("%d rises/min" % per_min, W - 2, P_Y0 + 28, Widgets.FONTS.DejaVu9, DIM, right=True)


def pins_str(raw):
    return " ".join("G%d=%d" % (p, v) for p, v in zip(PIR_PINS, raw))


# ---- main ----------------------------------------------------------------------

def main():
    M5.begin()
    Lcd.setRotation(ROTATION)
    display(True)
    rng = find_range()
    pirs = [Pin(p, Pin.IN, Pin.PULL_DOWN) for p in PIR_PINS]
    sd = SdLog()
    serial_on = LOG_SERIAL
    if LOG_SD:
        sd.start(log_header(rng))
    draw_static(rng)
    draw_log_state(sd, serial_on)
    print("pir: reading %s (tilted %d deg) — the one that moves with you is the signal" % (
        pins_str([0] * len(PIR_PINS)), PIR_TILT_DEG))
    drain_stdin()

    present_mm = PRESENT_MM
    touch_down = False

    mm = prev_mm = 0
    stats = []
    far = 0                    # the unit answered "nothing in range"
    nodata = 0                 # the unit did not answer at all
    errors = 0
    triggered = False
    t0 = time.ticks_ms()
    t_ping = t_trig = t_pir = t_touch = t_line = t_flush = t0
    x = 0

    disp_mode = DISPLAY_MODE
    lit = True                 # display(True) above
    t_seen = t0                # the last sign of a person (beam, PIR, or a waking touch)

    # pir bookkeeping
    hi = False                 # OR of both pins
    raw = [0] * len(PIR_PINS)
    col_hi = False             # any high seen since the last column / row
    t_rise = None
    since_rise = None
    hold_ms = None
    rises = []                 # ticks of rises, for the per-minute count

    while True:
        now = time.ticks_ms()

        # ---- pir, every 10 ms ----
        if time.ticks_diff(now, t_pir) >= PIR_POLL_MS:
            t_pir = now
            for i in range(len(pirs)):
                raw[i] = pirs[i].value()
            h = any(raw)
            if h and not hi:
                t_rise = now
                rises.append(now)
                print("# pir rise  %s  t=%d" % (pins_str(raw), time.ticks_diff(now, t0)))
            elif not h and hi and t_rise is not None:
                hold_ms = time.ticks_diff(now, t_rise)
            hi = h
            col_hi = col_hi or h
            while rises and time.ticks_diff(now, rises[0]) > 60000:
                rises.pop(0)

        # ---- range: trigger, then read after the wait ----
        if rng.name == "missing":
            if time.ticks_diff(now, t_ping) >= 2000:
                t_ping = now
                try:
                    rng.read()
                except OSError:
                    pass
                if rng.found is not None:
                    rng = rng.found
                    print("range: RCWL-9620 found,", rng.where)
                    draw_top(rng)
                    far = nodata = errors = 0
                draw_range_text(rng, 0, stats, far, nodata, errors, present_mm)
        elif not triggered and time.ticks_diff(now, t_ping) >= PING_MS:
            t_ping = now
            try:
                rng.trigger()
                triggered = True
                t_trig = now
            except OSError as e:
                errors += 1
                print("# range trigger failed:", e)
        if triggered and (rng.name == "echo" or time.ticks_diff(now, t_trig) >= US_WAIT_MS):
            triggered = False
            try:
                prev_mm, mm = mm, rng.read()
            except OSError as e:
                errors += 1
                print("# range read failed:", e)
                prev_mm, mm = mm, 0
            why = "ok"
            if mm == 0:
                why = rng.why()
                if why in ("far", "near"):
                    far += 1
                else:
                    nodata += 1
            stats.append(mm)
            if len(stats) > STAT_WIN:
                stats.pop(0)
            draw_column(x, mm, prev_mm, col_hi, present_mm)
            x = (x + 1) % W
            if sd.f is not None or serial_on:
                row = "%d,%.0f,%s,%d,%s" % (time.ticks_diff(now, t0), mm, why, 1 if col_hi else 0,
                                            ",".join(str(v) for v in raw))
                sd.write(row)
                if serial_on:
                    print(row)
            col_hi = False
            draw_range_bar(mm, present_mm)
            draw_range_text(rng, mm, stats, far, nodata, errors, present_mm)

        # ---- the card, once a second ----
        if time.ticks_diff(now, t_flush) >= LOG_FLUSH_MS:
            t_flush = now
            sd.flush()

        # ---- a command from the host, 10x a second ----
        if time.ticks_diff(now, t_touch) >= 100:
            cmd = read_cmd()
            if cmd:
                # The line may start with junk: the host's tty echoes the
                # burst of our own output it gets at open back to us, and
                # that fragment glues onto the first real command. Take
                # the LAST command word and what follows it.
                m = re.search(r"(display|log|serial|present|status|help)\s*(\S*)\s*$", cmd.lower())
                what, arg = (m.group(1), m.group(2)) if m else (cmd.lower(), "")
                if what == "display" and arg in ("on", "off", "auto"):
                    disp_mode = arg
                    t_seen = now                # auto starts lit, then decides
                    print("# ok display", arg)
                elif what == "log" and arg in ("on", "off"):
                    if arg == "on":
                        ok = sd.start(log_header(rng))
                        print("# ok log on %s" % sd.name if ok else "# no: log on failed (no card, or already open)")
                    else:
                        sd.stop()
                        print("# ok log off")
                elif what == "serial" and arg in ("on", "off"):
                    serial_on = arg == "on"
                    print("# ok serial", arg)
                elif what == "present" and arg.isdigit():
                    present_mm = max(THRESH_STEP, min(FULL_MM, int(arg)))
                    draw_range_bar(mm, present_mm)
                    print("# ok present", present_mm)
                elif what == "status":
                    print("# status range %.0f mm (%s) present<%d | pir %s %s hold %s %d/min | sd %s | serial %s | display %s %s | up %d s" % (
                        mm, rng.why() if mm == 0 else "ok", present_mm,
                        "HIGH" if hi else "low", pins_str(raw),
                        "-" if hold_ms is None else "%.1fs" % (hold_ms / 1000), len(rises),
                        ("%s %d rows" % (sd.name, sd.rows)) if sd.f is not None else ("idle" if sd.mounted else "none"),
                        "on" if serial_on else "off", disp_mode, "lit" if lit else "dark",
                        time.ticks_diff(now, t0) // 1000))
                elif what == "help":
                    print("# commands: display on|off|auto, log on|off, serial on|off, present <mm>, status")
                else:
                    print("# ? unknown command:", cmd)

        # ---- touch and the pir readout, 10x a second ----
        if time.ticks_diff(now, t_touch) >= 100:
            t_touch = now
            M5.update()
            down = Touch.getCount() > 0

            # the backlight: lit while someone is here, dark after a minute of nobody
            if hi or 0 < mm < present_mm:
                t_seen = now
            if down and not touch_down and not lit and disp_mode == "auto":
                t_seen = now                    # a touch on a dark screen only wakes it
                touch_down = True
            want = (disp_mode == "on" or
                    (disp_mode == "auto" and time.ticks_diff(now, t_seen) < DISPLAY_IDLE_S * 1000))
            if want != lit:
                lit = want
                display(lit)
                print("# display %s (%s)" % ("lit" if lit else "dark", disp_mode))

            if down and not touch_down:
                tx = Touch.getX()
                print("# touch", tx, Touch.getY())
                if tx < W // 3:
                    present_mm = max(THRESH_STEP, present_mm - THRESH_STEP)
                elif tx > 2 * W // 3:
                    present_mm = min(FULL_MM, present_mm + THRESH_STEP)
                elif sd.mounted:
                    if sd.f is not None:
                        sd.stop()
                    else:
                        sd.start(log_header(rng))
                else:
                    serial_on = not serial_on
                    print("# serial logging", "on" if serial_on else "off")
                print("# PRESENT_MM", present_mm)
                draw_range_bar(mm, present_mm)
            touch_down = down
            draw_log_state(sd, serial_on)
            since_rise = None if t_rise is None else time.ticks_diff(now, t_rise)
            draw_pir_text(hi, raw, since_rise, hold_ms, len(rises))

        # ---- serial line, once a second ----
        if time.ticks_diff(now, t_line) >= 1000 and not serial_on:
            t_line = now
            print("range %5.0f mm (%s) %s  present<%d  far %d nodata %d err %d | pir %s %s  hold %s  %d/min | %s" % (
                mm, "in beam" if 0 < mm < present_mm else ("clear" if mm else rng.why()), rng.raw_str(),
                present_mm, far, nodata, errors,
                "HIGH" if hi else "low", pins_str(raw),
                "-" if hold_ms is None else "%.1fs" % (hold_ms / 1000), len(rises),
                ("sd %s %d rows" % (sd.name, sd.rows)) if sd.f is not None else
                ("sd idle" if sd.mounted else "no sd")))

        time.sleep_ms(2)


main()
