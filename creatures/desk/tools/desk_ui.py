"""M5Stack CoreS3 (UIFlow2 MicroPython) desk controller UI for the idasen port.

Screen (320x240):
    status bar   height, connection state
    two big preset buttons          tap = move there; tap while moving = stop
    two small "SET" buttons         save the current height into that preset
    event line                      last event from the library

Install (see tools/README.md):
    mpremote connect /dev/ttyACM0 resume cp tools/desk_ui.py :/flash/apps/desk.py
Presets are kept in /flash/desk_presets.json.
"""

import asyncio
import json
import network

import M5
from M5 import Lcd, Touch, Widgets

from idasen import IdasenDesk

DESK_MAC = None        # e.g. "EF:30:73:69:A5:FD"; None = scan for "Desk ..."
DESK_ADDR_TYPE = 1     # 1 = random (Linak), only used together with DESK_MAC
DISABLE_WIFI = False   # True: turn WiFi off while running (not needed for BLE)
PRESETS_PATH = "/flash/desk_presets.json"
DEFAULT_PRESETS = [0.70, 1.10]

BG, BAR, TXT, DIM = 0x101418, 0x1E2630, 0xFFFFFF, 0x8A97A8
GREEN, RED, AMBER = 0x3CC46A, 0xE05555, 0xE0A030
BTN = [0x2F6FBF, 0x8C4FBF]         # preset button colours
BTN_SET = 0x3A4656

W, H = 320, 240
BAR_H = 40
BIG = [(6, 48, 152, 100), (162, 48, 152, 100)]        # x, y, w, h
SMALL = [(6, 156, 152, 40), (162, 156, 152, 40)]
EVENT_Y = 206


def load_presets():
    try:
        p = json.load(open(PRESETS_PATH))
        if len(p) == 2:
            return [float(x) for x in p]
    except Exception:
        pass
    return list(DEFAULT_PRESETS)


def save_presets(p):
    try:
        with open(PRESETS_PATH, "w") as f:
            json.dump(p, f)
    except Exception as e:
        print("presets not saved: %r" % e)


class UI:
    def __init__(self, desk, presets):
        self.desk = desk
        self.presets = presets
        self.status = "connecting ..."
        self.event = ""
        self.flash = None          # (index, until_ms) for a SET confirmation
        self._last = None          # last drawn (height, status, phase, moving)
        self._touch_down = False
        M5.begin()
        Lcd.setRotation(1) if Lcd.width() < Lcd.height() else None
        Lcd.fillScreen(BG)
        self.draw_all()

    # ---- drawing -----------------------------------------------------------

    def text(self, s, x, y, font, color, center=False, bg=None):
        Lcd.setFont(font)
        Lcd.setTextColor(color, BG if bg is None else bg)
        if center:
            Lcd.drawCenterString(s, x, y)
        else:
            Lcd.drawString(s, x, y)

    def draw_bar(self):
        d = self.desk
        Lcd.fillRect(0, 0, W, BAR_H, BAR)
        h = "%.3f m" % d.height if d.height is not None else "-.--- m"
        self.text(h, 8, 6, Widgets.FONTS.DejaVu24, TXT, bg=BAR)
        ok = d.is_connected
        Lcd.fillCircle(W - 14, BAR_H // 2, 7, GREEN if ok else RED)
        st = self.status if not ok else ("moving" if d.is_moving else d.phase)
        Lcd.setFont(Widgets.FONTS.DejaVu12)
        Lcd.setTextColor(DIM, BAR)
        Lcd.drawRightString(st, W - 28, 14)

    def draw_big(self, i):
        x, y, w, h = BIG[i]
        Lcd.fillRoundRect(x, y, w, h, 10, BTN[i])
        self.text("%d" % (i + 1), x + 12, y + 8, Widgets.FONTS.DejaVu18, 0xDDDDDD, bg=BTN[i])
        self.text("%.2f m" % self.presets[i], x + w // 2, y + 36, Widgets.FONTS.DejaVu40, TXT,
                  center=True, bg=BTN[i])

    def draw_small(self, i, active=False):
        x, y, w, h = SMALL[i]
        c = AMBER if active else BTN_SET
        Lcd.fillRoundRect(x, y, w, h, 8, c)
        self.text("SET %d = here" % (i + 1), x + w // 2, y + 12, Widgets.FONTS.DejaVu12, TXT,
                  center=True, bg=c)

    def draw_event(self):
        Lcd.fillRect(0, EVENT_Y, W, H - EVENT_Y, BG)
        self.text(self.event[:44], 8, EVENT_Y + 10, Widgets.FONTS.DejaVu12, DIM)

    def draw_all(self):
        self.draw_bar()
        for i in range(2):
            self.draw_big(i)
            self.draw_small(i)
        self.draw_event()

    # ---- input ---------------------------------------------------------------

    def hit(self, x, y):
        for i, (bx, by, bw, bh) in enumerate(BIG):
            if bx <= x < bx + bw and by <= y < by + bh:
                return ("go", i)
        for i, (bx, by, bw, bh) in enumerate(SMALL):
            if bx <= x < bx + bw and by <= y < by + bh:
                return ("set", i)
        return None

    def on_tap(self, x, y):
        act = self.hit(x, y)
        if not act or not self.desk.is_connected:
            return
        kind, i = act
        if kind == "go":
            if self.desk.is_moving:
                asyncio.create_task(self.desk.stop())
            else:
                asyncio.create_task(self.move(self.presets[i]))
        elif kind == "set" and self.desk.height is not None and not self.desk.is_moving:
            self.presets[i] = round(self.desk.height, 3)
            save_presets(self.presets)
            self.draw_big(i)
            self.draw_small(i, active=True)
            self.flash = (i, 40)       # ticks until the button returns to normal
            self.event = "preset %d = %.3f m" % (i + 1, self.presets[i])
            self.draw_event()

    async def move(self, target):
        result = await self.desk.move_to_target(target)
        print("move ->", result, "at %.3f m" % self.desk.height)

    def on_event(self, name, info):
        t = info.pop("t")
        text = "  ".join("%s=%s" % kv for kv in info.items())
        print("[%8.2f] %-12s %s" % (t, name, text))
        short = {"manual_move": "manual %s -> %s m" % (info.get("from_m"), info.get("to_m")),
                 "interrupted": "INTERRUPTED at %s m" % info.get("at_m"),
                 "move_end": "%s at %s m" % (info.get("result"), info.get("to_m")),
                 "move_start": "moving to %s m" % info.get("target_m"),
                 "obstacle": "obstacle? bounce %s mm" % info.get("delta_mm")}
        self.event = short.get(name, name)
        self.draw_event()

    async def run(self):
        d = self.desk
        while True:
            M5.update()
            down = Touch.getCount() > 0
            if down and not self._touch_down:
                self.on_tap(Touch.getX(), Touch.getY())
            self._touch_down = down
            if self.flash:
                i, n = self.flash
                if n <= 0:
                    self.draw_small(i)
                    self.flash = None
                else:
                    self.flash = (i, n - 1)
            state = (d.height, self.status, d.phase, d.is_moving, d.is_connected)
            if state != self._last:
                self._last = state
                self.draw_bar()
            await asyncio.sleep(0.03)


async def main():
    if DISABLE_WIFI:
        network.WLAN(network.STA_IF).active(False)
    desk = IdasenDesk(DESK_MAC, DESK_ADDR_TYPE if DESK_MAC else None)
    ui = UI(desk, load_presets())
    desk.on_event = ui.on_event
    loop = asyncio.create_task(ui.run())
    while True:
        try:
            ui.status = "connecting ..."
            await desk.connect()
            ui.status = "connected"
            print("connected %s at %.3f m" % (desk.mac, desk.height))
            while desk.is_connected:
                await asyncio.sleep(0.5)
            ui.event = "disconnected, reconnecting"
            ui.draw_event()
        except Exception as e:
            ui.status = "connect failed"
            ui.event = "%r" % e
            ui.draw_event()
            print("connect failed:", repr(e))
            await asyncio.sleep(5)


asyncio.run(main())
