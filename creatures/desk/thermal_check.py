"""
thermal_check.py — look through the thermal unit and the ultrasound unit
together, without installing anything.

    cd creatures/desk
    ../../.venv/bin/mpremote mount . run thermal_check.py

It runs from the laptop over USB; the program on the board is untouched and
comes back at the next reset. Ctrl-C stops it.

Each second it prints one line:

    room 21.4C | warm YES area 96 at (15,9) +5.2C box 9,3..22,17 | range 612mm | 3.9 img/s

and on the screen a coarse picture: the warm shape as a box in the 32x24
view. Try: sit, lean back, stand, walk away, leave the chair pulled in,
put a hot mug down, open the laptop. The question for each is whether
"warm" and "range" together tell you from the chair.

The screen's left / right half cycles the threshold (1.5 / 2.5 / 4 / 6 C
above the room).
"""
import sys
import time

import M5
from machine import I2C, Pin

sys.path.insert(0, "lib")
sys.path.insert(0, "/remote/lib")
import thermal
import ultrasonic

M5.begin()
lcd = M5.Lcd
lcd.fillScreen(0)

bus, found = None, []
for scl, sda in ((1, 2), (2, 1)):            # the CoreS3 docs disagree: try both
    try:
        b = I2C(0, scl=Pin(scl), sda=Pin(sda), freq=400000)
        f = b.scan()
        print("port A scl=G{} sda=G{}: {}".format(scl, sda, [hex(a) for a in f]))
        if f:
            bus, found = b, f
            break
    except Exception as e:
        print("port A scl=G{} sda=G{}: {}".format(scl, sda, e))
if bus is None:
    print("nothing answers on Port A — check the hub and the cables")
    raise SystemExit

cam = thermal.Thermal(bus)
have_range = ultrasonic.ADDR in found
print("thermal 0x32:", "ok" if cam.ok else "MISSING",
      "| ultrasound 0x57:", "ok" if have_range else "MISSING")

DELTAS = (1.5, 2.5, 4.0, 6.0)
di = 1
S = 8                                         # screen px per thermal px
t_line = t_ping = time.ticks_ms()
pinged, mm, n0, touched = False, None, 0, False
while True:
    M5.update()
    now = time.ticks_ms()
    if M5.Touch.getCount():
        if not touched:
            touched = True
            di = (di + 1) % len(DELTAS)
            cam.set_delta(DELTAS[di])
    else:
        touched = False
    if have_range:
        try:
            if not pinged and time.ticks_diff(now, t_ping) > 80:
                ultrasonic.trigger(bus)
                pinged, t_ping = True, now
            elif pinged and time.ticks_diff(now, t_ping) >= ultrasonic.WAIT_MS:
                mm = ultrasonic.read(bus)
                pinged, t_ping = False, now
        except OSError as e:
            print("range error:", e)
            pinged = False
    try:
        fresh = cam.poll()
    except OSError as e:
        print("thermal error:", e)
        fresh = False
        time.sleep_ms(200)
    if fresh:
        w = cam.warm()
        lcd.fillRect(0, 0, 32 * S, 24 * S, 0x101010)
        if w["present"]:
            x0, y0, x1, y1 = w["box"]
            lcd.drawRect(x0 * S, y0 * S, (x1 - x0 + 1) * S, (y1 - y0 + 1) * S, 0xFFA000)
            lcd.fillCircle(int(w["cx"] * S), int(w["cy"] * S), 4, 0x00FFFF)
    if time.ticks_diff(now, t_line) >= 1000:
        w = cam.warm()
        fps = (cam.frames - n0) / 2.0          # two subpages make an image
        n0, t_line = cam.frames, now
        shape = ("warm YES area {} at ({:.0f},{:.0f}) +{:.1f}C box {},{}..{},{}"
                 .format(w["area"], w["cx"], w["cy"], w["excess_c"], *w["box"])
                 if w["present"] else "warm no ")
        line = "room {:.1f}C | {} | range {} | {:.1f} img/s | thr +{}C".format(
            w["ambient_c"], shape,
            "-" if mm is None else ("no echo" if mm == 0 else "{:.0f}mm".format(mm)),
            fps, DELTAS[di])
        print(line)
        lcd.fillRect(0, 24 * S + 4, 320, 40, 0)
        lcd.setCursor(4, 24 * S + 8)
        lcd.print("{:.1f}C {} {}".format(
            w["ambient_c"], "WARM {}px".format(w["area"]) if w["present"] else "-",
            "" if not mm else "{:.0f}mm".format(mm)))
    time.sleep_ms(5)
