"""Which SPI slot lets the SD card share the bus with the screen?

On the CoreS3 the screen and the TF slot share SCK 36 / MISO 35 / MOSI 37
(screen CS 3, card CS 4). machine.SDCard on the wrong slot re-muxes those
pins to a second controller and the screen goes dark for good until a
hard reset. This probe runs AS main.py from a power-on, so nothing has
touched the bus before it, and reports on the screen and in
/flash/sd_probe.txt:

    RED      boot ok, nothing mounted yet
    GREEN    slot 3 mounted and the screen survived  -> use slot=3
    ORANGE   slot 3 refused (error on screen); trying slot 2 next
    BLUE     slot 2 mounted and the screen survived  -> use slot=2
    stuck on the previous colour: THAT mount killed the screen

A counter ticks bottom-right while the screen is alive.

    mpremote connect /dev/ttyACM0 resume cp tools/sd_probe.py :/flash/main.py
    mpremote connect /dev/ttyACM0 reset
    ... watch the box for ~10 s ...
    mpremote connect /dev/ttyACM0 resume cat :/flash/sd_probe.txt
"""
import os
import time

import M5
from M5 import Lcd, Widgets
from machine import SDCard

PINS = dict(width=1, sck=36, miso=35, mosi=37, cs=4)
lines = []


def say(color, msg):
    lines.append(msg)
    print(msg)
    Lcd.fillScreen(color)
    Lcd.setFont(Widgets.FONTS.DejaVu12)
    Lcd.setTextColor(0xFFFFFF, color)
    y = 10
    for l in lines:
        Lcd.drawString(l[:44], 6, y)
        y += 16
    try:
        with open("/flash/sd_probe.txt", "w") as f:
            f.write("\n".join(lines) + "\n")
    except OSError:
        pass


def try_slot(slot):
    try:
        os.mount(SDCard(slot=slot, **PINS), "/sd")
        return "slot %d OK: %s" % (slot, os.listdir("/sd")[:4])
    except Exception as e:
        return "slot %d FAILED: %r" % (slot, e)


M5.begin()
try:
    Lcd.setBrightness(120)
except Exception:
    pass
say(0xFF0000, "boot ok, root %s" % os.listdir("/"))
time.sleep(2)

if "sd" in os.listdir("/"):
    say(0x00FF00, "/sd already mounted by the firmware")
else:
    r = try_slot(3)
    if "OK" in r:
        say(0x00FF00, r)
    else:
        say(0xFF8000, r)
        time.sleep(2)
        say(0x0000FF, try_slot(2))

for n in range(1, 9):
    Lcd.setTextColor(0xFFFFFF, 0x000000)
    Lcd.drawRightString("alive %d" % n, 314, 220)
    time.sleep(1)
print("done — the screen keeps its last frame; what colour is it?")
