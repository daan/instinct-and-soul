"""
main.py — the pebble runtime: M5StickS3 + Grove Unit-Synth (SAM2695).

A pebble lies on a table until a person picks it up. Its only sense is the
IMU (being handled, felt from the inside); its voice is the synth.

Lineage: kata_master's synth runtime + tilt's link (IV: version tags, TIME:
clock, an unsynced journal replayed on reconnect, a heartbeat that sends once
per interval) + one new duty:

  EPISODES AND SWAPS BELONG TO THE BODY. lib/rest.py decides handled vs at
  rest, with numbers only the firmware sets. Every handling episode is
  journalled (EPISODE:), and a rewrite from the spine lands ONLY at rest —
  arriving mid-handling it waits (SWAP:). So each episode is lived by exactly
  one version of the instinct, and the conditions stay comparable.

  Only VERSIONED deploys (preceded by IV: — the spine's) are gated, and only
  once a versioned instinct is running: the first instinct of a boot or a
  session lands at once, and the tuner's recipes (no IV:) always land at once.

  The episode frame is the EXPERIMENT'S, not a sense offered to the
  creature: the instinct reads the same raw IMU and builds its own sense of
  being handled. Each episode is also measured the same way every time and
  sent as STAT: — the experimenter's record, kept out of the soul's journal.

Runtime provides to instinct code:
  send(msg), reflect(reason), asyncio, time, math, M5, Imu, Synth,
  Calc (a subset, incl. Madgwick and Tremor), mem (ONE plain dict, survives
  hot-swaps), IV (this instinct's version)

Device-side libraries flashed to /lib:
  synth.py  -> Sam2695Synth
  calc.py   -> Calc (streaming signal toolkit)
  rest.py   -> Rest (the episode frame; CPython-tested by smoke_pebble.py)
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

# ── Watchdog and breadcrumb ─────────────────────────────────────────────────
# On 2026-12-09 the pebble froze mid-hold BELOW Python (no CRASH:, no reboot,
# deaf to Ctrl-C, a note left hanging). So: a hardware watchdog, fed by
# heartbeat(), restarts a body that stops; and before each call that could
# block forever we leave a crumb in RTC memory, which survives the restart.
# The next BOOT: line then reads cause=WDT stuck=<crumb>.
# The watchdog CANNOT be stopped once started. Tools that interrupt this
# program must stretch it first: machine.WDT(timeout=600000) (flash does).
WDT_S = 15
_RTC = machine.RTC()
_stuck = _RTC.memory()      # where the previous life was when it ended
_RTC.memory(b"")
_crumb = _RTC.memory        # _crumb(b"send") ... _crumb(b"")   (~5 us each)
_wdt = None

M5.begin()

# UIFlow firmware doesn't put /flash/lib on sys.path by default.
import sys as _sys
if "/flash/lib" not in _sys.path:
    _sys.path.insert(0, "/flash/lib")

# Bail-out: hold BtnA during the first 3s after boot to drop to REPL.
Widgets.fillScreen(0x000000)
Widgets.Label("hold BtnA for REPL", 5, 10, 1.0, 0xFFFFFF, 0x000000, Widgets.FONTS.DejaVu18)
for _ in range(30):
    M5.update()
    if M5.BtnA.isPressed():
        Widgets.fillScreen(0x000000)
        Widgets.Label("REPL", 5, 10, 1.0, 0xFFFF00, 0x000000, Widgets.FONTS.DejaVu18)
        # an uncaught error, NOT sys.exit(): on UIFlow2 sys.exit() in main.py
        # soft-resets and re-runs main.py (a reboot loop, no REPL)
        raise RuntimeError("BtnA held at boot: stopped for the REPL")
    time.sleep(0.1)

# Cold-start fault (seen 3, 8 and 9 Dec 2026): after a power-on the IMU can
# read exact zeros until the board is reset. Restart ONCE: after
# machine.reset() the cause is HARD, not PWRON, so this cannot loop.
if _rc == machine.PWRON_RESET:
    _dead = True
    for _ in range(5):
        if any(Imu.getAccel()) or any(Imu.getGyro()):
            _dead = False
            break
        time.sleep(0.1)
    if _dead:
        print("imu: all zeros after power-on, restarting once")
        Widgets.fillScreen(0x000000)
        Widgets.Label("IMU zero: restart", 5, 10, 1.0, 0xFFFF00, 0x000000, Widgets.FONTS.DejaVu18)
        time.sleep(1)
        machine.reset()

import network
import uasyncio as asyncio
import usocket as socket
import ubinascii
import uos
import math

from synth import Sam2695Synth
from calc import Calc as _Calc
import rest as _rest

try:
    # On battery the Grove 5V rail can stay off until asked; the synth lives on it.
    M5.Power.setExtOutput(True)
except Exception as e:
    print("synth: setExtOutput failed (fine on USB):", e)

SYNTH_VOLUME = 127  # GM master volume 0..127 — full: the pad was inaudible at 75 (2026-12-03)

try:
    Synth = Sam2695Synth()
    Synth.master_volume(SYNTH_VOLUME)
    print("synth: SAM2695 ready, master vol", SYNTH_VOLUME)
    _synth_send = Synth._send

    def _synth_send_marked(*bytes_):
        _crumb(b"synth")
        _synth_send(*bytes_)
        _crumb(b"")
    Synth._send = _synth_send_marked
except Exception as e:
    Synth = None
    print("synth: init failed:", e)

# ── mem: what an instinct carries across its own rewrites ───────────────────
# ONE plain dict at module scope: outlives every hot-swap, dies with the power.
# Keys are never deleted. Instincts declare defaults with mem.setdefault(...)
# at the top of run().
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

# ── Config ──────────────────────────────────────────────────────────────────

try:
    import wifi as _w
    MODE = _w.MODE
    AP_SSID, AP_PASS, AP_CHANNEL = _w.AP_SSID, _w.AP_PASS, _w.AP_CHANNEL
    STA_SSID, STA_PASS = _w.STA_SSID, _w.STA_PASS
    SPINE_HOST_AP, SPINE_HOST_STA = _w.SPINE_HOST_AP, _w.SPINE_HOST_STA
    SPINE_PORT = _w.SPINE_PORT
except ImportError:
    raise RuntimeError("no wifi.py on the board — flash with --wifi <profile>")

HEARTBEAT_INTERVAL = 5      # seconds; announced in BOOT as keepalive=
LINK_TIMEOUT_S = 4          # connect / send give up after this (< WDT_S)
DISPLAY_STATUS_S = 30       # boot status holds the screen this long
DISPLAY_LIT = 90            # brightness just after the generation changed
DISPLAY_DIM = 40            # and the rest of the time
DISPLAY_LIT_S = 8

# ── Display helper ─────────────────────────────────────────────────────────

def show(lines):
    Widgets.fillScreen(0x000000)
    y = 10
    for line in lines:
        Widgets.Label(line, 5, y, 1.0, 0xFFFFFF, 0x000000, Widgets.FONTS.DejaVu18)
        y += 24


def show_version():
    """The generation, for the PERSON only (so they can tell a new instinct
    from an invitation). The instinct neither draws this nor is told of it."""
    Widgets.fillScreen(0x000000)
    Widgets.Label("v{}".format(instinct_version) if _versioned else "--",
                  8, 60, 1.0, 0xFFFFFF, 0x000000, Widgets.FONTS.DejaVu56)
    if _waiting is not None:        # the screen is 135 wide: two short lines
        Widgets.Label("v{} waits".format(_waiting[0]),
                      8, 140, 1.0, 0xFFFF00, 0x000000, Widgets.FONTS.DejaVu18)
        Widgets.Label("put me down",
                      8, 164, 1.0, 0xFFFF00, 0x000000, Widgets.FONTS.DejaVu18)

# ── WiFi ────────────────────────────────────────────────────────────────────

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
    return ap.ifconfig()[0]


def connect_sta(ssid, password, timeout_s=10):
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        wlan.connect(ssid, password)
        for _ in range(timeout_s * 10):
            if wlan.isconnected():
                break
            time.sleep(0.1)
    if not wlan.isconnected():
        raise OSError("sta: failed to connect to {}".format(ssid))
    return wlan.ifconfig()[0]

# ── Minimal WebSocket client (text frames, no TLS) ─────────────────────────

class WebSocket:
    def __init__(self, sock):
        self._sock = sock
        self._sock.setblocking(False)
        self._reader = asyncio.StreamReader(self._sock)

    @staticmethod
    def connect(host, port, path="/"):
        ai = socket.getaddrinfo(host, port)[0]
        sock = socket.socket(ai[0], socket.SOCK_STREAM)
        sock.settimeout(LINK_TIMEOUT_S)     # never wait forever: see WDT_S
        _crumb(b"connect")
        try:
            sock.connect(ai[-1])
        finally:
            _crumb(b"")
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
        while b"\r\n\r\n" not in response:
            chunk = sock.recv(1)
            if not chunk:
                raise OSError("ws: handshake failed (closed)")
            response += chunk
        if b"101" not in response.split(b"\r\n")[0]:
            raise OSError("ws: handshake failed: " + response[:80].decode())
        return WebSocket(sock)

    async def recv(self):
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
        if opcode == 0x1:
            return payload.decode()
        if opcode == 0x9:
            self._send_frame(0xA, payload, mask=True)
            return await self.recv()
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
        # a stalled link must become an error, not a frozen body. sendall()
        # sends the whole frame or raises (send() may stop part-way).
        self._sock.settimeout(LINK_TIMEOUT_S)
        _crumb(b"send")
        try:
            self._sock.sendall(frame)
        finally:
            _crumb(b"")
            self._sock.setblocking(False)

    def close(self):
        try:
            self._send_frame(0x8, b"")
        except:
            pass
        try:
            self._sock.close()
        except:
            pass

# ── The typed journal ──────────────────────────────────────────────────────
# One stream, every entry naming its own kind. LOG:/REFLECTION:/CRASH: come
# from the instinct; EPISODE:/SWAP:/BOOT: from this body; UPDATE:/NO UPDATE:/
# FAILED REFLECTION:/OPERATOR: from the spine. Lines that could not be sent
# (link down) wait in JOURNAL and replay with their own timestamps as J: lines.

ws = None
current_task = None
JOURNAL = []            # (t_ms, line) — UNSYNCED lines only
JOURNAL_MAX = 400
_connects = 0
_link_down_ms = None
_listener_task = None

_MARKERS = ("LOG:", "REFLECTION:", "CRASH:", "UPDATE:", "NO UPDATE:",
            "FAILED REFLECTION:", "OPERATOR:", "BOOT:", "MEM:", "IV:",
            "EPISODE:", "SWAP:", "STAT:")


def _typed(msg):
    msg = str(msg)
    for m in _MARKERS:
        if msg.startswith(m):
            return msg
    return "LOG: " + msg


def _drop_link(why):
    """A send failed or timed out: the stream may hold half a frame, so the
    link is finished. Cancel the listener; main() closes and reconnects."""
    global ws
    print("link: dropped:", why)
    ws_was, ws = ws, None
    if _listener_task is not None:
        _listener_task.cancel()
    try:
        if ws_was:
            ws_was._sock.close()
    except Exception:
        pass


def send(msg):
    msg = _typed(msg)
    try:
        if ws:
            ws.send(msg)
            return
    except Exception as e:
        _drop_link(e)
    JOURNAL.append((time.ticks_ms(), msg))
    if len(JOURNAL) > JOURNAL_MAX:
        del JOURNAL[:JOURNAL_MAX // 4]


def reflect(reason):
    """Ask the soul to think, and say WHY — the one call that summons it."""
    send("REFLECTION: " + str(reason))

# ── The episode frame (runtime-owned) ──────────────────────────────────────

REST = _rest.Rest()
_rest.FRAME = REST  # bench tools (the tuner's restcheck) reach it here
BODY_HZ = 100       # tremor lives at 8-12 Hz: sample well above twice that


def _on_rest_event(ev):
    if ev[0] == "handled":
        send("EPISODE: picked up")
    elif ev[0] == "bump":
        send("EPISODE: a bump — {:.0f}s, back at rest".format(ev[2]))
        send("STAT: bump dur={} v={}".format(ev[2], instinct_version))
    else:
        ep = ev[2]
        send("EPISODE: #{} ends — {:.0f}s handled, now at rest on {}".format(
            ep["n"], ep["dur_s"], ep["face"]))
        send("STAT: episode n={n} dur={dur_s} act_mean={act_mean} "
             "act_peak={act_peak} tremor={tremor} jolts={jolts} "
             "level={level_s} faces={faces} face_end={face} v={v}".format(
                 v=instinct_version, **ep))


async def body():
    """The body's own clock: the episode frame at BODY_HZ, and the swap gate."""
    global _waiting
    period = 1000 // BODY_HZ
    while True:
        try:
            _crumb(b"imu")
            _a, _g = Imu.getAccel(), Imu.getGyro()
            _crumb(b"")
            ev = REST.update(_a, _g, time.ticks_ms() / 1000.0)
            if ev is not None:
                _on_rest_event(ev)
        except Exception as e:
            print("rest: error:", e)
        if _waiting is not None and REST.still:
            iv, code = _waiting
            _waiting = None
            asyncio.create_task(_land(code, iv))
        await asyncio.sleep_ms(period)

# ── Instinct runtime ───────────────────────────────────────────────────────

class _MarkedImu:
    """The instinct's Imu: the same sensor, with a crumb around each read."""

    def getAccel(self):
        _crumb(b"imu-instinct")
        v = Imu.getAccel()
        _crumb(b"")
        return v

    def getGyro(self):
        _crumb(b"imu-instinct")
        v = Imu.getGyro()
        _crumb(b"")
        return v

    def __getattr__(self, name):
        return getattr(Imu, name)


INSTINCT_ENV = {
    "send": send,
    "reflect": reflect,
    "asyncio": asyncio,
    "time": time,
    "math": math,
    "M5": M5,
    "Imu": _MarkedImu(),
    "Synth": Synth,
    "mem": MEM,
    # Calc, narrowed to what a pebble might reach for: orientation (6-axis,
    # no compass), tremor, smoothing, gates, baselines, windows, accents and
    # periodicity (rocking). Mechanisms only — the judgments are the seed's.
    "Calc": type("Calc", (), {"Madgwick": _Calc.Madgwick,
                              "Tremor": _Calc.Tremor,
                              "Ema": _Calc.Ema, "Gate": _Calc.Gate,
                              "Running": _Calc.Running, "Ring": _Calc.Ring,
                              "Onset": _Calc.Onset,
                              "Periodicity": _Calc.Periodicity,
                              "face": _Calc.face}),
}

DEFAULT_INSTINCT = """
async def run():
    while True:
        await asyncio.sleep(5)
"""

instinct_version = 0     # the spine's version of the instinct running (0 = none)
_versioned = False       # is a spine-versioned instinct running?
_pending_iv = None       # IV: seen, its code not yet received
_waiting = None          # (iv, code): a rewrite waiting for rest


async def run_instinct(code):
    env = dict(INSTINCT_ENV)
    env["IV"] = instinct_version
    try:
        exec(code, env)
    except Exception as e:
        send("CRASH:exec:{}".format(e))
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


async def swap_instinct(code):
    global current_task
    _announce_mem_shape()
    if current_task:
        current_task.cancel()
        try:
            await current_task
        except asyncio.CancelledError:
            pass
    if Synth:
        try:
            Synth.all_off()
        except Exception:
            pass
    current_task = asyncio.create_task(run_instinct(code))
    print("instinct: swapped ({} bytes)".format(len(code)))


async def _land(code, iv):
    global instinct_version, _versioned
    was = instinct_version if _versioned else None
    if iv is not None:
        instinct_version = iv
    _versioned = iv is not None
    await swap_instinct(code)
    if iv is not None and was is not None:
        send("SWAP: v{} -> v{} live, at rest on {}".format(was, iv, REST.face))


async def deploy(code, iv):
    """THE GATE. A versioned rewrite replacing a versioned instinct lands only
    at rest; anything else lands at once."""
    global _waiting
    if iv is not None and _versioned and not REST.still:
        if _waiting is not None:
            send("SWAP: v{} replaces waiting v{} — still handled".format(
                iv, _waiting[0]))
        else:
            send("SWAP: v{} arrived while handled — it waits for rest".format(iv))
        _waiting = (iv, code)
        return
    _waiting = None
    await _land(code, iv)


last_session_id = None


async def session_start_cleanup():
    """A new spine session: stop the instinct, forget versions, silence —
    and forget what the previous creature left behind: its mem, its unsent
    lines, the episode count. (Before 2026-12-11 these survived, so a new
    creature inherited another's memory unless the power was cycled.)"""
    global current_task, instinct_version, _versioned, _waiting, _mem_shape
    if current_task:
        current_task.cancel()
        try:
            await current_task
        except asyncio.CancelledError:
            pass
        current_task = None
    instinct_version, _versioned, _waiting = 0, False, None
    MEM.clear()
    _mem_shape = None
    del JOURNAL[:]
    REST.episodes = 0
    if Synth:
        try:
            Synth.all_off()
        except Exception:
            pass


async def heartbeat():
    """20 Hz housekeeping: M5.update, the screen (status text, then the
    generation number), and ONE heartbeat per interval. (The episode frame
    runs in body().)"""
    status_until = time.ticks_ms() + DISPLAY_STATUS_S * 1000
    drawn = (None, None)    # (generation, waiting generation) on the screen
    stale = True            # status text is up: redraw when it expires
    dim_at = None
    last_hb = 0
    while True:
        if _wdt is not None:
            _wdt.feed()
        _crumb(b"m5")
        M5.update()
        _crumb(b"")
        key = (instinct_version if _versioned else None,
               _waiting[0] if _waiting is not None else None)
        if M5.BtnB.wasPressed():
            M5.Display.setBrightness(80)
            show(["pebble v{}".format(instinct_version),
                  "{}mV".format(M5.Power.getBatteryVoltage()),
                  "ws " + ("up" if ws else "down"),
                  "rest" if REST.still else "handled"])
            status_until = time.ticks_ms() + 10 * 1000
            drawn, stale, dim_at = key, True, None
        elif key != drawn or (
                stale and time.ticks_diff(time.ticks_ms(), status_until) > 0):
            show_version()
            M5.Display.setBrightness(DISPLAY_LIT)
            drawn, stale = key, False
            dim_at = time.ticks_ms() + DISPLAY_LIT_S * 1000
        elif dim_at is not None and time.ticks_diff(time.ticks_ms(), dim_at) > 0:
            M5.Display.setBrightness(DISPLAY_DIM)
            dim_at = None
        await asyncio.sleep_ms(50)
        if time.ticks_diff(time.ticks_ms(), last_hb) > HEARTBEAT_INTERVAL * 1000:
            last_hb = time.ticks_ms()
            try:
                if ws:
                    ws.send("HEARTBEAT")
            except Exception as e:
                _drop_link(e)

# ── Link ────────────────────────────────────────────────────────────────────

_clock_set = False


def _set_clock(msg):
    """TIME:<unix_s>:<gmtoff_s> from the spine -> RTC (epoch-agnostic)."""
    global _clock_set
    try:
        u, off = msg[5:].split(":")
        epoch_off = 946684800 if time.gmtime(0)[0] == 2000 else 0
        tm = time.gmtime(int(u) + int(off) - epoch_off)
        machine.RTC().datetime((tm[0], tm[1], tm[2], tm[6], tm[3], tm[4], tm[5], 0))
        _clock_set = True
    except Exception as e:
        print("clock: set failed:", e)


async def _handle_msg(msg):
    global last_session_id, _pending_iv
    if msg.startswith("SESSION:"):
        sid = msg[len("SESSION:"):]
        if last_session_id is not None and last_session_id != sid:
            await session_start_cleanup()
        last_session_id = sid
        return
    if msg.startswith("IV:"):
        _pending_iv = int(msg[3:])
        return
    if msg.startswith("TIME:"):
        _set_clock(msg)
        return
    iv, _pending_iv = _pending_iv, None
    await deploy(msg, iv)


def _boot_line(reason, down_s=None):
    # clock token LAST: the spine matches startswith("BOOT:")
    clock = (" clock={:02d}:{:02d}".format(*time.localtime()[3:5])
             if _clock_set else "")
    return ("BOOT: cause={} uptime={}s vbat={}mV vbus={}mV charging={} "
            "mode=live keepalive={} iv={} rest={} wake={}".format(
                _RESET_CAUSES.get(_rc, _rc), time.ticks_ms() // 1000,
                M5.Power.getBatteryVoltage(), M5.Power.getVBUSVoltage(),
                M5.Power.isCharging(), HEARTBEAT_INTERVAL,
                instinct_version if _versioned else 0,
                "yes" if REST.still else "no", reason)
            + ("" if down_s is None else " down={}s".format(down_s))
            # a watchdog restart says where the last life stopped
            + (" stuck={}".format(_stuck.decode() or "elsewhere")
               if _rc == machine.WDT_RESET and down_s is None else "")
            + clock)


async def _flush_journal(sock):
    n = 0
    while JOURNAL:
        t_ms, line = JOURNAL[0]
        sock.send("J:{}:{}".format(t_ms, line))
        JOURNAL.pop(0)
        n += 1
        if n % 20 == 0:
            await asyncio.sleep_ms(50)


async def listener():
    global ws, _connects
    sock = WebSocket.connect(SPINE_HOST, SPINE_PORT)
    if _connects == 0:
        sock.send(_boot_line("poweron"))
    else:
        down = (0 if _link_down_ms is None
                else max(0, (time.ticks_ms() - _link_down_ms) // 1000))
        sock.send(_boot_line("reconnect", down_s=down))
    _connects += 1
    ws = sock
    await _flush_journal(sock)
    while True:
        msg = await ws.recv()
        if msg is None:
            break
        await _handle_msg(msg)


async def main():
    global ws, _link_down_ms, _wdt, _listener_task
    await swap_instinct(DEFAULT_INSTINCT)
    _wdt = machine.WDT(timeout=WDT_S * 1000)    # fed in heartbeat()
    asyncio.create_task(heartbeat())
    asyncio.create_task(body())
    while True:
        _listener_task = asyncio.create_task(listener())
        try:
            await _listener_task
        except asyncio.CancelledError:
            print("ws: link dropped")           # by _drop_link()
        except Exception as e:
            print("ws: error:", e)
        _listener_task = None
        if ws:
            ws.close()
        ws = None
        _link_down_ms = time.ticks_ms()
        await asyncio.sleep(3)

# ── Entry point ─────────────────────────────────────────────────────────────

if MODE == "ap":
    SPINE_HOST = SPINE_HOST_AP
    show(["mode: AP", "ssid: " + AP_SSID])
    ip = start_ap(AP_SSID, AP_PASS, AP_CHANNEL)
elif MODE == "sta":
    SPINE_HOST = SPINE_HOST_STA
    show(["mode: STA", "ssid: " + STA_SSID, "connecting..."])
    while True:     # retry forever: a crash here reboot-loops UIFlow
        try:
            ip = connect_sta(STA_SSID, STA_PASS)
            break
        except Exception as e:
            show(["STA failed:", str(e)[-24:], "retrying..."])
            time.sleep(5)
else:
    raise ValueError("MODE must be 'ap' or 'sta'")
show(["pebble", "ip: " + ip, "spine: " + SPINE_HOST])

asyncio.run(main())
