"""
desk.py — the desk as the runtime sees it: a Linak DPG (IKEA Idasen and kin)
over BLE, and a virtual desk with the same face for the bench.

Two classes, one interface. The runtime builds ONE of them at boot — BleDesk
when DESK_KIND is "ble" in main.py, VirtualDesk otherwise — and hands the
instinct a read-mostly facade over it (`Desk` in main.py). Instinct code
never sees this module.

    height_mm()   float, the surface above the floor. None until the first
                  reading has landed (BLE) — never a guess.
    speed_mms()   signed mm/s, derived from successive heights; 0.0 at rest.
    moving()      the desk says it is moving, or a commanded move is open.
    commanded()   True while a move_to() of OURS is in progress. This is the
                  one bit that lets a reader tell OUR motion from THEIR hand:
                  height changing with commanded() False is the paddle.
    target_mm()   where the current commanded move is going, or None.
    connected()   the BLE link is up (the virtual desk is always connected).
    age_ms()      how stale height_mm() is.
    kind()        "ble" | "virtual"
    move_to(mm)   clamp to [MIN_MM, MAX_MM], begin travelling. Returns False
                  when not connected. Non-blocking: the task drives it.
    stop()        halt now. The desk's own paddle also halts a commanded
                  move — the DPG stops on a paddle press — and the outcome
                  then reads "interrupted".
    last_result   the outcome of the last commanded move, for the runtime
                  to hand out (consumed by Desk.result() in main.py):
                  (how, from_mm, at_mm, seconds), how in
                    arrived      it got there
                    interrupted  the paddle, an obstacle, or our own stop()
                    not_started  the desk never moved (3 s) — asleep? unpaired?
                    busy         the desk was being moved by hand at the time
                    lost         the link dropped mid-move
                    failed       a BLE error mid-move (logged)

THE PROTOCOL lives in idasen.py — the MicroPython port of the `idasen`
library, verified on a real desk from a CoreS3 (../idasen-test, 2026-09-16;
see tools/README.md). BleDesk is only the adapter between that library's
awaited move_to_target() and this non-blocking face. What the bench found
that the linak-dpg-bt docs do not say: the desk accepts BONDED links only
(first time: pairing mode on the control box, the bond is then kept in
/flash/ble_secrets.json), it advertises no service UUID (found by its name
"Desk NNNN", random address), and the reported speed is no clean unit
(~0.62 at a measured ~40 mm/s) — so only its sign is used, and mm/s comes
from height over time.

Travel is ~40 mm/s, so sit→stand (~400 mm) takes about 10 s. The desk has
its own collision detection (it reverses a little on hitting something) but
that is a last resort, not a plan: the runtime's own rule about not moving
under a present person is in main.py.
"""

import time
import uasyncio as asyncio

MIN_MM = 620.0      # Idasen floor-to-surface at the bottom stop
MAX_MM = 1270.0     # ...and at the top stop
RECONNECT_S = 5     # pause between connection attempts
HINT_EVERY = 6      # every Nth failed attempt, say how to pair


def clamp(mm):
    return max(MIN_MM, min(MAX_MM, float(mm)))


class _Base:
    """State + the reading side, shared by both desks. Subclasses own the
    task that moves the numbers."""

    def __init__(self):
        self._h = None          # mm, None until known
        self._v = 0.0           # mm/s, signed
        self._t = 0             # ticks_ms of the last height update
        self._target = None     # mm while a commanded move is open
        self._cmd_t = 0         # ticks_ms the command was issued
        self._from = None
        self._connected = False
        self.last_result = None
        self._log = print

    # ── reading ──────────────────────────────────────────────────────────
    def height_mm(self):
        return self._h

    def speed_mms(self):
        return self._v

    def moving(self):
        return abs(self._v) > 0.5 or self._target is not None

    def commanded(self):
        return self._target is not None

    def target_mm(self):
        return self._target

    def connected(self):
        return self._connected

    def age_ms(self):
        return time.ticks_diff(time.ticks_ms(), self._t)

    # ── acting ───────────────────────────────────────────────────────────
    def move_to(self, mm):
        if not self._connected:
            return False
        self._target = clamp(mm)
        self._cmd_t = time.ticks_ms()
        self._from = self._h
        return True

    def stop(self):
        self._finish("interrupted")

    def _finish(self, how):
        if self._target is None:
            return
        elapsed = time.ticks_diff(time.ticks_ms(), self._cmd_t) / 1000.0
        self.last_result = (how, self._from, self._h, elapsed)
        self._target = None


class VirtualDesk(_Base):
    """A desk made of arithmetic: travels at SPEED toward a commanded
    target, and toward a HAND target when someone 'presses the paddle'
    (the tuner's `hand` command, delivered as a DESK:<mm> message). Lets
    the whole mind run with no desk in the room."""

    SPEED = 40.0            # mm/s, what the real one measured at

    def __init__(self, start_mm=720.0):
        super().__init__()
        self._h = float(start_mm)
        self._t = time.ticks_ms()
        self._connected = True
        self._hand = None       # where the (pretend) paddle is taking it

    def kind(self):
        return "virtual"

    def hand(self, mm):
        """Someone moved the pretend desk by hand. A hand ALWAYS wins: a
        commanded move in progress is interrupted, exactly as the real
        paddle interrupts the DPG."""
        if self._target is not None:
            self._finish("interrupted")
        self._hand = clamp(mm)

    async def task(self):
        last = time.ticks_ms()
        while True:
            await asyncio.sleep_ms(50)
            now = time.ticks_ms()
            dt = time.ticks_diff(now, last) / 1000.0
            last = now
            goal = self._hand if self._hand is not None else self._target
            if goal is None:
                self._v = 0.0
            else:
                d = goal - self._h
                step = self.SPEED * dt
                if abs(d) <= step:
                    self._h = goal
                    self._v = 0.0
                    if self._hand is not None:
                        self._hand = None
                    else:
                        self._finish("arrived")
                else:
                    self._h += step if d > 0 else -step
                    self._v = self.SPEED if d > 0 else -self.SPEED
            self._t = now


class BleDesk(_Base):
    """The real thing, through idasen.IdasenDesk. One task connects (and
    reconnects forever); a commanded move becomes an awaited
    move_to_target() in a task of its own, whose outcome lands in
    last_result. While disconnected height_mm() keeps the last value and
    connected() says so.

    mac=None finds the first advertiser named "Desk ..."; with a MAC the
    address type is needed too (Linak uses random addresses: 1)."""

    # idasen's move outcomes → this face's vocabulary
    _HOW = {"arrived": "arrived", "interrupted": "interrupted",
            "cancelled": "interrupted", "not_started": "not_started",
            "busy": "busy"}

    def __init__(self, mac=None, addr_type=None):
        super().__init__()
        import idasen
        self._raw = idasen.IdasenDesk(mac, addr_type if mac else None,
                                      on_event=self._on_event,
                                      on_sample=self._on_sample)
        self._move = None       # the task driving the open move
        self._stop_task = None  # an idasen.stop() in flight
        self._attempts = 0
        self.event = None       # optional hook(name, info) for the runtime

    def kind(self):
        return "ble"

    # ── what the desk tells us ───────────────────────────────────────────
    def _on_sample(self, h_m, v):
        now = time.ticks_ms()
        h = h_m * 1000.0
        if self._h is not None and self._t:
            dt = time.ticks_diff(now, self._t) / 1000.0
            if 0.0 < dt < 2.0:
                self._v = (h - self._h) / dt
        if v == 0:
            self._v = 0.0
        self._h = h
        self._t = now

    def _on_event(self, name, info):
        self._log("desk:", name, info)
        if self.event:
            try:
                self.event(name, info)
            except Exception as e:
                self._log("desk: event hook error:", e)

    # ── acting ───────────────────────────────────────────────────────────
    def move_to(self, mm):
        if not super().move_to(mm):
            return False
        if self._move is not None:
            # a move is already running toward somewhere else: the running
            # one is cancelled and the connection task starts this one
            self._request_stop()
        return True

    def stop(self):
        if self._move is not None:
            self._request_stop()
        self._finish("interrupted")

    def _request_stop(self):
        if self._stop_task is None and self._raw.is_moving:
            self._stop_task = asyncio.create_task(self._raw.stop())

    async def _drive(self, mm):
        if self._target != mm:          # stopped or retargeted before we ran
            self._move = None
            return
        how = "failed"
        try:
            how = self._HOW.get(await self._raw.move_to_target(mm / 1000.0), "failed")
        except Exception as e:
            self._log("desk: move failed:", e)
        finally:
            if self._stop_task is not None:
                try:
                    await self._stop_task
                except Exception:
                    pass
                self._stop_task = None
            self._move = None
        if self._target == mm:          # not superseded, not stopped by us
            self._finish(how)

    async def task(self):
        while True:
            self._connected = False
            self._attempts += 1
            try:
                self._log("desk: connecting" + (
                    " to " + self._raw.mac if self._raw.mac else ", scanning for 'Desk ...'"))
                await self._raw.connect()
            except Exception as e:
                self._log("desk: connect failed:", e)
                if self._attempts % HINT_EVERY == 1:
                    self._log("desk: if the desk is new to this board, hold the Bluetooth "
                              "button on its control box until the LED blinks (pairing mode)")
                await asyncio.sleep(RECONNECT_S)
                continue
            self._attempts = 0
            if self._raw.height is not None:
                self._h = self._raw.height * 1000.0
                self._t = time.ticks_ms()
            self._connected = True
            self._log("desk: connected {} at {:.0f} mm".format(self._raw.mac, self._h or 0))
            try:
                while self._raw.is_connected:
                    if self._target is not None and self._move is None \
                            and self._stop_task is None:
                        self._move = asyncio.create_task(self._drive(self._target))
                    await asyncio.sleep_ms(100)
            finally:
                self._connected = False
                self._v = 0.0
                if self._target is not None:
                    self._finish("lost")
                try:
                    await self._raw.disconnect()
                except Exception:
                    pass
                self._log("desk: disconnected")
            await asyncio.sleep(RECONNECT_S)
