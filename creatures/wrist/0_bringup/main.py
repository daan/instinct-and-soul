"""
wrist 0_bringup — a dashboard, no soul, no WiFi.

The H10 over BLE, the wrist IMU, a voice that chirps or breathes (haptic if
a DRV2605L answers, else the Unit-Synth, else the speaker), and a recording
on flash. The screen always shows what it is doing.

  touch LEFT half  (StickS3: BtnA)   MODE: off -> chirp -> breath -> off
            chirp    a chirp at YOUR heart's tempo (from the H10)
            breath   breathes at YOUR breathing rate (estimated from the
                     heart's sway); 6/min until it has an estimate
  touch RIGHT half (StickS3: BtnB)   MARK: a numbered marker in the recording
  BOOT WINDOW: for 15 s after boot on USB (3 s on battery) the firmware
  waits; touching the screen, or the laptop connecting (mpremote, flash,
  pull_recordings), drops to the REPL. A file /flash/norun always does.

Robust on purpose: every task restarts itself after an error and the error
is shown on screen and recorded; the reset cause of every boot is shown and
appended to /flash/rec/boots.txt (a brownout from the synth's current on
battery would show up there).

Records to /flash/rec/rNNN.csv (one file per boot, last 10 kept, saved
every 10 s):

  t_ms,kind,rr_ms,bpm,breath_per_min,rsa_per_min,move_dps,jolt_g,mode,note
    breath_per_min from the chest (H10 accelerometer), rsa_per_min from
    the heart's sway
    beat  one per heartbeat      tick  once a second (+ wrist movement)
    mark  you marked             mode  mode changed
    h10   strap state            boot  first row     err  a task failed
"""
import M5
from M5 import Widgets
import time
import sys

M5.begin()
D = M5.Display
try:
    D.setBrightness(100)       # UIFlow2 with "boot screen: no" leaves it at 0
except Exception:
    pass
W, H = D.width(), D.height()
BIG = W > 200                      # CoreS3 320x240; StickS3 is 135 wide

BLACK, WHITE, GREY, DIM = 0x000000, 0xFFFFFF, 0x888888, 0x444444
YELLOW, RED, CYAN, GREEN, BLUE, AMBER = (0xFFFF00, 0xFF3030, 0x00FFFF,
                                         0x30E060, 0x4080FF, 0xFFA000)
F_S = Widgets.FONTS.DejaVu18
F_M = Widgets.FONTS.DejaVu24
F_L = Widgets.FONTS.DejaVu40 if BIG else Widgets.FONTS.DejaVu24


def text(s, x, y, font=F_S, col=WHITE, w=None, h=None):
    """Clear a box, then draw. Fixed boxes = no flicker, no leftovers."""
    D.setFont(font)
    if w:
        D.fillRect(x, y, w, h or 24, BLACK)
    D.setTextColor(col, BLACK)
    D.drawString(str(s), x, y)


# ── boot: a window in which the firmware does NOT start ──────────────────
# On USB it waits 15 s, on battery 3 s. In that window:
#   - touch the screen (StickS3: BtnA)  -> REPL
#   - the laptop connects (mpremote / flash / pull_recordings send Ctrl-C,
#     which interrupts this loop)       -> REPL
#   - a file /flash/norun exists        -> REPL, always (delete it to run)
# Nothing heavy (BLE, synth, tasks) has started yet, so USB stays free.
class _Stop(Exception):
    pass


def _repl(why):
    # NOT sys.exit(): in main.py that soft-resets, which re-runs main.py and
    # drops USB. An uncaught exception just ends main.py at the REPL.
    D.fillScreen(BLACK)
    text("REPL", 8, 8, F_M, YELLOW)
    text(why, 8, 44, F_S, WHITE)
    text("firmware stopped", 8, 70, F_S, GREY)
    raise _Stop(why)


try:
    _usb = M5.Power.getVBUSVoltage() > 4000
except Exception:
    _usb = True
try:
    import os as _os
    if "norun" in _os.listdir("/flash"):
        _repl("/flash/norun exists")
except OSError:
    pass

BOOT_S = 15 if _usb else 3
D.fillScreen(BLACK)
text("wrist 0_bringup", 8, 8, F_M, CYAN)
text("touch: REPL", 8, 44, F_S, WHITE)
text("laptop can connect now" if _usb else "on battery", 8, 70, F_S, GREY)
try:
    for i in range(BOOT_S * 10):
        M5.update()
        if M5.BtnA.isPressed() or M5.Touch.getCount() > 0:
            _repl("touched at boot")
        if i % 10 == 0:
            text("{} ".format(BOOT_S - i // 10), W - 40, 8, F_M, GREY, 40, 28)
        time.sleep(0.1)
except KeyboardInterrupt:
    _repl("laptop connected")
except _Stop:
    raise

import asyncio  # noqa: E402
import math  # noqa: E402
import os  # noqa: E402
import machine  # noqa: E402
from M5 import Imu  # noqa: E402

for _p in ("/flash/lib", "lib"):   # `flash` puts libraries in /flash/lib
    if _p not in sys.path:
        sys.path.append(_p)

MODES = ("off", "chirp", "breath")
MODE_COL = {"off": GREY, "chirp": BLUE, "breath": GREEN}
FALLBACK_BPM = 60
FALLBACK_BREATH_S = 10.0
KEEP_RECS = 10
IMU_MS = 20
USE_SYNTH = True        # Unit-Synth on the Grove port (unless a haptic answers)
BREATH_INVERT = True    # the chest signal runs opposite: True = swell on the IN-breath
                        # (bench 2026-12-02, H10 worn normally)
FOLLOW_MIN_AMP = 2.0    # mG: chest signal needed before following live
FOLLOW_SMOOTH_S = 0.25  # smoothing of the live level
TURN = 0.08             # level must move this far back to count as a turn

state = {"mode": "off", "h10": "starting", "marks": 0, "err": "",
         "beats": 0, "move": 0.0, "follow": False, "follow_lvl": 0.0,
         "follow_in": True}

_CAUSES = {getattr(machine, n, -99): n for n in (
    "PWRON_RESET", "HARD_RESET", "WDT_RESET", "DEEPSLEEP_RESET",
    "SOFT_RESET", "BROWN_OUT_RESET")}
CAUSE = _CAUSES.get(machine.reset_cause(), str(machine.reset_cause()))


def fail(where, e):
    msg = "{}: {}".format(where, repr(e))[:60]
    state["err"] = msg
    print("ERR", msg)
    try:
        sys.print_exception(e)
        row("err", note=msg.replace(",", ";"))
    except Exception:
        pass


# ── the parts ────────────────────────────────────────────────────────────
text("starting...", 8, 80, F_S, GREY)
try:
    from h10 import H10
    from breath import Breath
    from voice import Voice
except Exception as e:
    text("IMPORT FAILED", 8, 110, F_M, RED)
    text(repr(e)[:40], 8, 140, F_S, RED)
    raise

h10 = H10()
br = Breath()
try:
    voice = Voice(synth=USE_SYNTH)
except Exception as e:
    print("voice:", e)
    voice = Voice(hap=None, synth=False)


# ── record ───────────────────────────────────────────────────────────────
HEADER = ("t_ms,kind,rr_ms,bpm,breath_per_min,rsa_per_min,move_dps,jolt_g,"
          "mode,note\n")


def breath_rate():
    """Breaths/min: from the chest (H10 accelerometer) if it has one, else
    from the heart's sway (RSA)."""
    if h10.connected and h10.breath_per_min:
        return h10.breath_per_min
    return br.per_min


def _open_rec():
    try:
        os.mkdir("/flash/rec")
    except OSError:
        pass
    names = sorted(n for n in os.listdir("/flash/rec")
                   if n.startswith("r") and n.endswith(".csv"))
    for n in names[:-(KEEP_RECS - 1)] if len(names) >= KEEP_RECS else []:
        os.remove("/flash/rec/" + n)
    k = (int(names[-1][1:4]) + 1) % 1000 if names else 0
    name = "r{:03d}.csv".format(k)
    f = open("/flash/rec/" + name, "w")
    f.write(HEADER)
    with open("/flash/rec/boots.txt", "a") as b:
        b.write("{} {} {}\n".format(name, CAUSE, voice.kind))
    return f, name


rec, rec_name = _open_rec()
_last_flush = [time.ticks_ms()]


def row(kind, t=None, rr="", move="", jolt="", note=""):
    t = time.ticks_ms() if t is None else t
    chest = h10.breath_per_min if h10.connected else None
    rec.write("{},{},{},{},{},{},{},{},{},{}\n".format(
        t, kind, rr, h10.bpm or "",
        "" if chest is None else "{:.1f}".format(chest),
        "" if br.per_min is None else "{:.1f}".format(br.per_min),
        move, jolt, state["mode"], note))
    if time.ticks_diff(time.ticks_ms(), _last_flush[0]) > 10000:
        rec.flush()
        _last_flush[0] = time.ticks_ms()


def on_rr(rr, t):
    try:
        br.push(rr, t)
        state["beats"] += 1
        row("beat", t, rr=rr)
    except Exception as e:
        fail("beat", e)


def on_state(s):
    state["h10"] = s
    try:
        row("h10", note=s)
        rec.flush()             # so a freeze still leaves the last state
    except Exception as e:
        fail("h10 row", e)


h10.on_rr = on_rr
h10.on_state = on_state


# ── tasks ────────────────────────────────────────────────────────────────
async def guarded(name, fn):
    """Run a task forever; on an error show it, wait, start it again."""
    while True:
        try:
            await fn()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            fail(name, e)
            await asyncio.sleep_ms(1000)


wrist = {"g_sum": 0.0, "n": 0, "jolt": 0.0}


async def imu_task():
    while True:
        g = Imu.getGyro()
        a = Imu.getAccel()
        wrist["g_sum"] += math.sqrt(g[0] * g[0] + g[1] * g[1] + g[2] * g[2])
        wrist["n"] += 1
        j = abs(math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]) - 1.0)
        if j > wrist["jolt"]:
            wrist["jolt"] = j
        await asyncio.sleep_ms(IMU_MS)


async def tick_task():
    while True:
        await asyncio.sleep_ms(1000)
        n = wrist["n"]
        state["move"] = wrist["g_sum"] / n if n else 0.0
        row("tick", move="{:.1f}".format(state["move"]),
            jolt="{:.2f}".format(wrist["jolt"]))
        wrist["g_sum"], wrist["n"], wrist["jolt"] = 0.0, 0, 0.0


def set_mode(m):
    state["mode"] = m
    try:
        voice.stop()
    except Exception as e:
        fail("stop", e)
    row("mode", note=m)
    print("mode:", m)


def mark():
    state["marks"] += 1
    row("mark", note=state["marks"])
    rec.flush()
    print("mark", state["marks"])
    try:
        if voice.synth:
            voice.synth.note(6, 96, 120, 50)
        elif voice.hap:
            voice.hap.play(24)
        else:
            voice.spk.tone(3000, 40)
    except Exception as e:
        fail("mark ack", e)


_touch = {"down": False}


async def touch_task():
    while True:
        M5.update()
        a, b = M5.BtnA.wasPressed(), M5.BtnB.wasPressed()
        down = M5.Touch.getCount() > 0
        if down and not _touch["down"]:
            if M5.Touch.getX() < W // 2:
                a = True
            else:
                b = True
        _touch["down"] = down
        if a:
            set_mode(MODES[(MODES.index(state["mode"]) + 1) % len(MODES)])
        if b:
            mark()
        await asyncio.sleep_ms(40)


async def perform_task():
    next_beat = time.ticks_ms()
    while True:
        mode = state["mode"]
        if mode == "chirp":
            bpm = h10.bpm if (h10.connected and h10.bpm) else FALLBACK_BPM
            period = int(60000 / max(30, min(200, bpm)))
            wait = time.ticks_diff(next_beat, time.ticks_ms())
            if wait > 0:
                await asyncio.sleep_ms(min(wait, 100))
                continue
            next_beat = time.ticks_add(time.ticks_ms(), period)
            await voice.chirp()
        elif mode == "breath":
            if h10.connected and h10.breath_amp >= FOLLOW_MIN_AMP:
                await follow_breath()       # live, until the signal goes
            else:
                # fixed breaths until the chest signal is there; then cut the
                # breath short and go live at once
                per_min = breath_rate()
                state["follow"] = False
                t = asyncio.create_task(
                    voice.breath(60.0 / per_min if per_min else FALLBACK_BREATH_S))
                while not t.done():
                    if state["mode"] != "breath" or (
                            h10.connected and h10.breath_amp >= FOLLOW_MIN_AMP):
                        voice.stop()
                        break
                    await asyncio.sleep_ms(200)
                try:
                    await t
                except Exception:
                    pass
        else:
            await asyncio.sleep_ms(100)


async def follow_breath():
    """BREATH, live: the pad's loudness is your chest, ~50 times a second.
    Samples arrive from the strap in batches; play them out at their own
    rate, keeping the backlog small, so it lags you by about one batch."""
    state["follow"] = True
    q = h10.wave_q
    del q[:]
    lvl, peak_lvl, trough_lvl, rising = 0.5, 0.5, 0.5, True
    last = time.ticks_ms()
    try:
        while state["mode"] == "breath" and h10.connected \
                and h10.breath_amp >= FOLLOW_MIN_AMP * 0.5:
            now = time.ticks_ms()
            dt = time.ticks_diff(now, last) / 1000
            last = now
            n = max(1, int(dt * 50))
            if len(q) > 40:                 # fallen behind: skip ahead
                n += len(q) - 40
            w = None
            for _ in range(min(n, len(q))):
                w = q.pop(0)
            if w is not None:
                if BREATH_INVERT:
                    w = -w
                target = 0.5 + 0.5 * w / (1.5 * max(h10.breath_amp, 0.1))
                target = max(0.0, min(1.0, target))
                lvl += (target - lvl) * min(1.0, dt / FOLLOW_SMOOTH_S)
                if rising:
                    peak_lvl = max(peak_lvl, lvl)
                    if lvl < peak_lvl - TURN:   # past the top: breathing out
                        rising, trough_lvl = False, lvl
                else:
                    trough_lvl = min(trough_lvl, lvl)
                    if lvl > trough_lvl + TURN:  # past the bottom: breathing in
                        rising, peak_lvl = True, lvl
                state["follow_lvl"], state["follow_in"] = lvl, rising
                voice.follow(lvl, rising)
                state["fn"] = state.get("fn", 0) + 1
                if state["fn"] % 25 == 0:       # twice a second, for the laptop
                    print("follow {} {:3.0f}% amp {:.1f} q {}".format(
                        "IN " if rising else "out", lvl * 100, h10.breath_amp, len(q)))
            await asyncio.sleep_ms(20)
    finally:
        voice.follow_off()
        state["follow"] = False


# ── the dashboard ────────────────────────────────────────────────────────
def frame():
    D.fillScreen(BLACK)
    if BIG:
        D.drawLine(W // 2, H - 34, W // 2, H, DIM)
        D.drawLine(0, H - 34, W, H - 34, DIM)
        text("MODE", W // 4 - 26, H - 28, F_S, GREY)
        text("MARK", 3 * W // 4 - 26, H - 28, F_S, GREY)


async def screen_task():
    frame()
    lw = W - 16
    while True:
        m = state["mode"]
        text(m.upper(), 8, 4, F_M, MODE_COL[m], 150, 28)
        text(voice.kind, W - 90 if BIG else 8, 8 if BIG else 30, F_S, GREY,
             90 if BIG else lw, 22)
        y = 36 if BIG else 52
        if h10.connected and h10.bpm:
            text("{}".format(h10.bpm), 8, y, F_L, RED, 120, 44)
            text("bpm", 8 + (110 if BIG else 50), y + 14, F_S, GREY)
        else:
            text("--", 8, y, F_L, DIM, 120, 44)
        y2 = y + (6 if BIG else 46)
        x2 = 170 if BIG else 8
        text("H10 " + state["h10"][:20], x2, y2, F_S,
             GREEN if h10.connected else AMBER, W - x2, 22)
        text("beats {}".format(state["beats"]), x2, y2 + 22, F_S, GREY,
             W - x2, 22)
        y = y + 52 if BIG else y2 + 48
        if state["follow"]:
            s, col = "LIVE {} {:3.0f}%  {:.1f}/min".format(
                "in " if state["follow_in"] else "out", state["follow_lvl"] * 100,
                h10.breath_per_min or 0), GREEN
        elif h10.connected and h10.breath_per_min:
            s, col = "breath {:.1f}/min chest".format(h10.breath_per_min), CYAN
        elif br.per_min:
            s, col = "breath {:.1f}/min heart".format(br.per_min), CYAN
        else:
            s, col = "breath --  (learning)", DIM
        text(s, 8, y, F_S, col, lw, 22)
        text("sway {:.0f} ms   wrist {:.0f} dps".format(br.sway_ms, state["move"]),
             8, y + 24, F_S, GREY, lw, 22)
        try:
            bat = M5.Power.getBatteryVoltage()
            vbus = M5.Power.getVBUSVoltage()
            pw = "bat {:.2f}V  {}".format(bat / 1000,
                                          "USB" if vbus > 4000 else "battery")
        except Exception:
            pw = "power ?"
        text(pw, 8, y + 48, F_S, GREY, lw, 22)
        text("{}  marks {}  {}".format(rec_name, state["marks"], CAUSE[:12]),
             8, y + 72, F_S, DIM, lw, 22)
        text(state["err"][:34], 8, y + 96, F_S, RED, lw, 22)
        await asyncio.sleep_ms(500)


WDT_S = 20     # if the whole loop stalls this long, the chip resets itself
               # (boot reason then reads WDT_RESET) instead of freezing


async def watchdog_task():
    wdt = machine.WDT(timeout=WDT_S * 1000)
    while True:
        wdt.feed()
        await asyncio.sleep_ms(2000)


async def main():
    row("boot", note="voice={} cause={}".format(voice.kind, CAUSE))
    rec.flush()
    for name, fn in (("imu", imu_task), ("tick", tick_task),
                     ("touch", touch_task), ("screen", screen_task),
                     ("h10", h10.run), ("voice", perform_task),
                     ("watchdog", watchdog_task)):
        asyncio.create_task(guarded(name, fn))
    while True:
        await asyncio.sleep(3600)


try:
    asyncio.run(main())
finally:
    try:
        voice.stop()
        rec.close()
    except Exception:
        pass
