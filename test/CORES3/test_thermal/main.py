"""
test_thermal/main.py — M5 Thermal2 unit (MLX90640) probe for the CORES3,
on Grove Port A, as a candidate replacement for the desk's PIR.

Flash with:
    flash test/CORES3/test_thermal

Wiring: Thermal2 on Grove Port A (the red port, where the desk's PIR sits),
SCL=G1 / SDA=G2, driven as SoftI2C (see below for why not hardware I2C).
Screen rotated 180 degrees (rotation 3), as the desk hangs in its fixture.

The Thermal2 is not a bare MLX90640: an onboard MCU exposes a register map
at 0x32 (protocol as in test/STICKS3/test_thermal, which this is a port of):

    0x04..0x05  device id, expect 0x90 0x64
    0x0B        refresh rate 0..7 = 0.5,1,2,4,8,16,32,64 Hz (per subpage)
    0x6E        refresh ctrl: bit0 = new data ready; write 0 to re-arm
    0x6F        subpage (0/1) of the data currently in the buffer
    0x70..0x7F  overview: median, avg, most-diff+x,y, lowest+x,y, highest+x,y
    0x80..      384 x u16 LE raw = ONE subpage, chessboard interleave
    temp in C = raw / 128 - 64

What it shows (the desk question is "is someone sitting there, even still"):
- the 32x24 image at 7x, ironbow, autoscaled; white box = hottest pixel
- min / median / max, and WARM = pixels more than DELTA_C above the median —
  the crude presence number to watch while you sit still, lean back, leave
- one serial line per second with the same numbers
- touch the screen to cycle DELTA_C through DELTAS
"""

import M5
import time
import struct
from machine import Pin, SoftI2C

M5.begin()
M5.Display.setRotation(3)   # 180 from stock, like the desk in its Lego fixture

W = M5.Widgets
F = W.FONTS
D = M5.Display

ADDR = 0x32
SCALE = 7               # 32x24 -> 224x168
IMG_X = 4
IMG_Y = 32
TXT_X = IMG_X + 32 * SCALE + 8   # right-hand column, x = 236

DELTAS = (1.5, 2.5, 4.0, 6.0)    # C above the frame median
delta_i = 1

W.fillScreen(0x000000)
W.Label("test_thermal  CORES3 port A", 4, 4, 1.0, 0xFFFFFF, 0x000000, F.DejaVu18)
lbl_status = W.Label("probing 0x32...", 4, 210, 1.0, 0x66ff66, 0x000000, F.DejaVu12)

# ── the unit on Port A: SoftI2C, SCL=G1 / SDA=G2 ────────────────────────────
# Bench 2026-12-09: found at scl=G1 sda=G2. Hardware I2C(1) found it too, but
# the first frame read then died with OSError 259 — M5's driver uses that
# port for the internal bus and the first M5.update() took it back. SoftI2C
# owns no hardware port, so it can't collide with M5 here or with the desk
# runtime's I2C(0) takeover of the internal bus.
SCL, SDA = 1, 2
i2c = SoftI2C(scl=Pin(SCL), sda=Pin(SDA), freq=400000)
found = i2c.scan()
print("test_thermal: scl=G{} sda=G{} scan: {}".format(SCL, SDA, [hex(a) for a in found]))
if ADDR not in found:
    lbl_status.setText("no 0x32 on port A — check the cable")
    print("test_thermal: Thermal2 NOT FOUND on Port A")
    while True:
        M5.update()
        time.sleep_ms(200)
pins = (SCL, SDA)

dev = i2c.readfrom_mem(ADDR, 0x04, 2)
print("test_thermal: FOUND at scl=G{} sda=G{}, device id {:02x} {:02x} (expect 90 64)".format(
    pins[0], pins[1], dev[0], dev[1]))

# 8 Hz per subpage -> ~4 full frames/s, the robot dog's setting.
i2c.writeto_mem(ADDR, 0x0B, b"\x04")
i2c.writeto_mem(ADDR, 0x6E, b"\x00")   # arm data-ready

lbl_status.setText("id {:02x}{:02x}  scl=G{} sda=G{}  8Hz".format(
    dev[0], dev[1], pins[0], pins[1]))

lbl_max = W.Label("", TXT_X, 36, 1.0, 0xff8844, 0x000000, F.DejaVu12)
lbl_med = W.Label("", TXT_X, 54, 1.0, 0xffffff, 0x000000, F.DejaVu12)
lbl_min = W.Label("", TXT_X, 72, 1.0, 0x44aaff, 0x000000, F.DejaVu12)
lbl_dlt = W.Label("", TXT_X, 102, 1.0, 0xaaaaaa, 0x000000, F.DejaVu12)
lbl_warm = W.Label("", TXT_X, 120, 1.0, 0xffff44, 0x000000, F.DejaVu18)
lbl_fps = W.Label("", TXT_X, 150, 1.0, 0xaaaaaa, 0x000000, F.DejaVu12)


def build_palette(n=64):
    """Ironbow-ish: black -> purple -> red -> orange -> yellow -> white."""
    stops = [(0x00, 0x00, 0x00), (0x30, 0x00, 0x70), (0x90, 0x10, 0x90),
             (0xD0, 0x30, 0x00), (0xFF, 0xA0, 0x00), (0xFF, 0xFF, 0x40),
             (0xFF, 0xFF, 0xFF)]
    segs = len(stops) - 1
    pal = []
    for i in range(n):
        f = i * segs / (n - 1)
        s = min(segs - 1, int(f))
        t = f - s
        r0, g0, b0 = stops[s]
        r1, g1, b1 = stops[s + 1]
        pal.append((int(r0 + (r1 - r0) * t) << 16)
                   | (int(g0 + (g1 - g0) * t) << 8)
                   | int(b0 + (b1 - b0) * t))
    return pal


PAL = build_palette()
TOP = len(PAL) - 1


def celsius(raw):
    return raw / 128 - 64


frame = [0] * 768        # full frame, both subpages, for the WARM count
disp_lo = None
disp_hi = None
subpages = 0
last_stat = time.ticks_ms()
was_touched = False

while True:
    M5.update()

    touched = M5.Touch.getCount() > 0
    if touched and not was_touched:
        delta_i = (delta_i + 1) % len(DELTAS)
    was_touched = touched

    ctrl = i2c.readfrom_mem(ADDR, 0x6E, 2)   # [refresh ctrl, subpage]
    if not (ctrl[0] & 0x01):
        time.sleep_ms(5)
        continue
    subpage = ctrl[1] & 1

    ov = struct.unpack("<HHHBBHBBHBB", i2c.readfrom_mem(ADDR, 0x70, 16))
    med = ov[0]
    lo_raw, hi_raw = ov[5], ov[8]
    hot_x, hot_y = ov[9], ov[10]

    buf = i2c.readfrom_mem(ADDR, 0x80, 768)
    i2c.writeto_mem(ADDR, 0x6E, b"\x00")     # re-arm

    if disp_lo is None:
        disp_lo, disp_hi = lo_raw, hi_raw
    else:
        disp_lo += (lo_raw - disp_lo) * 0.2
        disp_hi += (hi_raw - disp_hi) * 0.2
    span = disp_hi - disp_lo
    if span < 256:          # >= 2 C, so a flat scene doesn't amplify noise
        span = 256

    vals = struct.unpack("<384H", buf)
    k = TOP / span
    lo = disp_lo
    fill = D.fillRect
    for i in range(384):
        y = i >> 4
        x = ((i & 15) << 1) + ((y & 1) != subpage)
        v = vals[i]
        frame[(y << 5) + x] = v
        lvl = int((v - lo) * k)
        if lvl < 0:
            lvl = 0
        elif lvl > TOP:
            lvl = TOP
        fill(IMG_X + x * SCALE, IMG_Y + y * SCALE, SCALE, SCALE, PAL[lvl])

    D.drawRect(IMG_X + hot_x * SCALE, IMG_Y + hot_y * SCALE, SCALE, SCALE, 0xFFFFFF)

    subpages += 1
    now = time.ticks_ms()
    dt = time.ticks_diff(now, last_stat)
    if dt >= 1000:
        fps = subpages * 500.0 / dt          # 2 subpages = 1 full frame
        thr = med + int(DELTAS[delta_i] * 128)
        warm = 0
        for v in frame:
            if v > thr:
                warm += 1
        lbl_max.setText("max {:5.1f} C".format(celsius(hi_raw)))
        lbl_med.setText("med {:5.1f} C".format(celsius(med)))
        lbl_min.setText("min {:5.1f} C".format(celsius(lo_raw)))
        lbl_dlt.setText("delta {:.1f} C".format(DELTAS[delta_i]))
        lbl_warm.setText("warm {:3d}px ".format(warm))
        lbl_fps.setText("{:.1f} fps  hot {},{}".format(fps, hot_x, hot_y))
        print("test_thermal: min={:.1f} med={:.1f} max={:.1f} warm={} (d={}) hot=({},{}) fps={:.1f}".format(
            celsius(lo_raw), celsius(med), celsius(hi_raw), warm, DELTAS[delta_i],
            hot_x, hot_y, fps))
        subpages = 0
        last_stat = now
