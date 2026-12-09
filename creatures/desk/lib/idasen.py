"""MicroPython port of the ``idasen`` library (0.13.1) for ESP32-S3 (M5Stack).

Uses ``aioble`` (bundled with the official ESP32 MicroPython firmware; on
other builds: ``mpremote mip install aioble``).

Beyond the original library this port adds the event detection that was
prototyped in the desktop ``main.py`` logger:

  * ``move_to_target(h)`` returns ``"arrived"``, ``"interrupted"``,
    ``"cancelled"``, ``"not_started"`` or ``"busy"``.
  * ``on_event(name, info)`` is called with:
      ``move_start``   {from_m, target_m}
      ``move_end``     {result, from_m, to_m, target_m, duration_s}
      ``interrupted``  {at_m, target_m, from_m}   handset tap / obstacle while
                       we were driving the desk
      ``manual_move``  {from_m, to_m, delta_mm, duration_s}   user moved the
                       desk with the handset while we were idle
      ``obstacle``     same fields as manual_move: a short reversal right
                       after an interrupted move (collision-stop signature)
      ``disconnected`` {}
  * ``on_sample(height_m, speed)`` for the raw notification stream.

Example::

    import asyncio
    from idasen import IdasenDesk

    def on_event(name, info):
        print(name, info)

    async def main():
        desk = IdasenDesk(on_event=on_event)      # or IdasenDesk("AA:BB:..")
        await desk.connect()
        print(await desk.move_to_target(1.10))
        while True:
            await asyncio.sleep(1)

    asyncio.run(main())
"""

import struct

try:
    import asyncio
except ImportError:  # very old MicroPython
    import uasyncio as asyncio

try:
    from time import ticks_ms, ticks_diff
except ImportError:  # CPython, used by the host-side replay test only
    import time as _time

    def ticks_ms():
        return int(_time.monotonic() * 1000)

    def ticks_diff(a, b):
        return a - b

try:
    import bluetooth
    import aioble
except ImportError:  # CPython: tests inject stubs
    bluetooth = None
    aioble = None


def _uuid(s):
    return bluetooth.UUID(s) if bluetooth else s


_UUID_SVC_CONTROL = _uuid("99fa0001-338a-1024-8a49-009c0215f78a")
_UUID_COMMAND = _uuid("99fa0002-338a-1024-8a49-009c0215f78a")
_UUID_SVC_DPG = _uuid("99fa0010-338a-1024-8a49-009c0215f78a")
_UUID_DPG = _uuid("99fa0011-338a-1024-8a49-009c0215f78a")
_UUID_SVC_OUTPUT = _uuid("99fa0020-338a-1024-8a49-009c0215f78a")
_UUID_HEIGHT = _uuid("99fa0021-338a-1024-8a49-009c0215f78a")
_UUID_SVC_REFERENCE_INPUT = _uuid("99fa0030-338a-1024-8a49-009c0215f78a")
_UUID_REFERENCE_INPUT = _uuid("99fa0031-338a-1024-8a49-009c0215f78a")

_COMMAND_REFERENCE_INPUT_STOP = b"\x01\x80"
_COMMAND_UP = b"\x47\x00"
_COMMAND_DOWN = b"\x46\x00"
_COMMAND_STOP = b"\xff\x00"
_COMMAND_WAKEUP = b"\xfe\x00"
_DPG_WAKEUP_1 = b"\x7f\x86\x00"
_DPG_WAKEUP_2 = (
    b"\x7f\x86\x80\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b\x0c\x0d\x0e\x0f\x10\x11"
)

# --- tuning (same values as the desktop logger) -----------------------------
MOVE_INTERVAL_MS = 100     # reference-input refresh period while moving
MOVE_TOLERANCE = 0.005     # m, "at target"
MOVE_START_TIMEOUT = 3.0   # s without motion after the command => not_started
MANUAL_END_TIMEOUT = 0.6   # s without samples => manual move has ended
POST_STOP_WINDOW = 2.0     # s after an interrupted move in which a ...
BOUNCE_MAX_MM = 15         # ... reversal shorter than this ...
BOUNCE_MAX_S = 0.8         # ... and briefer than this is an "obstacle" bounce

IDLE, MANUAL, COMMANDING = "idle", "manual", "commanding"


def _bytes_to_meters_and_speed(raw):
    if len(raw) != 4:
        raise ValueError("expected 4 bytes, got %d" % len(raw))
    int_raw, speed_raw = struct.unpack("<Hh", raw)
    return int_raw / 10000 + IdasenDesk.MIN_HEIGHT, speed_raw / 10000


def _meters_to_bytes(meters):
    return struct.pack("<H", int((meters - IdasenDesk.MIN_HEIGHT) * 10000))


SECRETS_PATH = "/flash/ble_secrets.json"   # where aioble keeps the bond keys
_secrets_loaded = False


def _load_secrets():
    global _secrets_loaded
    if _secrets_loaded:
        return
    try:
        from aioble import security
        security.load_secrets(SECRETS_PATH)
        _secrets_loaded = True
    except Exception as e:
        print("idasen: bond store unavailable: %r" % e)


def _is_desk(r):
    # Linak/IKEA desks advertise no service UUIDs, only the name "Desk NNNN"
    # in the scan response (the desktop bleak/BlueZ path matched on cached
    # UUIDs). Match either.
    name = r.name() or ""
    return name.startswith("Desk") or _UUID_SVC_CONTROL in r.services()


def _addr_str(addr):
    return ":".join("%02X" % b for b in addr)


class IdasenDesk:
    """Idasen desk over BLE (aioble).

    Args:
        mac: MAC address string, or ``None`` to take the first desk found
            (advertised name starting with "Desk").
        addr_type: BLE address type (``0`` public, ``1`` random). When
            ``None`` the desk is located by scanning, which also yields the
            address type.
        on_event: ``callback(name, info_dict)``, see module docstring.
        on_sample: ``callback(height_m, speed)`` for every height sample.
    """

    MIN_HEIGHT = 0.62
    MAX_HEIGHT = 1.27
    RETRY_COUNT = 3

    def __init__(self, mac=None, addr_type=None, on_event=None, on_sample=None):
        self._mac = mac.upper() if mac else None
        self._addr_type = addr_type
        self.on_event = on_event
        self.on_sample = on_sample

        self._conn = None
        self._chr_cmd = None
        self._chr_dpg = None
        self._chr_height = None
        self._chr_ref = None
        self._tasks = []
        self._paired = False

        self._t0 = ticks_ms()
        self._phase = IDLE
        self._last = None          # (t, h, v) last sample
        self._prev_raw = (0.0, 0.0)
        self.height = None         # last known height (m)

        self._moving = False
        self._stop_req = False
        self._cmd_dir = 0
        self._cmd_start = None
        self._zero_seen = False
        self._man_start = None     # (t, h)
        self._last_stop = None     # (t, h, dir) of last interrupted move

    # ---- connection ---------------------------------------------------------

    @property
    def mac(self):
        return self._mac

    @property
    def is_connected(self):
        return self._conn is not None and self._conn.is_connected()

    @property
    def is_moving(self):
        return self._moving

    @property
    def phase(self):
        """``"idle"``, ``"manual"`` (user is moving it) or ``"commanding"``."""
        return self._phase

    @staticmethod
    async def discover(timeout_ms=5000, mac=None):
        """Scan for a desk. Returns ``(mac, addr_type)`` or ``None``."""
        dev = await IdasenDesk._scan(timeout_ms, mac)
        if dev is None:
            return None
        return _addr_str(dev.addr), dev.addr_type

    @staticmethod
    async def _scan(timeout_ms, mac):
        async with aioble.scan(
            timeout_ms, interval_us=30000, window_us=30000, active=True
        ) as scanner:
            async for r in scanner:
                if mac is not None:
                    if _addr_str(r.device.addr) == mac:
                        return r.device
                elif _is_desk(r):
                    return r.device
        return None

    async def connect(self, pair=None, timeout_ms=10000):
        """Connect, wake the controller and start the height monitor.

        ``pair``: ``False`` skips link encryption (the desk then rejects
        every read/write); anything else encrypts the link using the stored
        bond, or pairs if there is none.

        The Linak control box only accepts connections from bonded
        devices. For the first connection put the desk in pairing mode
        (hold the Bluetooth button on the control box until its LED
        blinks) and call ``connect(pair=True)``; the bond is stored in
        ``SECRETS_PATH`` and reused afterwards.
        """
        _load_secrets()
        try:   # the desk initiates pairing on connect: make sure we bond
            bluetooth.BLE().config(bond=True, le_secure=True, mitm=False, io=3)
        except Exception as e:
            print("idasen: security config failed: %r" % e)
        if self._mac is not None and self._addr_type is not None:
            dev = aioble.Device(self._addr_type, self._mac)
        else:
            dev = await self._scan(timeout_ms, self._mac)
            if dev is None:
                raise OSError("desk not found")
            self._mac = _addr_str(dev.addr)
            self._addr_type = dev.addr_type

        i = 0
        while True:
            try:
                self._conn = await dev.connect(timeout_ms=timeout_ms)
                await self._discover_chars()
                break
            except Exception as e:
                await self._cleanup()
                if i >= self.RETRY_COUNT:
                    raise
                i += 1
                print("idasen: connect failed (%r), retry %d/%d" % (e, i, self.RETRY_COUNT))
                await asyncio.sleep(0.3 * i)

        if pair is not False:
            # The desk requires an encrypted link: this re-encrypts with the
            # stored bond, or pairs (desk in pairing mode) if there is none.
            await self.pair()
        await self.wakeup()

        await self._chr_height.subscribe(notify=True)
        self.height = await self.get_height()
        self._last = (self._now(), self.height, 0.0)
        self._phase = IDLE
        self._tasks = [
            asyncio.create_task(self._monitor()),
            asyncio.create_task(self._watchdog()),
        ]

    async def _discover_chars(self):
        conn = self._conn
        lookup = (
            (_UUID_SVC_CONTROL, _UUID_COMMAND, "_chr_cmd"),
            (_UUID_SVC_DPG, _UUID_DPG, "_chr_dpg"),
            (_UUID_SVC_OUTPUT, _UUID_HEIGHT, "_chr_height"),
            (_UUID_SVC_REFERENCE_INPUT, _UUID_REFERENCE_INPUT, "_chr_ref"),
        )
        for svc_uuid, chr_uuid, attr in lookup:
            svc = await conn.service(svc_uuid)
            if svc is None:
                raise OSError("service %s not found" % svc_uuid)
            chr_ = await svc.characteristic(chr_uuid)
            if chr_ is None:
                raise OSError("characteristic %s not found" % chr_uuid)
            setattr(self, attr, chr_)

    async def pair(self, timeout_ms=20000):
        """Encrypt the link: re-use the stored bond, or pair and bond (the
        desk must then be in pairing mode)."""
        _load_secrets()
        try:
            await self._conn.pair(bond=True, le_secure=True, mitm=False,
                                  timeout_ms=timeout_ms)
        except OSError as e:
            if e.errno != 120:      # EALREADY: the desk started pairing itself
                raise
            t = ticks_ms()
            while not getattr(self._conn, "encrypted", False):
                if ticks_diff(ticks_ms(), t) > timeout_ms:
                    raise OSError("pairing timed out")
                await asyncio.sleep(0.1)
        self._paired = True

    async def disconnect(self):
        if self._moving:
            await self.stop()
        await self._cleanup()

    async def _cleanup(self):
        for t in self._tasks:
            try:
                t.cancel()
            except Exception:
                pass
        self._tasks = []
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                await conn.disconnect()
            except Exception:
                pass

    # ---- GATT primitives ----------------------------------------------------

    async def wakeup(self):
        await self._chr_dpg.write(_DPG_WAKEUP_1, response=True)
        await self._chr_dpg.write(_DPG_WAKEUP_2, response=True)
        await self._chr_cmd.write(_COMMAND_WAKEUP, response=True)

    async def get_height_and_speed(self):
        raw = await self._chr_height.read()
        h, v = _bytes_to_meters_and_speed(raw)
        self.height = h
        return h, v

    async def get_height(self):
        return (await self.get_height_and_speed())[0]

    async def get_speed(self):
        return (await self.get_height_and_speed())[1]

    async def move_up(self):
        await self._chr_cmd.write(_COMMAND_UP)

    async def move_down(self):
        await self._chr_cmd.write(_COMMAND_DOWN)

    async def _send_stop(self):
        await self._chr_cmd.write(_COMMAND_STOP)
        await self._chr_ref.write(_COMMAND_REFERENCE_INPUT_STOP)

    # ---- commanded move -----------------------------------------------------

    async def move_to_target(self, target):
        """Drive the desk to ``target`` meters and report how it ended.

        Returns ``"arrived"``, ``"interrupted"`` (handset tap or obstacle
        stopped it), ``"cancelled"`` (``stop()`` was called),
        ``"not_started"`` (desk never moved) or ``"busy"``.
        """
        if target > self.MAX_HEIGHT or target < self.MIN_HEIGHT:
            raise ValueError("target %.3f outside %.2f..%.2f" %
                             (target, self.MIN_HEIGHT, self.MAX_HEIGHT))
        if self._moving or self._phase != IDLE:
            return "busy"
        self._moving = True
        self._stop_req = False
        try:
            return await self._do_move(target)
        finally:
            self._moving = False
            self._phase = IDLE

    async def _do_move(self, target):
        h0 = await self.get_height()
        if abs(h0 - target) < MOVE_TOLERANCE:
            return "arrived"

        self._phase = COMMANDING
        self._cmd_dir = 1 if target > h0 else -1
        self._cmd_start = self._now()
        self._zero_seen = False
        self._emit("move_start", from_m=round(h0, 3), target_m=round(target, 3))

        # wakeup + stop are needed to arm the reference input
        await self._chr_cmd.write(_COMMAND_WAKEUP, response=True)
        await self._chr_cmd.write(_COMMAND_STOP, response=True)

        data = _meters_to_bytes(target)
        started = False
        result = None
        try:
            while result is None:
                if self._stop_req:
                    result = "cancelled"
                    break
                await self._chr_ref.write(data)
                await asyncio.sleep(MOVE_INTERVAL_MS / 1000)
                h, v = await self.get_height_and_speed()
                if abs(h - target) < MOVE_TOLERANCE:
                    result = "arrived"
                elif v != 0:
                    started = True
                elif started or self._zero_seen:
                    result = "interrupted"
                elif self._now() - self._cmd_start > MOVE_START_TIMEOUT:
                    result = "not_started"
        finally:
            try:
                await self._send_stop()
            except Exception as e:
                print("idasen: stop failed: %r" % e)

        h = await self.get_height()
        dur = round(self._now() - self._cmd_start, 2)
        if result == "interrupted":
            self._last_stop = (self._now(), h, self._cmd_dir)
            self._emit("interrupted", from_m=round(h0, 3), at_m=round(h, 3),
                       target_m=round(target, 3), duration_s=dur)
        else:
            self._emit("move_end", result=result, from_m=round(h0, 3),
                       to_m=round(h, 3), target_m=round(target, 3), duration_s=dur)
        # let the desk's trailing notifications settle before manual tracking
        self._last = (self._now(), h, 0.0)
        return result

    async def stop(self):
        """Stop a commanded move (returns once the move loop has exited)."""
        self._stop_req = True
        while self._moving:
            await asyncio.sleep(0.02)
        if not self.is_connected:
            return
        await self._send_stop()

    # ---- monitoring: manual moves and interruptions -------------------------

    def _now(self):
        return ticks_diff(ticks_ms(), self._t0) / 1000

    def _emit(self, name, **info):
        info["t"] = round(self._now(), 3)
        if self.on_event:
            try:
                self.on_event(name, info)
            except Exception as e:
                print("idasen: on_event error: %r" % e)

    async def _monitor(self):
        chr_ = self._chr_height
        while self._conn is not None:
            try:
                raw = await chr_.notified(timeout_ms=1000)
            except asyncio.TimeoutError:
                continue
            except Exception:
                if not self.is_connected:
                    break
                continue
            try:
                self._on_raw(raw)
            except Exception as e:
                print("idasen: sample error: %r" % e)
        if self._conn is not None:
            self._conn = None
            self._emit("disconnected")

    def _on_raw(self, raw):
        h, v = _bytes_to_meters_and_speed(raw)
        ph, pv = self._prev_raw
        if abs(h - ph) < 0.001 and abs(v - pv) < 0.001:
            return
        self._prev_raw = (h, v)
        self._on_sample(h, v)

    def _on_sample(self, h, v):
        t = self._now()
        self.height = h
        if self.on_sample:
            self.on_sample(h, v)

        if self._phase == IDLE:
            if v != 0 or (self._last and abs(h - self._last[1]) > 0.001):
                self._phase = MANUAL
                self._man_start = (t, self._last[1] if self._last else h)
        elif self._phase == MANUAL:
            if v == 0:
                self._end_manual(h)
        elif self._phase == COMMANDING:
            if v == 0 and self._cmd_start is not None and t - self._cmd_start > 0.5:
                self._zero_seen = True
        self._last = (t, h, v)

    def _end_manual(self, h):
        t0, h0 = self._man_start
        dur = self._now() - t0
        delta_mm = round((h - h0) * 1000)
        name = "manual_move"
        ls = self._last_stop
        if (ls and t0 - ls[0] < POST_STOP_WINDOW and delta_mm * ls[2] < 0
                and abs(delta_mm) <= BOUNCE_MAX_MM and dur <= BOUNCE_MAX_S):
            name = "obstacle"
        self._emit(name, from_m=round(h0, 3), to_m=round(h, 3),
                   delta_mm=delta_mm, duration_s=round(dur, 2))
        self._phase = IDLE
        self._man_start = None

    async def _watchdog(self):
        while self._conn is not None:
            await asyncio.sleep(0.1)
            if (self._phase == MANUAL and self._last
                    and self._now() - self._last[0] > MANUAL_END_TIMEOUT):
                self._end_manual(self._last[1])
